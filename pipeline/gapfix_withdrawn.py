"""
gapfix_withdrawn.py - step 1 of the 12 Dec gap fix: act on the leaflets that
Medsafe no longer serves at the URL the corpus holds.

Input: withdrawn-match.json (withdrawn_match.py) + decisions_overrides.json
(hand decisions, which win). Per document type:

  moved / renamed   same product, new address. The document row is updated IN
                    PLACE (url, filename, hash, sections from the new PDF) and
                    its answers' source_url follows. Answers whose section text
                    changed are listed for regeneration.
  other_brand       another brand's CMI for the same generic and form. Added as
                    a new document on the same medicine; the old one is marked
                    withdrawn and its answers are listed for regeneration.
  sibling           the medicine still has a live CMI for that form. Old one
                    marked withdrawn; answers listed for regeneration (the
                    generator then reads the sibling).
  datasheet         only a Medsafe data sheet exists. Recorded (replaced_by,
                    replacement_type) but NOT loaded - parse_cmi.py reads the
                    consumer CMI layout only. Marked withdrawn; answers marked
                    is_stale for the pharmacist.
  none / duplicate  marked withdrawn; answers marked is_stale.

Nothing is deleted. A new PDF whose parse is thinner than what is stored is
refused, the same rule refresh_apply.py uses.

    python gapfix_withdrawn.py --dsn ... --dir cmi_gapfix_2026-12-12 [--apply]
"""
import argparse, hashlib, json, re, time, urllib.parse, urllib.request
from pathlib import Path
import psycopg
import parse_cmi

UA = 'Mozilla/5.0 (compatible; corpus-refresh/1.0; one request per second)'
DDL = """
alter table cmi_documents add column if not exists source_type text not null default 'cmi';
alter table cmi_documents add column if not exists withdrawn_at timestamptz;
alter table cmi_documents add column if not exists replaced_by text;
alter table cmi_documents add column if not exists replacement_type text;
alter table cmi_documents add column if not exists withdrawn_note text;
"""


def norm(s):
    return re.sub(r'\s+', ' ', s or '').strip().lower()


def get_pdf(url, dest):
    if dest.exists():
        return dest.read_bytes()
    time.sleep(2.5)
    req = urllib.request.Request(urllib.parse.quote(url, safe=':/%'), headers={'User-Agent': UA})
    body = urllib.request.urlopen(req, timeout=60).read()
    if body[:5] != b'%PDF-':
        raise RuntimeError(f'not a PDF: {url}')
    dest.write_bytes(body)
    return body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--dir', required=True)
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    d = Path(a.dir)
    (d / 'pdfs').mkdir(exist_ok=True)
    recs = json.load(open(d / 'withdrawn-match.json', encoding='utf-8'))
    hand = json.load(open(d / 'decisions_overrides.json', encoding='utf-8'))
    for r in recs:
        if r['file'] in hand:
            r.update({k: v for k, v in hand[r['file']].items()})
            r['hand'] = True
    print(f'== {"APPLYING" if a.apply else "DRY RUN - nothing will be written"} ==')

    regen, stale, report, new_text = [], [], [], {}
    with psycopg.connect(a.dsn) as conn:
        cur = conn.cursor()
        cur.execute(DDL)
        for r in recs:
            t, did, old_url = r['type'], r['document_id'], r['old_url']
            cur.execute("""select id, intent from answers where source_url=%s
                           and generated_by is not null and generated_by <> 'raw-section'""", (old_url,))
            answers = cur.fetchall()
            line = {'file': r['file'], 'medicine': r['medicine'], 'form': r['form'], 'type': t,
                    'replacement': r.get('url'), 'answers': [x[0] for x in answers],
                    'note': r.get('note', ''), 'action': ''}

            if t in ('moved', 'renamed', 'other_brand'):
                fn = r['url'].rsplit('/', 1)[-1]
                try:
                    body = get_pdf(r['url'], d / 'pdfs' / fn)
                except Exception as e:
                    # Medsafe's own index still links some of these, to a
                    # page that is not there. Same outcome as no replacement.
                    t = line['type'] = 'none'
                    line['note'] = f'Medsafe index links {r["url"]} but it does not serve a PDF ({e.__class__.__name__}). ' + line['note']
                    line['action'] = f'withdrawn (broken Medsafe link); {len(answers)} answer(s) marked stale for the pharmacist'
                    stale += [i for i, _ in answers]
                    if a.apply:
                        cur.execute("""update cmi_documents set withdrawn_at=now(), replaced_by=null,
                                       replacement_type='none', withdrawn_note=%s where id=%s""", (line['note'], did))
                        if answers:
                            cur.execute("update answers set is_stale=true where id = any(%s)", ([i for i, _ in answers],))
                    report.append(line); print(f"  {r['file']:<44} none        {line['action']}")
                    continue
                parsed = parse_cmi.parse(d / 'pdfs' / fn)
                secs = parsed.get('sections') or {}
                cur.execute("select section_key, body from cmi_sections where document_id=%s", (did,))
                old = dict(cur.fetchall())
                if len(secs) < len(old) or sum(len(s['body']) for s in secs.values()) < 0.5 * sum(len(b or '') for b in old.values()):
                    line['action'] = f'REFUSED - new PDF parses to {len(secs)} sections vs {len(old)} stored; nothing changed'
                    report.append(line); print(f"  {r['file']}: {line['action']}")
                    continue
                diff = sorted(k for k in set(old) | set(secs)
                              if norm(old.get(k)) != norm((secs.get(k) or {}).get('body')))
                sha = hashlib.sha256(body).hexdigest()
                new_text[fn] = parse_cmi.extract_text(d / 'pdfs' / fn)
                if t in ('moved', 'renamed'):
                    ids = [i for i, intent in answers if intent in diff]
                    line['action'] = (f'updated in place -> {fn}; sections changed: {", ".join(diff) or "none"}; '
                                      f'{len(ids)} answer(s) to regenerate')
                    regen += ids
                    if a.apply:
                        cur.execute("""update cmi_documents set source_url=%s, source_filename=%s, source_hash=%s,
                                       fetched_at=now() where id=%s""", (r['url'], fn, sha, did))
                        cur.execute("update answers set source_url=%s where source_url=%s", (r['url'], old_url))
                        if diff:
                            cur.execute("delete from cmi_sections where document_id=%s", (did,))
                            cur.executemany("insert into cmi_sections (document_id, ordinal, heading, section_key, body) "
                                            "values (%s,%s,%s,%s,%s)",
                                            [(did, i, s['heading'][:400], k, s['body']) for i, (k, s) in enumerate(secs.items())])
                else:  # other_brand
                    line['action'] = f'added {fn} to {r["medicine"]}; old leaflet withdrawn; {len(answers)} answer(s) to regenerate'
                    regen += [i for i, _ in answers]
                    if a.apply:
                        cur.execute("""insert into cmi_documents (medicine_id, source_url, source_filename, source_hash,
                                       raw_text, is_stale, form_group, fetched_at, source_type)
                                       select medicine_id, %s, %s, %s, null, false, form_group, now(), 'cmi'
                                       from cmi_documents where id=%s returning id""", (r['url'], fn, sha, did))
                        nid = cur.fetchone()[0]
                        cur.executemany("insert into cmi_sections (document_id, ordinal, heading, section_key, body) "
                                        "values (%s,%s,%s,%s,%s)",
                                        [(nid, i, s['heading'][:400], k, s['body']) for i, (k, s) in enumerate(secs.items())])
                        cur.execute("""update cmi_documents set withdrawn_at=now(), replaced_by=%s,
                                       replacement_type='other_brand', withdrawn_note=%s where id=%s""",
                                    (r['url'], r.get('note', ''), did))
            elif t == 'sibling':
                line['action'] = f'withdrawn; medicine keeps {r["url"].rsplit("/", 1)[-1]}; {len(answers)} answer(s) to regenerate'
                regen += [i for i, _ in answers]
                if a.apply:
                    cur.execute("""update cmi_documents set withdrawn_at=now(), replaced_by=%s,
                                   replacement_type='sibling', withdrawn_note=%s where id=%s""",
                                (r['url'], r.get('note', ''), did))
            else:  # datasheet, none, duplicate
                line['action'] = f'withdrawn{" (data sheet recorded, not loaded)" if t == "datasheet" else ""}; ' \
                                 f'{len(answers)} answer(s) marked stale for the pharmacist'
                stale += [i for i, _ in answers]
                if a.apply:
                    cur.execute("""update cmi_documents set withdrawn_at=now(), replaced_by=%s,
                                   replacement_type=%s, withdrawn_note=%s where id=%s""",
                                (r.get('url'), t, r.get('note', ''), did))
                    if answers:
                        cur.execute("update answers set is_stale=true where id = any(%s)", ([i for i, _ in answers],))
            report.append(line)
            print(f"  {r['file']:<44} {t:<11} {line['action']}")

        if a.apply:
            conn.commit(); print('\nCOMMITTED.')
        else:
            conn.rollback()

    json.dump({'regen_ids': sorted(set(regen)), 'stale_ids': sorted(set(stale)), 'report': report},
              open(d / ('withdrawn-apply.json' if a.apply else 'withdrawn-dryrun.json'), 'w', encoding='utf-8'), indent=1)
    if a.apply:
        json.dump(new_text, open(d / 'new_raw_text.json', 'w', encoding='utf-8'), ensure_ascii=False)
    from collections import Counter
    print('\n', dict(Counter(x['type'] for x in report)))
    print(f'  answers to regenerate {len(set(regen))} | answers marked stale {len(set(stale))}')


if __name__ == '__main__':
    main()
