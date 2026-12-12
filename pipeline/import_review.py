#!/usr/bin/env python3
"""
import_review.py - load a completed review workbook back into the database.

    python import_review.py --dsn "$dsn" --xlsx "Pill-AI review pack.xlsx"
    python import_review.py --dsn "$dsn" --xlsx "Pill-AI review pack.xlsx" --apply

Without --apply this changes nothing and prints what it would do.

This is the step that PUBLISHES. Setting reviewed_at is what makes an answer
visible to the public, so it is the most consequential command in the whole
pipeline, and it refuses to guess:

  - a blank decision is left alone, never published
  - EDIT with no corrected text is refused, not published as-is
  - REJECT and QUERY are recorded but stay unpublished
  - an answer_id that is not in the database is reported, not skipped silently
  - an answer already reviewed by someone else is reported before it is touched

Requires openpyxl.
"""

import argparse
import datetime as dt
import sys

try:
    import psycopg
except ImportError:
    sys.exit("pip install 'psycopg[binary]'")
try:
    from openpyxl import load_workbook
except ImportError:
    sys.exit("pip install openpyxl")


SHEETS = ('Tier 1', 'Tier 2', 'Tier 3', 'Untiered')

# Columns are found BY NAME, from the header in row 2, not by position.
#
# They used to be positional, which was fine until export_review.py gained a
# column. Every workbook exported before that change would then have been read
# with `Decision` shifted one place, and a reviewer's OK would have been filed
# as whatever sat beside it. A returning workbook is a signed record that may be
# weeks old and cannot be re-exported to match, so the reader has to fit the
# file rather than the file the reader.
WANTED = {
    'ID':        lambda h: h == 'answer_id',
    'MED':       lambda h: h == 'medicine',
    'INTENT':    lambda h: h == 'question',
    'BODY':      lambda h: h.startswith('answer shown'),
    'DECISION':  lambda h: h == 'decision',
    'CORRECTED': lambda h: h.startswith('corrected'),
    'NOTE':      lambda h: h == 'note',
    'WHO':       lambda h: h == 'reviewer',
}


def column_map(ws, sheet):
    """Header name -> index for this sheet. Exits if a column is missing."""
    head = next(ws.iter_rows(min_row=2, max_row=2, values_only=True), ())
    header = [str(c or '').strip().lower() for c in head]
    idx = {}
    for key, match in WANTED.items():
        found = [i for i, h in enumerate(header) if match(h)]
        if not found:
            sys.exit(f'Sheet "{sheet}": no column for {key}. The header row '
                     f'reads {header}. This does not look like a Pill-AI '
                     f'review pack.')
        idx[key] = found[0]
    return idx

REVIEW_DDL = """
alter table answers add column if not exists review_decision text;
alter table answers add column if not exists review_note text;
create table if not exists review_log (
    id           bigserial primary key,
    answer_id    bigint not null,
    decision     text not null,
    note         text,
    reviewer     text,
    body_before  text,
    body_after   text,
    imported_at  timestamptz not null default now()
);
comment on table review_log is
  'Every review decision ever imported, including ones later changed. The '
  'answers table holds the current state; this holds how it got there.';
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--xlsx', required=True)
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--reviewer', help='fallback initials when the Reviewer cell '
                                       'is blank')
    args = ap.parse_args()

    wb = load_workbook(args.xlsx, data_only=True)
    rows = []
    for name in SHEETS:
        if name not in wb.sheetnames:
            continue
        ws = wb[name]
        idx = column_map(ws, name)
        for r in ws.iter_rows(min_row=3, values_only=True):
            if not r or len(r) <= max(idx.values()) or r[idx['ID']] is None:
                continue
            rows.append((name, r, idx))

    print(f'{len(rows)} rows read from {args.xlsx}')
    if not rows:
        sys.exit('Nothing to import. Is this the right file?')

    ok = edit = reject = query = blank = 0
    problems, work = [], []

    for sheet, r, idx in rows:
        cell = lambda k: r[idx[k]]
        aid = cell('ID')
        dec = (str(cell('DECISION')).strip().upper() if cell('DECISION') else '')
        corrected = (cell('CORRECTED') or '').strip() \
            if isinstance(cell('CORRECTED'), str) else ''
        note = (cell('NOTE') or '').strip() if isinstance(cell('NOTE'), str) else ''
        who = (str(cell('WHO')).strip() if cell('WHO') else '') or (args.reviewer or '')

        if not dec:
            blank += 1
            continue
        if dec not in ('OK', 'EDIT', 'REJECT', 'QUERY'):
            problems.append((aid, sheet, f'decision {dec!r} is not one of '
                                         f'OK / EDIT / REJECT / QUERY'))
            continue
        if dec == 'EDIT' and not corrected:
            # Publishing the ORIGINAL text under an EDIT decision would be the
            # worst possible reading of an ambiguous row: the reviewer said the
            # wording was wrong and it would go live unchanged.
            problems.append((aid, sheet, 'EDIT with no corrected wording - refusing '
                                         'to publish the original'))
            continue
        if not who:
            problems.append((aid, sheet, 'no reviewer initials - a sign-off needs '
                                         'to be attributable (or pass --reviewer)'))
            continue

        ok += dec == 'OK'; edit += dec == 'EDIT'
        reject += dec == 'REJECT'; query += dec == 'QUERY'
        work.append((aid, dec, corrected, note, who))

    print(f'  OK       {ok:>5}   -> published')
    print(f'  EDIT     {edit:>5}   -> body replaced, then published')
    print(f'  REJECT   {reject:>5}   -> recorded, stays unpublished')
    print(f'  QUERY    {query:>5}   -> recorded, stays unpublished')
    print(f'  blank    {blank:>5}   -> untouched')
    if problems:
        print(f'\n  {len(problems)} row(s) REFUSED:')
        for aid, sheet, why in problems[:25]:
            print(f'    [{sheet}] answer {aid}: {why}')
        if len(problems) > 25:
            print(f'    ... and {len(problems) - 25} more')

    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()
        if args.apply:
            cur.execute(REVIEW_DDL)

        ids = [w[0] for w in work]
        cur.execute("select id, body, reviewed_by, reviewed_at, generated_by "
                    "from answers where id = any(%s)", (ids,))
        have = {i: (b, rb, ra) for i, b, rb, ra, g in cur.fetchall()
                if g is not None and g != 'raw-section'}
        # A `raw-section` row is seeded RAW LEAFLET TEXT, not an answer -- it is
        # what the generator reads, and it is unreadable prose full of PDF
        # artefacts. It must never be publishable, however it got into a
        # workbook, so it is dropped here rather than trusted.
        cur.execute("select id from answers where id = any(%s) "
                    "and (generated_by is null or generated_by = 'raw-section')",
                    (ids,))
        drafts = [r[0] for r in cur.fetchall()]
        if drafts:
            print(f'\n  {len(drafts)} row(s) in the workbook are raw-section DRAFTS, '
                  f'not answers - refusing to publish them: {drafts[:10]}')

        missing = [i for i in ids if i not in have]
        if missing:
            print(f'\n  {len(missing)} answer_id(s) are not in the database: '
                  f'{missing[:10]}')
            print('    The workbook is out of date, or answer_id was edited. '
                  'These are skipped.')

        already = [(i, have[i][1]) for i in ids
                   if i in have and have[i][2] is not None]
        if already:
            print(f'\n  {len(already)} answer(s) were already reviewed and will be '
                  f'OVERWRITTEN:')
            for i, rb in already[:10]:
                print(f'    answer {i} previously signed off by {rb}')

        published = changed = 0
        for aid, dec, corrected, note, who in work:
            if aid not in have:
                continue
            before = have[aid][0]
            after = corrected if dec == 'EDIT' else before
            publish = dec in ('OK', 'EDIT')
            changed += dec == 'EDIT' and after != before
            published += publish
            if not args.apply:
                continue
            cur.execute("""
                update answers
                   set body = %s,
                       review_decision = %s,
                       review_note = nullif(%s, ''),
                       reviewed_by = %s,
                       reviewed_at = case when %s then now() else null end
                 where id = %s
            """, (after, dec, note, who, publish, aid))
            cur.execute("""insert into review_log
                           (answer_id, decision, note, reviewer, body_before, body_after)
                           values (%s,%s,nullif(%s,''),%s,%s,%s)""",
                        (aid, dec, note, who, before, after))

        if args.apply:
            conn.commit()

        real = ("generated_by is not null and generated_by <> 'raw-section'")
        cur.execute(f"select count(*) from answers where reviewed_at is not null "
                    f"and {real}")
        live = cur.fetchone()[0]
        cur.execute(f"select count(*) from answers where reviewed_at is null "
                    f"and {real}")
        pending = cur.fetchone()[0]
        cur.execute("select count(*) from answers where generated_by = 'raw-section'")
        seeded = cur.fetchone()[0]

    print(f'\n  answers this run would publish   {published}')
    print(f'  bodies this run would rewrite    {changed}')
    print(f'\n  SERVED to the public now         {live}')
    print(f'  still awaiting review            {pending}')
    if seeded:
        print(f'\n  ({seeded} raw-section drafts also sit in `answers`. They are '
              f'seeded leaflet text,\n   not answers, they are excluded from the '
              f'review pack, and this importer\n   refuses to publish them. They are '
              f'the slots where generation declined.)')
    print('\nCOMMITTED.' if args.apply
          else '\nDry run - nothing written. Re-run with --apply.')


if __name__ == '__main__':
    main()
