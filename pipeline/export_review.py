#!/usr/bin/env python3
"""
export_review.py - build the pharmacist review workbook from the live database.

    python export_review.py --dsn "$dsn" --out "Pill-AI review pack.xlsx"

Every answer in `answers` has reviewed_at = NULL, and the row-level security
policy refuses to serve a row with a null reviewed_at. So nothing in Pill-AI
reaches a reader until someone qualified has been through this workbook and the
decisions have been loaded back with import_review.py.

The workbook is the record of that review. It is deliberately a spreadsheet and
not a document: 2,268 answers is about 900 pages of prose, and a reviewer needs
to sort, filter, and stop halfway rather than scroll.

Sheets, in the order a reviewer should work through them:

    Read me              what the columns mean and what the decision codes mean
    Tier 1               highest-consequence medicines - do these first
    Tier 2               moderate
    Tier 3               everything else
    Untiered             medicines added after the tiers were last computed
    Competing answers    two correct answers fighting for one slot; pick one
    Multi-form medicines confirm the app must ask which form the reader has

Requires openpyxl (already in the pipeline's dependency list).
"""

import argparse
import sys
from collections import defaultdict

try:
    import psycopg
except ImportError:
    sys.exit("pip install 'psycopg[binary]'")
try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
except ImportError:
    sys.exit("pip install openpyxl")


FONT = 'Arial'
HEAD_FILL = PatternFill('solid', fgColor='1F3864')
HEAD_FONT = Font(name=FONT, bold=True, color='FFFFFF', size=10)
BODY = Font(name=FONT, size=10)
SMALL = Font(name=FONT, size=9, color='595959')
# Yellow is the reviewer's. Every cell they are expected to touch is yellow and
# every cell they are not is white, so "what do I fill in" needs no explaining.
INPUT_FILL = PatternFill('solid', fgColor='FFF2CC')
THIN = Side(style='thin', color='BFBFBF')
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical='top')
TOP = Alignment(vertical='top')

DECISIONS = ['OK', 'EDIT', 'REJECT', 'QUERY']

COLUMNS = [
    ('answer_id',        8,  'from the database - do not change, it is how your '
                             'decision finds its way back'),
    ('Medicine',         22, ''),
    ('Also known as',    26, 'brand names Medsafe publishes for this medicine'),
    ('Question',         12, 'which of the three questions this answers'),
    ('Form',             12, 'which formulation this answer is for'),
    ('Answer shown to the reader', 78, ''),
    ('Medsafe leaflet',  30, 'the CMI this was written from - open it to check'),
    # Not a verdict. Two automated checks compare an answer against the leaflet
    # it was written from -- one for figures, one for clinical words -- and this
    # column carries what they could not find. Flagged rows sort to the top of
    # their sheet, because they are the ones where reading the leaflet is most
    # likely to be worth the reviewer's time.
    ('Checked against the leaflet', 34,
     'a figure or a clinical word in this answer that the automated check could '
     'not find in the leaflet. Not a verdict - please look.'),
    ('Decision',         11, ''),
    ('Corrected answer', 60, 'if you chose EDIT, write the corrected wording here'),
    ('Note',             34, 'anything the next person needs to know'),
    ('Reviewer',         12, ''),
    ('Date',             11, ''),
]
FIRST_INPUT_COL = 9      # Decision


def style_header(ws, headers, row=1):
    for i, h in enumerate(headers, start=1):
        c = ws.cell(row=row, column=i, value=h)
        c.fill, c.font, c.border = HEAD_FILL, HEAD_FONT, BOX
        c.alignment = Alignment(wrap_text=True, vertical='center')
    ws.row_dimensions[row].height = 30


def answer_sheet(wb, title, rows, note):
    ws = wb.create_sheet(title)
    ws.cell(row=1, column=1, value=note).font = SMALL
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(COLUMNS))
    style_header(ws, [c[0] for c in COLUMNS], row=2)
    for i, (_, w, _) in enumerate(COLUMNS, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    for r, rec in enumerate(rows, start=3):
        aid, med, brands, intent, form, body, url, flag = rec
        vals = [aid, med, brands or '', intent, form, body, url, flag or '',
                '', '', '', '', '']
        for i, v in enumerate(vals, start=1):
            c = ws.cell(row=r, column=i, value=v)
            c.font, c.border = BODY, BOX
            c.alignment = WRAP if i in (3, 6, 8, 10, 11) else TOP
            if i >= FIRST_INPUT_COL:
                c.fill = INPUT_FILL
        ws.cell(row=r, column=7).hyperlink = url
        ws.cell(row=r, column=7).font = Font(name=FONT, size=9, color='0563C1',
                                             underline='single')
        if flag:
            ws.cell(row=r, column=8).font = Font(name=FONT, size=9, bold=True,
                                                 color='9C0006')
        # Row height by the longer of answer and corrected-answer columns.
        ws.row_dimensions[r].height = min(210, max(30, 12 * (len(body or '') // 78 + 1)))

    if rows:
        dv = DataValidation(type='list', formula1=f'"{",".join(DECISIONS)}"',
                            allow_blank=True, showDropDown=False)
        dv.error = 'Use OK, EDIT, REJECT or QUERY.'
        dv.prompt = ('OK = safe to publish as written\\n'
                     'EDIT = right medicine, wording needs changing\\n'
                     'REJECT = do not publish this at all\\n'
                     'QUERY = you need something checked before deciding')
        ws.add_data_validation(dv)
        dv.add(f'I3:I{len(rows) + 2}')

    ws.freeze_panes = 'C3'
    ws.auto_filter.ref = f'A2:M{len(rows) + 2}'
    return ws


def leaflet_flags(cur, xlsx, lang):
    """
    What the two grounding checks could not find in the source.

    These are the findings a reviewer most needs pointed at: check 18 caught
    Emicizumab stating 3 mg/kg from a leaflet with no per-kilogram dosing
    anywhere, and check 19 caught Abacavir listing "blood fats" from a leaflet
    that mentions no fat, lipid or cholesterol. Neither is visible by reading
    the answer alone -- both need the leaflet open beside it, which is the one
    thing a spreadsheet cannot make someone do. Naming the figure or the word
    is the next best thing.

    Only HARD findings: absent from the whole leaflet. The soft ones -- present
    in the leaflet but not in the cited section -- are a grounding question for
    us, not a clinical question for a pharmacist.
    """
    try:
        import pandas as pd
        import dose_numbers as dn
        import claim_terms as ct
        import combination as cb
    except ImportError as e:
        print(f'  (no leaflet flags: {e})')
        return {}

    cur.execute("""
        select a.id, a.body, coalesce(sec.body, ''), coalesce(doc.alltext, ''),
               coalesce((select array_agg(n.name) from medicine_names n
                          where n.medicine_id = a.medicine_id), '{}'),
               m.generic_name
        from answers a
        join medicines m on m.id = a.medicine_id
        join cmi_documents d on d.source_url = a.source_url
        left join cmi_sections sec
               on sec.document_id = d.id and sec.section_key = a.intent
        left join (select document_id, string_agg(body, ' ') alltext
                   from cmi_sections group by 1) doc on doc.document_id = d.id
        where a.lang = %s and a.generated_by is not null
          and a.generated_by <> 'raw-section'
    """, (lang,))
    rows = cur.fetchall()

    raw = pd.read_excel(xlsx)
    raw_text = {str(k): str(v) for k, v in zip(raw.Filename, raw.Content)}
    df = ct.doc_frequency(dict(zip(raw.Filename, raw.Content)))
    af = ct.answer_frequency([r[1] for r in rows])

    flags = {}
    for aid, body, sec, doc, names, gen in rows:
        parts = []
        hard, _ = dn.compare(body, sec, doc)
        if hard:
            parts.append('FIGURE not found in the leaflet: '
                         + ', '.join(dn.fmt(c) for c, _ in hard))
        hard, _ = ct.compare(body, sec, doc, df, af,
                             exclude=tuple(names or ()) + (gen or '',))
        if hard:
            parts.append('WORD not found in the leaflet: ' + ', '.join(hard))
        if parts:
            flags[aid] = '  '.join(parts)

    # An unnamed ingredient is a property of the DOCUMENT, so it lands on every
    # answer written from it. A reviewer looking at Trinomia's dose needs to
    # know it is filed as plain Aspirin just as much as one looking at its side
    # effects.
    try:
        from everyday_english import WORDS as everyday
    except ImportError:
        everyday = frozenset()
    cur.execute("""select distinct lower(name) from medicine_names
                   where kind = 'generic' and length(name) >= 7""")
    vocab = cb.usable_vocabulary([r[0] for r in cur.fetchall()], everyday, df)
    cur.execute("""
        select d.source_url, d.source_filename, m.generic_name
        from cmi_documents d join medicines m on m.id = d.medicine_id
    """)
    by_url = {}
    for url, fn, gen in cur.fetchall():
        miss = cb.missing_from(gen, cb.ingredients(
            cb.declaration(str(raw_text.get(fn) or '')), vocab))
        if miss:
            by_url[url] = ('INGREDIENT not named on this record: '
                           + ', '.join(miss))
    if by_url:
        cur.execute("""select id, source_url from answers
                       where lang = %s and generated_by is not null
                         and generated_by <> 'raw-section'""", (lang,))
        for aid, url in cur.fetchall():
            note = by_url.get(url)
            if note:
                flags[aid] = (flags[aid] + '  ' + note) if aid in flags else note
    return flags


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--out', default='Pill-AI review pack.xlsx')
    ap.add_argument('--lang', default='en')
    ap.add_argument('--xlsx', help='medsafe_CMI_combined.xlsx. Without it the '
                                   '"Checked against the leaflet" column is '
                                   'empty and the reviewer loses the pointers '
                                   'to the answers most likely to be wrong.')
    args = ap.parse_args()

    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()

        # Brand names, so a reviewer recognises the product on the shelf rather
        # than only the INN. "Procyclidine" means little; "Kemadrin" is the box.
        cur.execute("""select medicine_id, string_agg(distinct name, ', ' order by name)
                       from medicine_names where kind = 'brand' group by 1""")
        brands = dict(cur.fetchall())

        cur.execute("""
            select a.id, m.generic_name, m.risk_tier, m.risk_reason,
                   a.intent, a.form_group, a.body, a.source_url, a.medicine_id
            from answers a join medicines m on m.id = a.medicine_id
            where a.reviewed_at is null
              and a.lang = %s
              and a.generated_by is not null
              and a.generated_by <> 'raw-section'
            order by coalesce(m.risk_tier, 99), m.generic_name, a.intent, a.form_group
        """, (args.lang,))
        all_rows = cur.fetchall()

        if args.xlsx:
            flags = leaflet_flags(cur, args.xlsx, args.lang)
        else:
            flags = {}
            print('  NOTE: no --xlsx, so the leaflet-check column is empty.')

        by_tier = defaultdict(list)
        for aid, med, tier, reason, intent, form, body, url, mid in all_rows:
            by_tier[tier].append((aid, med, brands.get(mid, ''), intent, form,
                                  body, url, flags.get(aid, '')))
        # Flagged rows first within each tier. A reviewer who runs out of time
        # should run out of it having seen these.
        for tier in by_tier:
            by_tier[tier].sort(key=lambda rec: (rec[7] == '', rec[1], rec[3]))

        # ── competing answers ────────────────────────────────────────────────
        try:
            cur.execute("""
                select s.medicine_name, s.intent, s.form_group, s.body, s.source_url,
                       s.reason,
                       a.id, a.body, a.source_url
                from answers_superseded s
                left join medicines m on m.generic_name = s.medicine_name
                -- Match on the SLOT the parked row was competing for. Joining
                -- on its own recorded form silently produced an empty
                -- "Answer A" column for every row parked by a re-tag.
                left join answers a on a.medicine_id = m.id and a.intent = s.intent
                                   and a.lang = s.lang and a.form_group = s.form_group
                order by s.medicine_name, s.intent
            """)
            competing = cur.fetchall()
        except Exception:
            conn.rollback()
            competing = []

        # ── multi-form medicines ─────────────────────────────────────────────
        cur.execute("""
            select m.generic_name,
                   string_agg(distinct a.form_group, ', ' order by a.form_group),
                   count(*)
            from answers a join medicines m on m.id = a.medicine_id
            where a.intent = 'dose' and a.form_group <> 'unknown'
            group by 1 having count(distinct a.form_group) > 1
            order by 1
        """)
        multiform = cur.fetchall()

    # ── build ────────────────────────────────────────────────────────────────
    wb = Workbook()
    wb.remove(wb.active)

    readme = wb.create_sheet('Read me')
    tiers = [(1, 'Tier 1', 'Highest consequence. A wrong answer here can cause '
                           'serious harm quickly - anticoagulants, insulins, opioids, '
                           'cytotoxics, sedatives, immunosuppressants, narrow '
                           'therapeutic index, emergency medicines. Do these first.'),
             (2, 'Tier 2', 'Moderate consequence - psychotropics, cardiovascular, '
                           'antibiotics, anticonvulsants, medicines with pregnancy '
                           'warnings.'),
             (3, 'Tier 3', 'Everything else. Most of the corpus.'),
             (None, 'Untiered', 'Medicines added after the risk tiers were last '
                                'computed. Re-run risk_tiers.py to file them '
                                'properly; until then they are here so they are '
                                'not silently skipped.')]

    counts = []
    for tier, title, note in tiers:
        rows = by_tier.get(tier, [])
        answer_sheet(wb, title, rows, note)
        counts.append((title, len(rows), note))

    # ── Competing answers ────────────────────────────────────────────────────
    ws = wb.create_sheet('Competing answers')
    ws.cell(row=1, column=1, value=(
        'Two answers, both correct, for genuinely DIFFERENT products that share a '
        'medicine name and a dose form - Kenacort-A 10 mg/mL and 40 mg/mL, Cequa and '
        'Vevye eye drops, Capoten and Dp-Captopril. The app can only store one answer '
        'per (medicine, question, form), so one has to win. Pick the one that is safer '
        'for a reader who does not know which product they are holding, or write a '
        'combined answer that covers both.')).font = SMALL
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=8)
    ws.row_dimensions[1].height = 58
    heads = ['Medicine', 'Question', 'Form', 'Answer A (currently shown)',
             'Source A', 'Answer B (parked)', 'Source B', 'Which to keep, or a combined answer']
    style_header(ws, heads, row=2)
    for i, w in enumerate([20, 12, 12, 58, 24, 58, 24, 46], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for r, (med, intent, form, sbody, surl, reason, aid, abody, aurl) in \
            enumerate(competing, start=3):
        vals = [med, intent, form, abody or '(none - the slot is empty)', aurl or '',
                sbody, surl, '']
        for i, v in enumerate(vals, start=1):
            c = ws.cell(row=r, column=i, value=v)
            c.font, c.border, c.alignment = BODY, BOX, WRAP
            if i == 8:
                c.fill = INPUT_FILL
        ws.row_dimensions[r].height = 150
    ws.freeze_panes = 'A3'

    # ── Multi-form medicines ─────────────────────────────────────────────────
    ws = wb.create_sheet('Multi-form medicines')
    ws.cell(row=1, column=1, value=(
        'These medicines have a dose answer for more than one formulation, so the app '
        'must ask which one the reader has BEFORE it shows a dose. Please confirm the '
        'form list is right, and flag any medicine where showing the wrong form\'s dose '
        'would be dangerous rather than merely wrong.')).font = SMALL
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=5)
    ws.row_dimensions[1].height = 44
    style_header(ws, ['Medicine', 'Forms with a dose answer', 'Dose answers',
                      'Form list correct?', 'Note'], row=2)
    for i, w in enumerate([28, 40, 13, 18, 46], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for r, (med, forms, n) in enumerate(multiform, start=3):
        for i, v in enumerate([med, forms, n, '', ''], start=1):
            c = ws.cell(row=r, column=i, value=v)
            c.font, c.border, c.alignment = BODY, BOX, WRAP
            if i >= 4:
                c.fill = INPUT_FILL
    if multiform:
        dv = DataValidation(type='list', formula1='"YES,NO"', allow_blank=True,
                            showDropDown=False)
        ws.add_data_validation(dv)
        dv.add(f'D3:D{len(multiform) + 2}')
    ws.freeze_panes = 'A3'

    # ── Read me ──────────────────────────────────────────────────────────────
    readme.column_dimensions['A'].width = 26
    readme.column_dimensions['B'].width = 96
    r = 1

    def line(a, b='', bold=False, size=10):
        nonlocal r
        ca = readme.cell(row=r, column=1, value=a)
        cb = readme.cell(row=r, column=2, value=b)
        ca.font = Font(name=FONT, bold=True, size=size)
        cb.font = Font(name=FONT, bold=bold, size=size)
        cb.alignment = WRAP
        readme.row_dimensions[r].height = max(15, 13 * (len(str(b)) // 96 + 1))
        r += 1

    line('Pill-AI', 'Answer review pack', bold=True, size=14)
    line('', '')
    line('What this is', 'Every answer Pill-AI would show a member of the public, '
                         'waiting for a qualified person to approve it.')
    line('Why it matters', 'Nothing here is live. The database refuses to serve any '
                           'answer that has not been reviewed, so this workbook is '
                           'the only thing standing between the draft answers and '
                           'the public.')
    line('', '')
    line('Where to start', 'Tier 1. If you only ever do one sheet, do that one.')
    for title, n, note in counts:
        line(f'  {title}', f'{n} answers - {note}')
    line('  Competing answers', f'{len(competing)} pairs - two right answers, one slot')
    line('  Multi-form medicines', f'{len(multiform)} medicines - confirm the form list')
    line('', '')
    line('Decision codes', '', bold=True)
    line('  OK', 'Safe to publish exactly as written.')
    line('  EDIT', 'Right medicine, right question, but the wording needs changing. '
                   'Put the corrected wording in "Corrected answer" - it replaces the '
                   'answer verbatim, so write it as you want the public to read it.')
    line('  REJECT', 'Do not publish this at all. Please say why in "Note".')
    line('  QUERY', 'You need something checked before you can decide. The answer '
                    'stays unpublished.')
    line('', 'A blank decision is treated as "not yet reviewed" and stays '
             'unpublished. Leaving a row blank is always safe.')
    line('', '')
    line('', '')
    line('Checked against the leaflet', '', bold=True)
    line('', 'Two automated checks read every answer against the CMI it was '
             'written from: one compares every figure, the other every clinical '
             'word. Where they could not find something, this column names it, '
             'and those rows are sorted to the top of each sheet.')
    line('', 'A third check reads the leaflet\'s own list of active '
             'ingredients. Where the product contains a drug our record does '
             'not name — Trinomia is filed as Aspirin, and it is aspirin, '
             'atorvastatin and ramipril — every answer written from that '
             'leaflet says so.')
    line('', 'It is not a verdict. The checks cannot tell a paraphrase from an '
             'invention - only someone reading the leaflet can. But they found '
             'an answer stating 3 mg/kg from a leaflet with no per-kilogram '
             'dosing anywhere, and one listing "blood fats" from a leaflet that '
             'never mentions fat. Those are worth your time first.')
    line('', 'An empty cell means only that nothing tripped the checks. It is '
             'not a second opinion that the answer is right.')
    line('', '')
    line('Yellow cells', 'The ones to fill in. Everything white comes from the '
                         'database - please leave it as it is, especially answer_id, '
                         'which is how your decision finds its way back.')
    line('Medsafe leaflet', 'A link to the exact CMI the answer was written from. '
                            'If an answer looks wrong, that is the first place to look.')
    line('', '')
    line('Example row', '', bold=True)
    line('  Decision', 'EDIT')
    line('  Corrected answer', 'Take one 5 mg tablet twice a day with food. Do not '
                              'stop taking it suddenly - talk to your doctor first.')
    line('  Note', 'Original omitted the food requirement and the stopping advice.')
    line('  Reviewer', 'AB')
    line('  Date', '2026-09-05')
    line('', '')
    line('When you are done', 'Send the workbook back. It is loaded with '
                              'import_review.py, which writes your decision, your '
                              'initials and the date against each answer. Partial '
                              'workbooks are fine - only the rows you decided are '
                              'published.')

    wb.save(args.out)

    print(f'wrote {args.out}')
    for title, n, _ in counts:
        print(f'  {title:<22} {n:>5} answers')
    print(f'  Competing answers      {len(competing):>5} pairs')
    print(f'  Multi-form medicines   {len(multiform):>5} medicines')
    print(f'  Flagged by the leaflet checks {len(flags):>5} answers, sorted to '
          f'the top of their sheet')
    print(f'  TOTAL                  {len(all_rows):>5} answers awaiting review')
    if by_tier.get(None):
        print(f'\n  NOTE: {len(by_tier[None])} answers have no risk tier. Run '
              f'`python risk_tiers.py --dsn $dsn` and re-export to file them '
              f'properly - otherwise a tier-1 medicine could be sitting in the '
              f'Untiered sheet.')


if __name__ == '__main__':
    main()
