#!/usr/bin/env python3
"""
datasheet_load.py - step 2 of the data-sheet reader (13 Dec 2026).

Loads chosen Medsafe data sheets for medicines that have NO live consumer
leaflet, then (after generate_answers.py) un-stales the new answers.

The plan file is a JSON list, one entry per data sheet to load:

    [{"medicine_id": 27, "file": "dp-allopurinoltab.pdf",
      "url": "https://www.medsafe.govt.nz/profs/Datasheet/d/dp-allopurinoltab.pdf",
      "form": "Tablet", "form_group": "oral_solid"}]     # form_group optional

Three commands, each safe to repeat:

  check     parse every planned PDF and report what it found. Writes nothing.
            Refuses an entry whose medicine has a live CMI (the CMI stays the
            source of truth), whose parse lacks used_for or dose, or whose URL
            is already loaded.
  load      check, then: snapshot every answer (answer_snapshots,
            label pre-datasheet-<date>) and back up the affected medicines'
            documents and answers to <dir>/backup-<date>.json; insert each data
            sheet as a cmi_documents row with source_type = 'datasheet' and
            source_filename 'DS_<file>' (so it can never collide with a CMI of
            the same name), plus its sections; add its text to
            raw_text_full.json and its hash to refresh-state.json so the weekly
            refresh treats it like any other document. Without --apply the
            whole transaction is rolled back.
  finalize  after generate_answers.py: answers written from a data sheet in
            this run are marked not stale (an old answer of a withdrawn
            leaflet in the same slot was stale). reviewed_at is never set:
            every answer stays "not checked by our pharmacist yet".

    python datasheet_load.py check    --dir datasheet_2026-12-13 --plan plan.json
    python datasheet_load.py load     --dir datasheet_2026-12-13 --plan plan.json [--apply]
    python generate_answers.py --dsn ... --medicines <ids printed by load> --regenerate
    python datasheet_load.py finalize --dir datasheet_2026-12-13 --since <time printed by load> [--apply]
"""
import argparse, datetime as dt, hashlib, json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'patient_layer'))

import psycopg
import parse_datasheet

RAW_JSON = HERE / 'raw_text_full.json'
STATE = HERE / 'refresh-state.json'
MIN_CHARS = 800

FORM_RULES = [
    (r'sublingual', 'sublingual'),
    (r'inject|infusion|intravenous|concentrate for', 'injection'),
    (r'eye|ear|ophthalmic|otic', 'eye_ear'),
    (r'nasal', 'nasal'),
    (r'inhal', 'inhaled'),
    (r'suppositor|pessar|enema|rectal|vaginal', 'rectal_vaginal'),
    (r'oral (?:solution|liquid|suspension|drops)|syrup|elixir|mixture|for oral suspension|granules', 'oral_liquid'),
    # before topical: "soft gelatin capsule" is swallowed, not a gel
    (r'tablet|capsule|lozenge|caplet', 'oral_solid'),
    (r'cream|ointment|\bgel\b|lotion|patch|transdermal|topical|cutaneous|paint', 'topical'),
]


def form_group_of(form_text):
    t = (form_text or '').lower()
    for rx, fg in FORM_RULES:
        if re.search(rx, t):
            return fg
    return 'unknown'


def sha(b):
    return hashlib.sha256(b).hexdigest()


def get_dsn(a):
    if a.dsn:
        return a.dsn
    import db
    return db.dsn()


def check(cur, a, plan):
    ok, refused = [], []
    for e in plan:
        mid, fn, url = int(e['medicine_id']), e['file'], e['url']
        pdf = Path(a.dir) / 'pdfs' / fn
        why = None
        cur.execute("select generic_name, is_active from medicines where id=%s", (mid,))
        m = cur.fetchone()
        if not m:
            why = 'no such medicine'
        elif not m[1]:
            why = 'medicine is not active'
        if not why:
            cur.execute("""select count(*) from cmi_documents where medicine_id=%s and withdrawn_at is null
                           and source_type='cmi'""", (mid,))
            if cur.fetchone()[0]:
                why = 'medicine has a live consumer leaflet - the CMI is the source of truth'
        if not why:
            cur.execute("select id from cmi_documents where source_url=%s", (url,))
            if cur.fetchone():
                why = 'this URL is already loaded'
        if not why and not pdf.exists():
            why = f'PDF not found: {pdf}'
        parsed = None
        if not why:
            parsed = parse_datasheet.parse(pdf)
            secs = parsed.get('sections') or {}
            total = sum(len(s['body']) for s in secs.values())
            if parsed.get('error'):
                why = parsed['error']
            elif 'used_for' not in secs or 'dose' not in secs:
                why = f'parse is missing {", ".join(k for k in ("used_for", "dose") if k not in secs)}'
            elif total < MIN_CHARS:
                why = f'parse is too thin ({total} chars)'
        name = m[0] if m else '?'
        if why:
            refused.append((mid, name, fn, why))
            print(f'  REFUSED {name} <- {fn}: {why}')
            continue
        fg = e.get('form_group') or form_group_of(e.get('form'))
        secs = parsed['sections']
        print(f'  ok {name} <- {fn} [{fg}] {parsed["layout"]}, revised {parsed["revised"]}: '
              + ', '.join(f'{k} {len(s["body"])}' for k, s in secs.items())
              + (f' | missing {parsed["missing"]}' if parsed['missing'] else ''))
        ok.append(dict(e, medicine_id=mid, name=name, form_group=fg, parsed=parsed,
                       sha=sha(pdf.read_bytes())))
    print(f'{len(ok)} ready, {len(refused)} refused')
    return ok, refused


def cmd_load(cur, conn, a, plan):
    ok, _ = check(cur, a, plan)
    if not ok:
        print('nothing to load'); return
    today = dt.date.today().isoformat()
    since = dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
    mids = sorted({e['medicine_id'] for e in ok})
    # backups first
    label = f'pre-datasheet-{today}'
    cur.execute("""insert into answer_snapshots (snapshot_label, answer_id, medicine_id, intent, lang,
                       form_group, body, source_url, generated_by, generated_at)
                   select %s, id, medicine_id, intent, lang, form_group, body, source_url, generated_by, generated_at
                   from answers on conflict do nothing""", (label,))
    print(f'snapshot {label}: {cur.rowcount} answers')
    cur.execute("""select row_to_json(a) from answers a where medicine_id = any(%s)""", (mids,))
    bak = {'answers': [r[0] for r in cur.fetchall()]}
    cur.execute("""select row_to_json(d) from (select id, medicine_id, source_url, source_filename, withdrawn_at,
                   replaced_by, replacement_type, source_type from cmi_documents where medicine_id = any(%s)) d""", (mids,))
    bak['documents'] = [r[0] for r in cur.fetchall()]
    Path(a.dir, f'backup-{today}.json').write_text(json.dumps(bak, default=str, indent=1), encoding='utf-8')

    loaded = []
    for e in ok:
        p = e['parsed']
        fn = 'DS_' + e['file']
        cur.execute("""insert into cmi_documents (medicine_id, source_url, source_filename, source_hash,
                           cmi_version_date, raw_text, form_group, source_type, fetched_at)
                       values (%s,%s,%s,%s,%s,%s,%s,'datasheet',now()) returning id""",
                    (e['medicine_id'], e['url'], fn, e['sha'], p['revised'], p['text'], e['form_group']))
        did = cur.fetchone()[0]
        cur.executemany("""insert into cmi_sections (document_id, ordinal, heading, section_key, body)
                           values (%s,%s,%s,%s,%s)""",
                        [(did, i, s['heading'], k, s['body']) for i, (k, s) in enumerate(p['sections'].items())])
        loaded.append({'document_id': did, 'medicine_id': e['medicine_id'], 'name': e['name'],
                       'file': fn, 'url': e['url'], 'form_group': e['form_group'], 'sha': e['sha']})
        print(f'  loaded document {did}: {e["name"]} <- {fn}')

    if not a.apply:
        conn.rollback()
        print('\nDRY RUN - rolled back. Re-run with --apply to write.')
        return
    conn.commit()
    raw = json.load(open(RAW_JSON, encoding='utf-8')) if RAW_JSON.exists() else {}
    st = json.load(open(STATE, encoding='utf-8')) if STATE.exists() else {}
    for e, l in zip(ok, loaded):
        raw[l['file']] = e['parsed']['text']
        st[l['file']] = l['sha']
    json.dump(raw, open(RAW_JSON, 'w', encoding='utf-8'), ensure_ascii=False)
    json.dump(st, open(STATE, 'w', encoding='utf-8'), indent=0, sort_keys=True)
    Path(a.dir, 'loaded.json').write_text(json.dumps({'since': since, 'documents': loaded}, indent=1), encoding='utf-8')
    print(f'\nCOMMITTED {len(loaded)} data sheet(s). raw_text_full.json and refresh-state.json updated '
          f'(run state_sync.py push).')
    print(f'next: python generate_answers.py --dsn <dsn> --medicines {",".join(map(str, mids))} --regenerate')
    print(f'then: python datasheet_load.py finalize --dir {a.dir} --since {since} --apply')


def cmd_finalize(cur, conn, a):
    loaded = json.loads(Path(a.dir, 'loaded.json').read_text(encoding='utf-8'))
    urls = [d['url'] for d in loaded['documents']]
    since = a.since or loaded['since']
    cur.execute("""update answers set is_stale=false, stale_reason=null, stale_at=null
                   where source_url = any(%s) and generated_at >= %s and reviewed_at is null
                     and generated_by like '%%+datasheet%%'
                   returning id, medicine_id, intent, form_group""", (urls, since))
    rows = cur.fetchall()
    cur.execute("""select m.generic_name, a.intent, a.form_group, a.id, a.is_stale
                   from answers a join medicines m on m.id=a.medicine_id
                   where a.source_url = any(%s) order by 1,2""", (urls,))
    for r in cur.fetchall():
        print('  ', *r)
    print(f'{len(rows)} data-sheet answer(s) marked live-but-unreviewed')
    if a.apply:
        conn.commit(); print('COMMITTED')
    else:
        conn.rollback(); print('DRY RUN - rolled back')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=('check', 'load', 'finalize'))
    ap.add_argument('--dir', required=True)
    ap.add_argument('--plan')
    ap.add_argument('--dsn')
    ap.add_argument('--since')
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    with psycopg.connect(get_dsn(a)) as conn:
        cur = conn.cursor()
        if a.cmd == 'finalize':
            return cmd_finalize(cur, conn, a)
        plan = json.loads(Path(a.plan).read_text(encoding='utf-8'))
        if a.cmd == 'check':
            check(cur, a, plan); conn.rollback()
        else:
            cmd_load(cur, conn, a, plan)


if __name__ == '__main__':
    main()
