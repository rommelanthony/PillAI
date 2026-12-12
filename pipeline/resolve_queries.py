#!/usr/bin/env python3
"""
resolve_queries.py — settle a reviewer's flags against the CMI, in bulk.

    python resolve_queries.py --dsn "$dsn" --xlsx medsafe_CMI_combined.xlsx \
        --pack "PillAI_review_pack_forensic_audit.xlsx" \
        --out "Pill-AI review pack resolved.xlsx"

THE PROBLEM THIS SOLVES

A third-pass AI review moved 234 answers from OK to QUERY, leaving 552 QUERY and
164 REJECT rows. Resolving all 66 tier-1 flags by hand against the live Medsafe
Data Sheets showed that most were not defects: they were the reviewer treating
the prescriber Data Sheet as the only authority, and reporting a disagreement
between two Medsafe documents as an error in ours.

The source of truth is the CMI — the consumer leaflet, already approved, and the
document each answer was actually written from. The Data Sheet corroborates.

WHAT IT DOES

Every flag carries a note, and the notes fall into a small number of classes.
Four classes were checked against Data Sheets on all 66 tier-1 rows and were
wrong every time; those are dismissed by class, with the reason recorded. The
rest are re-run against the CMI using the checks this project already has — the
same code, self-tested, that produced checks 18 to 22 — and each row comes back
CONFIRMED with evidence, DISMISSED with a reason, or UNRESOLVED.

WHAT IT DOES NOT DO

It does not change anyone's decision. The Decision column is the reviewer's and
stays untouched; two columns are added beside it. A pharmacist still decides,
but now reads "dismissed: compares the answer to a document it was not written
from" instead of a flag with no provenance.
"""

import argparse
import re
import sys
from collections import Counter, defaultdict

try:
    import psycopg
    import pandas as pd
    from openpyxl import load_workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
except ImportError:
    sys.exit("pip install 'psycopg[binary]' pandas openpyxl")

import claim_terms as ct
import dose_numbers as dn
import combination as cb
import frequency_claims as fq
import omission as om

SHEETS = ('Tier 1', 'Tier 2', 'Tier 3', 'Untiered')

# Flag classes dismissed without re-checking each row, because every one of them
# was checked against the Medsafe Data Sheet on the 66 tier-1 rows and was wrong
# in every instance. The reason is recorded on the row so the judgement is
# visible and can be argued with.
BY_CLASS = [
    ('combines multiple dosage forms',
     'Medsafe itself publishes one data sheet covering several forms — '
     'cordaronextabinj.pdf is Cordarone X tablets AND injection. A combined '
     'form label is a UI question (which form is the reader holding?), not a '
     'fidelity defect.'),
    ('stronger or additional urgency',
     'Checked on every tier-1 instance: Data Sheets carry STRONGER escalation '
     'wording than CMIs, not weaker. Acting on this class would delete correct '
     'safety instructions.'),
    ('Same-form alias CMI(s) differ',
     'The answer names one brand and that brand’s own CMI and Data Sheet back '
     'its figures. Alias breadth is an identity question, handled separately.'),
    ('not found anywhere in the mat',
     'Compares the answer to a Data Sheet it was not written from. The CMI is '
     'the source of truth; where the two Medsafe documents differ, both are '
     'recorded in the divergence register.'),
    ('No exact-title current NZ Data Sheet',
     'A missing Data Sheet does not invalidate the CMI. Nyxoid, for one, has '
     'no NZ Data Sheet at all and its CMI is still the approved source.'),
    ('link is unavailable',
     'The CMI is held in the corpus snapshot and the answer was written from '
     'it. Link currency is a refresh task, not an answer defect.'),
    ('not listed in Medsafe',
     'Absence from the current index is a currency question about the snapshot, '
     'not a fidelity question about the answer.'),
    ('could not be retrieved',
     'The CMI is held in the corpus snapshot and the answer was written from '
     'it. Retrieval failure is a refresh task.'),
]

# Classes that get re-checked, and the check that settles them.
RECHECK = [
    ('assigns a frequency',                     'frequency'),
    ('material claim was not sufficiently',     'claim'),
    ('insufficient support in the CMI',         'claim'),
    ('insufficient overall support',            'claim'),
    ('dose numbers or units were not located',  'figures'),
    ('Wrong or incomplete medicine identity',   'identity'),
    ('Wrong medicine identity',                 'identity'),
    ('alias set',                               'identity'),
    ('dosage-form label is too broad',          'identity'),
    # Two genuinely different products competing for one answer slot. Not
    # dismissible and not decidable by any check here — it is a choice about
    # which product a reader who does not know what they are holding should be
    # shown, and that is what the Competing answers sheet is for.
    ('non-interchangeable competing answer',    'competing'),
    ('omit or weaken urgent-action',            'omission'),
    ('does not clearly answer',                 'intent'),
    ('does not answer',                         'intent'),
    ('administration or label-follow',          'intent'),
]


def classify(note):
    for pat, reason in BY_CLASS:
        if pat.lower() in note.lower():
            return 'dismiss', reason
    for pat, kind in RECHECK:
        if pat.lower() in note.lower():
            return kind, ''
    return 'other', ''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--xlsx', required=True, help='medsafe_CMI_combined.xlsx')
    ap.add_argument('--pack', required=True, help='the reviewed workbook')
    ap.add_argument('--out', default='Pill-AI review pack resolved.xlsx')
    args = ap.parse_args()

    raw_df = pd.read_excel(args.xlsx)
    raw = {str(k): str(v) for k, v in zip(raw_df.Filename, raw_df.Content)}
    df = ct.doc_frequency(raw)

    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()
        cur.execute("""
            select a.id, m.generic_name, a.intent, a.body,
                   coalesce(sec.body, ''), coalesce(doc.alltext, ''),
                   d.source_filename,
                   coalesce((select array_agg(n.name) from medicine_names n
                              where n.medicine_id = a.medicine_id), '{}')
            from answers a
            join medicines m on m.id = a.medicine_id
            join cmi_documents d on d.source_url = a.source_url
            left join cmi_sections sec
                   on sec.document_id = d.id and sec.section_key = a.intent
            left join (select document_id, string_agg(body, ' ') alltext
                       from cmi_sections group by 1) doc on doc.document_id = d.id
            where a.generated_by is not null and a.generated_by <> 'raw-section'
        """)
        rows = {r[0]: r for r in cur.fetchall()}
        af = ct.answer_frequency([r[3] for r in rows.values()])
        cur.execute("""select distinct lower(name) from medicine_names
                       where kind='generic' and length(name) >= 7""")
        try:
            from everyday_english import WORDS as everyday
        except ImportError:
            everyday = frozenset()
        vocab = cb.usable_vocabulary([r[0] for r in cur.fetchall()], everyday, df)

    wb = load_workbook(args.pack)
    tally, unresolved = Counter(), []

    for name in SHEETS:
        if name not in wb.sheetnames:
            continue
        ws = wb[name]
        head = [str(c or '').strip().lower()
                for c in next(ws.iter_rows(min_row=2, max_row=2, values_only=True))]
        try:
            i_id, i_dec, i_note = (head.index('answer_id'), head.index('decision'),
                                   head.index('note'))
        except ValueError:
            sys.exit(f'{name}: not a Pill-AI review pack (header {head})')
        c_res, c_evid = len(head) + 1, len(head) + 2
        for col, title, w in ((c_res, 'Resolved against the CMI', 30),
                              (c_evid, 'Evidence / what the Data Sheet adds', 62)):
            cell = ws.cell(row=2, column=col, value=title)
            cell.font = Font(name='Arial', bold=True, color='FFFFFF', size=10)
            cell.fill = PatternFill('solid', fgColor='1F3864')
            cell.alignment = Alignment(wrap_text=True, vertical='center')
            ws.column_dimensions[get_column_letter(col)].width = w

        for r in range(3, ws.max_row + 1):
            aid = ws.cell(row=r, column=i_id + 1).value
            dec = str(ws.cell(row=r, column=i_dec + 1).value or '').strip().upper()
            if aid is None or dec not in ('QUERY', 'REJECT'):
                continue
            note = re.sub(r'\s+', ' ', str(ws.cell(row=r, column=i_note + 1).value or ''))
            kind, reason = classify(note)
            row = rows.get(aid)
            verdict, evidence = 'UNRESOLVED', ''

            if kind == 'dismiss':
                verdict, evidence = 'DISMISSED (class)', reason
            elif row is None:
                verdict, evidence = 'UNRESOLVED', 'answer not found in the database'
            else:
                _, gen, intent, body, sec, doc, fn, names = row
                if kind == 'frequency':
                    words = fq.ungraded_source(body, sec)
                    verdict = 'CONFIRMED' if words else 'DISMISSED'
                    evidence = (f'answer grades "{", ".join(words)}" and this CMI '
                                f'section grades nothing' if words else
                                'the CMI section grades frequency too')
                elif kind == 'claim':
                    hard, soft = ct.compare(body, sec, doc, df, af,
                                            exclude=tuple(names or ()) + (gen or '',))
                    verdict = 'CONFIRMED' if hard else 'DISMISSED'
                    evidence = ('not in the leaflet: ' + ', '.join(hard) if hard
                                else 'every clinical term traces to this CMI')
                elif kind == 'figures':
                    hard, soft = dn.compare(body, sec, doc)
                    verdict = 'CONFIRMED' if hard else 'DISMISSED'
                    evidence = ('not in the leaflet: '
                                + ', '.join(dn.fmt(c) for c, _ in hard) if hard
                                else 'every figure traces to this CMI')
                elif kind == 'identity':
                    miss = cb.missing_from(gen, cb.ingredients(
                        cb.declaration(raw.get(fn, '')), vocab))
                    verdict = 'CONFIRMED' if miss else 'DISMISSED'
                    evidence = ('the leaflet also declares: ' + ', '.join(miss)
                                if miss else
                                'the leaflet declares no ingredient this record '
                                'does not name')
                elif kind == 'omission':
                    miss = om.dropped_directives(body, sec, intent)
                    gone = om.dropped_escalation(body, sec)
                    verdict = 'CONFIRMED' if (miss or gone) else 'DISMISSED'
                    evidence = ('; '.join(n for n, _ in miss)
                                + (' | no urgent-help route' if gone else '')
                                if (miss or gone) else
                                'the answer carries the CMI’s instructions')
                elif kind == 'competing':
                    verdict = 'CONFIRMED (competing products)'
                    evidence = ('two different products share one answer slot — '
                                'decide it on the Competing answers sheet')
                elif kind == 'intent':
                    if intent == 'dose':
                        got = dn.claims(body)
                        real = {c for c in got if c[1] not in dn.TIME_UNITS}
                        verdict = 'DISMISSED' if real else 'CONFIRMED'
                        evidence = ('states ' + ', '.join(dn.fmt(c) for c in sorted(real))
                                    if real else
                                    'no quantity at all — this does not answer '
                                    '"how much"')
                    else:
                        verdict, evidence = 'UNRESOLVED', 'needs a human read'
                else:
                    verdict, evidence = 'UNRESOLVED', 'no rule for this flag'

            ws.cell(row=r, column=c_res, value=verdict)
            ws.cell(row=r, column=c_evid, value=evidence).alignment = \
                Alignment(wrap_text=True, vertical='top')
            if verdict.startswith('CONFIRMED'):
                ws.cell(row=r, column=c_res).font = Font(name='Arial', size=10,
                                                         bold=True, color='9C0006')
            tally[(name, verdict)] += 1
            if verdict == 'UNRESOLVED':
                unresolved.append((name, aid, gen if row else '?', note[:70]))

    wb.save(args.out)
    print(f'wrote {args.out}\n')
    total = Counter()
    for (sheet, verdict), n in sorted(tally.items()):
        total[verdict] += n
    for v, n in total.most_common():
        print(f'  {n:>5}  {v}')
    print(f'  {sum(total.values()):>5}  flagged rows resolved')
    if unresolved:
        print(f'\n  {len(unresolved)} need a human read; first 12:')
        for sheet, aid, gen, note in unresolved[:12]:
            print(f'      [{sheet}] {aid} {gen[:26]:<28} {note}')


if __name__ == '__main__':
    main()
