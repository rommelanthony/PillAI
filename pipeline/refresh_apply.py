"""
refresh_apply.py - phase B steps 2-4 of the stale-leaflet refresh.

Takes the manifest written by refresh_fetch.py, parses every leaflet whose
PDF bytes changed, and updates ONLY those documents in place:

  cmi_sections      replaced for that document (old rows backed up to JSON first)
  source_hash       sha256 of the new PDF bytes
  cmi_version_date  the leaflet's own "prepared / revised" date, when it states one
  fetched_at        now()

It never truncates, never touches another document, never touches answers.
A byte change with no text change (Medsafe re-saving a PDF) is reported and
gets its hash/date updated, but its sections are left alone - there is
nothing to regenerate.

A parse that comes back thin (fewer sections than before, or under half the
text) is REFUSED and listed: a broken parse must not overwrite a good one.

Also writes the list of answer ids whose source section changed, for
generate_answers.py --ids, and (with --xlsx) refreshes the raw text that
validate_corpus.py checks answers against, so the checks compare new answers
with the new leaflet rather than the old one.

    python refresh_apply.py --dsn ... --refresh-dir cmi_refresh_2026-12-11 [--xlsx medsafe_CMI_combined.xlsx] [--apply]
"""
import argparse, datetime as dt, json, os, re, shutil, sys
from pathlib import Path

import psycopg
import parse_cmi
import parse_datasheet
import heading_map

MONTHS = {m: i for i, m in enumerate(
    'january february march april may june july august september october november december'.split(), 1)}
DATE_RX = [
    re.compile(r'(?:leaflet was (?:prepared|revised|updated|last (?:revised|updated))|'
               r'date of (?:preparation|revision)|prepared|revised|updated)'
               r'[\s:,]*(?:on|in)?\s*(\d{1,2})?\s*(' + '|'.join(MONTHS) + r')[\s,]+(\d{4})', re.I),
    re.compile(r'(?:leaflet was (?:prepared|revised|updated)|date of (?:preparation|revision))'
               r'[\s:,]*(?:on|in)?\s*(\d{1,2})[/.](\d{1,2})[/.](\d{4})', re.I),
]


def version_date(text):
    found = []
    for m in DATE_RX[0].finditer(text):
        day = int(m.group(1)) if m.group(1) else 1
        try:
            found.append(dt.date(int(m.group(3)), MONTHS[m.group(2).lower()], min(day, 28)))
        except ValueError:
            pass
    for m in DATE_RX[1].finditer(text):
        try:
            found.append(dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))))
        except ValueError:
            pass
    found = [d for d in found if 1990 <= d.year <= dt.date.today().year]
    return max(found) if found else None


def norm(s):
    return re.sub(r'\s+', ' ', s or '').strip().lower()


def apply_heading_rules(secs):
    """Give a fresh parse the same heading fixes heading_map.py made to the
    stored text, so a re-saved PDF does not read as a text change (and a real
    change does not undo the fix). Same rules: rename, lift, else leave."""
    for k, s in secs.items():
        h = (s.get('heading') or '').strip()
        if len(h.split()) <= 9:
            continue
        kind = heading_map.classify(k, h)
        if kind == 'rename':
            s['heading'] = heading_map.CANON.get(k, h)
        elif kind == 'lift':
            s['heading'] = heading_map.CANON.get(k, h)
            s['body'] = h + '\n' + (s.get('body') or '')
    return secs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--refresh-dir', required=True)
    ap.add_argument('--xlsx')
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()

    rdir = Path(args.refresh_dir)
    manifest = json.load(open(rdir / 'manifest.json', encoding='utf-8'))
    changed = sorted(fn for fn, r in manifest.items() if r['status'] == 'changed')
    removed = sorted(fn for fn, r in manifest.items() if r['status'] == 'removed')
    errors = sorted(fn for fn, r in manifest.items() if r['status'] == 'error')
    print(f'== {"APPLYING" if args.apply else "DRY RUN - nothing will be written"} ==')
    print(f'  bytes changed {len(changed)} | removed at Medsafe {len(removed)} | fetch errors {len(errors)}')

    text_changed, byte_only, refused = [], [], []
    regen_ids, new_text = [], {}
    backup = {}
    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()
        for fn in changed:
            pdf = rdir / 'pdfs' / fn
            cur.execute("select id, source_url, source_type from cmi_documents where source_filename=%s "
                        "and withdrawn_at is null order by id", (fn,))
            did, url, stype = cur.fetchone()
            if stype == 'datasheet':
                # A Medsafe data sheet (parse_datasheet.py), loaded for a medicine
                # with no consumer leaflet. Never read it with the CMI parser.
                parsed = parse_datasheet.parse(pdf)
                secs = parsed.get('sections') or {}
                text = parsed.get('text') or parse_cmi.extract_text(pdf)
            else:
                parsed = parse_cmi.parse(pdf)
                secs = apply_heading_rules(parsed.get('sections') or {})
                text = parse_cmi.extract_text(pdf)
            cur.execute("select ordinal, heading, section_key, body from cmi_sections "
                        "where document_id=%s order by ordinal", (did,))
            old = cur.fetchall()
            old_by_key = {k: b for _, _, k, b in old}
            old_len = sum(len(b or '') for _, _, _, b in old)
            new_len = sum(len(s['body']) for s in secs.values())
            vdate = version_date(text)
            if stype == 'datasheet' and parsed.get('revised'):
                vdate = dt.date.fromisoformat(parsed['revised'])

            if len(secs) < len(old) or new_len < 0.5 * old_len:
                refused.append((fn, len(old), len(secs), old_len, new_len))
                print(f'  REFUSED {fn}: parse has {len(secs)} sections / {new_len} chars, '
                      f'stored has {len(old)} / {old_len} - kept the stored text')
                continue

            diff = sorted(k for k in set(old_by_key) | set(secs)
                          if norm(old_by_key.get(k)) != norm((secs.get(k) or {}).get('body')))
            if not diff:
                byte_only.append(fn)
            else:
                text_changed.append((fn, diff, vdate))
                new_text[fn] = text
                cur.execute("""select id from answers where source_url=%s and intent = any(%s)
                               and generated_by is not null and generated_by <> 'raw-section'""",
                            (url, diff))
                ids = [r[0] for r in cur.fetchall()]
                regen_ids += ids
                print(f'  TEXT CHANGED {fn}: sections {", ".join(diff)}; version {vdate}; '
                      f'{len(ids)} answer(s) to regenerate')
                backup[fn] = {'document_id': did, 'sections': [
                    {'ordinal': o, 'heading': h, 'section_key': k, 'body': b} for o, h, k, b in old]}

            if args.apply:
                if diff:
                    cur.execute("delete from cmi_sections where document_id=%s", (did,))
                    cur.executemany(
                        "insert into cmi_sections (document_id, ordinal, heading, section_key, body) "
                        "values (%s,%s,%s,%s,%s)",
                        [(did, i, s['heading'][:400], k, s['body'])
                         for i, (k, s) in enumerate(secs.items())])
                cur.execute("update cmi_documents set source_hash=%s, "
                            "cmi_version_date=coalesce(%s, cmi_version_date), fetched_at=now() "
                            "where id=%s", (manifest[fn]['new_sha'], vdate, did))

        stamp = dt.date.today().isoformat()
        if args.apply:
            json.dump(backup, open(rdir / f'sections-backup-{stamp}.json', 'w', encoding='utf-8'),
                      ensure_ascii=False, indent=1)
            conn.commit()
            print('\nCOMMITTED. Old sections saved to', rdir / f'sections-backup-{stamp}.json')
        else:
            conn.rollback()

    out = {'text_changed': [{'file': f, 'sections': d, 'version': str(v)} for f, d, v in text_changed],
           'byte_only': byte_only, 'refused': [r[0] for r in refused],
           'removed': removed, 'errors': errors, 'regen_ids': sorted(regen_ids)}
    json.dump(out, open(rdir / ('apply-result.json' if args.apply else 'dryrun-result.json'), 'w',
                        encoding='utf-8'), indent=1)

    if args.apply and args.xlsx and new_text:
        import pandas as pd
        bak = args.xlsx.replace('.xlsx', f'.backup-{stamp}.xlsx')
        if not os.path.exists(bak):
            shutil.copy(args.xlsx, bak)
        df = pd.read_excel(args.xlsx)
        hit = df.Filename.isin(new_text)
        df.loc[hit, 'Content'] = df.loc[hit, 'Filename'].map(new_text)
        df.to_excel(args.xlsx, index=False)
        print(f'  raw text refreshed for {int(hit.sum())} leaflet(s) in {args.xlsx} (backup {bak})')

    print(f'\n-- result ------------------------------------------------')
    print(f'  text changed        {len(text_changed)}')
    print(f'  byte-only change    {len(byte_only)}')
    print(f'  parse refused       {len(refused)}')
    print(f'  removed at Medsafe  {len(removed)}')
    print(f'  fetch errors        {len(errors)}')
    print(f'  answers to regenerate {len(regen_ids)}')
    if removed:
        print('  removed:', ', '.join(removed))


if __name__ == '__main__':
    main()
