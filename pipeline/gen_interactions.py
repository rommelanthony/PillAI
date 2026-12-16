#!/usr/bin/env python3
"""
gen_interactions.py - interaction checker data: what each Medsafe leaflet says
about the person's other medicines. Found by text matching (no model), and
served only after a pharmacist approves each quote.

  python gen_interactions.py sync [--out runs/interactions.jsonl] [--commit | --report-only]
      Reads every live consumer leaflet, finds the medicines named in its
      "other medicines" passage (interaction_mentions.py), inserts new
      candidates (reviewed_at NULL) and marks stale every row whose leaflet
      text changed or was withdrawn. Idempotent: run it after every Medsafe
      refresh. Dry run (rolled back) without --commit.
  python gen_interactions.py export --xlsx "Pill-AI interactions review.xlsx" [--limit N]
      Unreviewed candidates -> a workbook for the pharmacist, most-shared
      medicines first.
  python gen_interactions.py import --xlsx "Pill-AI interactions review.xlsx" [--apply]
      APPROVE publishes the quote; REJECT (wrong match, allergy line, not an
      interaction) keeps it hidden for good; blank is left alone.

  python gen_interactions.py export-curated --xlsx "Pill-AI curated interaction review.xlsx"
  python gen_interactions.py import-curated --xlsx "Pill-AI curated interaction review.xlsx" [--apply]
      The short review (Rommel, 14 Dec 2026): one decision per curated
      high-risk pair in api/_lib/curatedPairs.js, not per leaflet line. Only
      approved curated pairs can show anything in the app beyond "ask your
      pharmacist". APPROVE/EDIT writes the pair's warning and the
      pharmacist's name into curatedPairs.js (commit it); "use quote" Y also
      approves that leaflet line for the pair in the database.

Nothing here sets reviewed_at except `import` and `import-curated`, from a named reviewer's
decision. Data-sheet-only medicines are skipped: their section 4.5 is written
for prescribers and is not stored.
"""
import argparse, json, os, sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, 'patient_layer'))
import psycopg  # noqa: E402
import db  # noqa: E402
import hashlib  # noqa: E402
from interaction_mentions import Names, candidates, qhash, squash  # noqa: E402

GENERATED_BY = 'interaction-mentions-v2'
CLASSES = os.path.join(HERE, 'interaction_classes.json')
CURATED_JS = os.path.join(HERE, '..', 'api', '_lib', 'curatedPairs.js')


def load_curated():
    js = open(CURATED_JS, encoding='utf-8').read()
    return js, json.loads(js[js.index('/*BEGIN*/') + 9:js.index('/*END*/')])


def save_curated(js, data):
    a, b = js.index('/*BEGIN*/') + 9, js.index('/*END*/')
    open(CURATED_JS, 'w', encoding='utf-8').write(js[:a] + json.dumps(data, indent=1, ensure_ascii=False) + js[b:])


def leaflet_hash(text):
    return hashlib.sha256(squash(text).encode('utf-8')).hexdigest()[:32]


def load(cur):
    cur.execute("select id, key, generic_name from medicines where is_active")
    meds = cur.fetchall()
    cur.execute("select medicine_id, name, kind from medicine_names")
    names = cur.fetchall()
    # Each leaflet's whole text, headings included, in reading order.
    cur.execute("""select d.id, d.medicine_id, d.source_url, s.heading, s.body
                   from cmi_documents d
                   join medicines m on m.id = d.medicine_id and m.is_active
                   join cmi_sections s on s.document_id = d.id
                   where d.withdrawn_at is null and d.source_type = 'cmi'
                   order by d.id, s.ordinal""")
    docs = {}
    for did, mid, url, heading, body in cur.fetchall():
        d = docs.setdefault(did, dict(id=did, mid=mid, url=url, parts=[]))
        d['parts'] += [heading or '', body or '']
    for d in docs.values():
        d['text'] = '\n'.join(d.pop('parts'))
    return meds, names, list(docs.values())


def cmd_sync(a):
    classes = json.load(open(CLASSES, encoding='utf-8'))['classes']
    with psycopg.connect(db.dsn()) as conn:
        cur = conn.cursor()
        meds, names, docs = load(cur)
        lex = Names(meds, names, classes)
        rows = []
        for d in docs:
            h = leaflet_hash(d['text'])
            d['hash'] = h
            for c in candidates(d['text'], d['mid'], lex, d['url'].rsplit('/', 1)[-1]):
                rows.append(dict(c, leaflet_medicine_id=d['mid'], document_id=d['id'],
                                 source_url=d['url'], source_hash=h, quote_hash=qhash(c['quote'])))
        if a.report_only:
            pairs = {(r['leaflet_medicine_id'], r['other_medicine_id']) for r in rows}
            lines = {(r['document_id'], r['quote_hash']) for r in rows}
            print(f'interactions (report only): {len(docs)} leaflets | {len(rows)} mentions '
                  f'({dict(Counter(r["match_kind"] for r in rows))}) | {len(pairs)} medicine pairs | '
                  f'{len(lines)} leaflet lines to review')
        if a.out:
            os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
            with open(a.out, 'w', encoding='utf-8') as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + '\n')
        if a.report_only:
            return

        cur.executemany("""insert into interaction_mentions
                             (leaflet_medicine_id, other_medicine_id, document_id, source_url, quote, quote_hash,
                              matched_term, match_kind, source_hash, generated_by)
                           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                           on conflict (document_id, other_medicine_id, quote_hash, source_hash) do nothing""",
                        [(r['leaflet_medicine_id'], r['other_medicine_id'], r['document_id'], r['source_url'],
                          r['quote'], r['quote_hash'], r['matched_term'], r['match_kind'], r['source_hash'],
                          GENERATED_BY) for r in rows])
        inserted = cur.rowcount  # psycopg 3 sums executemany rows; conflicts count 0

        # Stale: the leaflet is withdrawn or gone, its text changed, or the
        # line no longer names that medicine.
        live = {d['id']: d['hash'] for d in docs}
        current = {(r['document_id'], r['other_medicine_id'], r['quote_hash'], r['source_hash']) for r in rows}
        cur.execute("""select id, document_id, other_medicine_id, quote_hash, source_hash
                       from interaction_mentions where not is_stale""")
        stale = Counter()
        for iid, did, oid, qh, sh in cur.fetchall():
            if did not in live:
                why = 'leaflet withdrawn'
            elif live[did] != sh:
                why = 'leaflet updated'
            elif (did, oid, qh, sh) not in current:
                why = 'no longer matched'
            else:
                continue
            cur.execute("""update interaction_mentions set is_stale = true, stale_at = now(), stale_reason = %s
                           where id = %s""", (why, iid))
            stale[why] += 1

        pairs = {(r['leaflet_medicine_id'], r['other_medicine_id']) for r in rows}
        kinds = Counter(r['match_kind'] for r in rows)
        print(f'interactions: {len(docs)} leaflets | {len(rows)} mentions ({dict(kinds)}) | '
              f'{len(pairs)} medicine pairs | new {inserted} | stale {dict(stale)}')
        conn.commit() if a.commit else conn.rollback()
        print('COMMITTED' if a.commit else 'DRY RUN - rolled back')


HEAD = ['mention_ids', 'leaflet medicine', 'names', 'match', 'leaflet quote', 'leaflet',
        'decision', 'wrong matches', 'note', 'reviewer']


def cmd_export(a):
    """One row per leaflet line: a line naming five medicines is one decision."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment
    from openpyxl.worksheet.datavalidation import DataValidation
    with psycopg.connect(db.dsn()) as conn:
        cur = conn.cursor()
        # Lines naming medicines that many leaflets name come first: they
        # matter to the most people.
        cur.execute("""with c as (select other_medicine_id, count(distinct leaflet_medicine_id) n
                                  from interaction_mentions group by 1)
                       select string_agg(i.id::text, ',' order by mo.generic_name), ml.generic_name,
                              string_agg(mo.generic_name, '; ' order by mo.generic_name),
                              string_agg(distinct i.match_kind || ': ' || i.matched_term, '; '),
                              i.quote, i.source_url, max(c.n)
                       from interaction_mentions i
                       join medicines ml on ml.id = i.leaflet_medicine_id
                       join medicines mo on mo.id = i.other_medicine_id
                       join c on c.other_medicine_id = i.other_medicine_id
                       where i.reviewed_at is null and not i.is_stale
                         and coalesce(i.review_decision, '') <> 'REJECT'
                       group by i.document_id, i.quote_hash, i.source_hash, ml.generic_name, i.quote, i.source_url
                       order by max(c.n) desc, ml.generic_name""")
        rows = cur.fetchall()
    if a.limit:
        rows = rows[:a.limit]
    wb = Workbook(); ws = wb.active; ws.title = 'Interactions'
    ws.append(['Pill-AI interaction review. Each row is one line of a Medsafe leaflet (first medicine) that names '
               'the medicines in "names". APPROVE if the line really is about taking them together: it is then '
               'shown word for word, with the leaflet link and "talk to your pharmacist". If some names are wrong '
               'matches, list them in "wrong matches" (they are rejected, the rest approved). REJECT the whole line '
               'if it is not an interaction (allergy line, ingredients, wrong medicine) and say why. Blank = skip.'])
    ws.append(HEAD)
    for c in ws[2]:
        c.font = Font(bold=True)
    for ids, lm, names, match, quote, url, _n in rows:
        ws.append([ids, lm, names, match, quote, url, '', '', '', ''])
    dv = DataValidation(type='list', formula1='"APPROVE,REJECT"', allow_blank=True)
    ws.add_data_validation(dv); dv.add(f'G3:G{max(3, ws.max_row)}')
    for col, w in zip('ABCDEFGHIJ', (12, 22, 26, 22, 70, 30, 12, 20, 24, 14)):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=3):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical='top')
    wb.save(a.xlsx)
    print(f'{len(rows)} leaflet line(s) to review -> {a.xlsx}')


def cmd_import(a):
    from openpyxl import load_workbook
    ws = load_workbook(a.xlsx, data_only=True)['Interactions']
    head = [str(c.value or '').strip().lower() for c in ws[2]]
    col = {k: head.index(k) for k in ('mention_ids', 'decision', 'wrong matches', 'note', 'reviewer')}
    todo = []
    for row in ws.iter_rows(min_row=3, values_only=True):
        if row[col['mention_ids']] is None:
            continue
        dec = str(row[col['decision']] or '').strip().upper()
        if not dec:
            continue
        ids = [int(x) for x in str(row[col['mention_ids']]).split(',') if x.strip()]
        if dec not in ('APPROVE', 'REJECT'):
            print(f'  mentions {ids}: unknown decision {dec!r}, skipped'); continue
        who = str(row[col['reviewer']] or '').strip()
        if not who:
            print(f'  mentions {ids}: no reviewer name, skipped'); continue
        wrong = {x.strip().lower() for x in str(row[col['wrong matches']] or '').replace(';', ',').split(',') if x.strip()}
        todo.append((ids, dec, wrong, str(row[col['note']] or '').strip() or None, who))
    with psycopg.connect(db.dsn()) as conn:
        cur = conn.cursor()
        n = Counter()
        for ids, dec, wrong, note, who in todo:
            cur.execute("""select i.id, i.is_stale, lower(m.generic_name) from interaction_mentions i
                           join medicines m on m.id = i.other_medicine_id where i.id = any(%s)""", (ids,))
            found = cur.fetchall()
            n['missing'] += len(ids) - len(found)
            unknown = wrong - {g for _, _, g in found}
            if unknown:
                print(f'  mentions {ids}: "wrong matches" names not in this row {sorted(unknown)}, row skipped')
                n['skipped'] += 1; continue
            for iid, stale, generic in found:
                if stale:
                    n['stale'] += 1; print(f'  mention {iid} went stale since export, not published'); continue
                d = 'REJECT' if dec == 'REJECT' or generic in wrong else 'APPROVE'
                why = note if d == dec else (f'wrong match. {note}' if note else 'wrong match')
                cur.execute("""update interaction_mentions set review_decision = %s, review_note = %s, reviewed_by = %s,
                                 reviewed_at = case when %s then now() else null end where id = %s""",
                            (d, why, who, d == 'APPROVE', iid))
                n[d] += 1
        print(f'approve {n["APPROVE"]} | reject {n["REJECT"]} | not found {n["missing"]} | stale {n["stale"]} '
              f'| rows skipped {n["skipped"]}')
        conn.commit() if a.apply else conn.rollback()
        print('APPLIED' if a.apply else 'DRY RUN - nothing changed (add --apply)')


CUR_HEAD = ['#', 'group', 'medicine a', 'medicine b', 'leaflet lines found', 'best leaflet quote', 'leaflet',
            'quote_ref', 'draft warning', 'decision', 'final warning', 'use quote', 'reviewer']


def _pair_rows(cur):
    """Live, unrejected mentions with the ingredients of both medicines."""
    from interaction_mentions import base_key
    cur.execute("select id, key from medicines")
    ing = {i: [base_key(p) for p in k.split('-with-')] for i, k in cur.fetchall()}
    cur.execute("""select id, leaflet_medicine_id, other_medicine_id, document_id, quote_hash, quote, source_url
                   from interaction_mentions where not is_stale and coalesce(review_decision, '') <> 'REJECT'""")
    by = {}
    for r in cur.fetchall():
        for x in ing.get(r[1], []):
            for y in ing.get(r[2], []):
                by.setdefault(frozenset((x, y)), []).append(r)
    return base_key, by


def cmd_export_curated(a):
    """Plain export (no suggestions) of the curated pairs, for later reviews."""
    from openpyxl import Workbook
    _, data = load_curated()
    with psycopg.connect(db.dsn()) as conn:
        base_key, by = _pair_rows(conn.cursor())
    wb = Workbook(); ws = wb.active; ws.title = 'Pairs'
    ws.append(['Pill-AI curated pair review: one decision per pair (APPROVE, EDIT with "final warning", REJECT). '
               '"use quote" Y also shows the leaflet line. A reviewer name is required.'])
    ws.append(CUR_HEAD)
    for i, p in enumerate(data['pairs'], 1):
        rs = by.get(frozenset((base_key(p['a']), base_key(p['b']))), [])
        rs = sorted(rs, key=lambda r: len(r[5]))
        q = rs[0] if rs else None
        ws.append([i, p['group'], p['a'], p['b'], len({(r[3], r[4]) for r in rs}), q[5] if q else '',
                   q[6] if q else '', f'{q[3]}:{q[4]}' if q else '', p['warning'], '', '', '', ''])
    wb.save(a.xlsx)
    print(f"{len(data['pairs'])} curated pair(s) -> {a.xlsx}")


def cmd_import_curated(a):
    """Reads the Pairs sheet (header on row 2; extra suggestion columns are ignored)."""
    from openpyxl import load_workbook
    from datetime import date
    js, data = load_curated()
    ws = load_workbook(a.xlsx, data_only=True)['Pairs']
    head = [str(c.value or '').strip().lower() for c in ws[2]]
    col = lambda k: head.index(k)
    want = {}
    for row in ws.iter_rows(min_row=3, values_only=True):
        dec = str(row[col('decision')] or '').strip().upper()
        if not dec:
            continue
        pa, pb = str(row[col('medicine a')]).strip(), str(row[col('medicine b')]).strip()
        who = str(row[col('reviewer')] or '').strip()
        if dec not in ('APPROVE', 'EDIT', 'REJECT') or not who:
            print(f'  {pa} + {pb}: decision {dec!r} / reviewer {who!r} not usable, skipped'); continue
        final = str(row[col('final warning')] or '').strip()
        if dec == 'EDIT' and not final:
            print(f'  {pa} + {pb}: EDIT without a final warning, skipped'); continue
        want[(pa, pb)] = (dec, final, str(row[col('use quote')] or '').strip().upper() == 'Y',
                          str(row[col('quote_ref')] or '').strip(), who)
    n = Counter()
    with psycopg.connect(db.dsn()) as conn:
        cur = conn.cursor()
        base_key, by = _pair_rows(cur)
        for p in data['pairs']:
            w = want.get((p['a'], p['b']))
            if not w:
                continue
            dec, final, use_quote, ref, who = w
            if dec == 'REJECT':
                p.update(approved=False, approved_by=who, approved_on=str(date.today()), rejected=True)
                n['reject'] += 1; continue
            if dec == 'EDIT':
                p['warning'] = final
            p.update(approved=True, approved_by=who, approved_on=str(date.today()))
            p.pop('rejected', None)
            n['approve'] += 1
            if use_quote and ':' in ref:
                did, qh = ref.split(':', 1)
                ids = [r[0] for r in by.get(frozenset((base_key(p['a']), base_key(p['b']))), [])
                       if str(r[3]) == did and r[4] == qh]
                if not ids:
                    print(f"  {p['a']} + {p['b']}: quote {ref} not found or stale, warning only"); n['quote missing'] += 1
                    continue
                cur.execute("""update interaction_mentions set review_decision = 'APPROVE', reviewed_by = %s,
                                 review_note = 'curated pair review', reviewed_at = now() where id = any(%s)""", (who, ids))
                n['quotes'] += len(ids)
        print(f"pairs approved {n['approve']} | rejected {n['reject']} | quote rows approved {n['quotes']} "
              f"| quotes missing {n['quote missing']}")
        if a.apply:
            conn.commit(); save_curated(js, data)
            print('APPLIED. Commit api/_lib/curatedPairs.js so the app picks up the approved pairs.')
        else:
            conn.rollback(); print('DRY RUN - nothing changed (add --apply)')


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest='cmd', required=True)
    s = sp.add_parser('sync'); s.add_argument('--out'); s.add_argument('--commit', action='store_true')
    s.add_argument('--report-only', action='store_true', help='read leaflets, write --out and counts, touch no table')
    e = sp.add_parser('export'); e.add_argument('--xlsx', default='Pill-AI interactions review.xlsx')
    e.add_argument('--limit', type=int, default=0)
    i = sp.add_parser('import'); i.add_argument('--xlsx', required=True); i.add_argument('--apply', action='store_true')
    ec = sp.add_parser('export-curated'); ec.add_argument('--xlsx', default='Pill-AI curated interaction review.xlsx')
    ic = sp.add_parser('import-curated'); ic.add_argument('--xlsx', required=True); ic.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    {'sync': cmd_sync, 'export': cmd_export, 'import': cmd_import,
     'export-curated': cmd_export_curated, 'import-curated': cmd_import_curated}[a.cmd](a)


if __name__ == '__main__':
    main()
