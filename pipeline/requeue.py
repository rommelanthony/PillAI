#!/usr/bin/env python3
"""
requeue.py - delete answers with a known defect so generate_answers.py rewrites them.

    python requeue.py --dsn "$dsn" --problem dose_opens_on_overdose
    python requeue.py --dsn "$dsn" --problem dose_opens_on_overdose --apply
    python generate_answers.py --dsn "$dsn"

Dry run without --apply.

Why deleting is the fix: `answers` is a precomputed cache of a generation whose
inputs have since changed - a corrected prompt, a corrected medicine name, a
corrected dose form. Deleting a row does not lose anything, because the section
it was built from is still in `cmi_sections` and generate_answers.py rebuilds
from sections, not from drafts. Editing the text by hand would lose the property
that every answer is reproducible from its source.

It refuses to touch a REVIEWED answer. Once a pharmacist has signed something
off, throwing it away and silently regenerating it would put unreviewed text
under their name.
"""

import argparse
import sys

try:
    import psycopg
except ImportError:
    sys.exit("pip install 'psycopg[binary]'")


PROBLEMS = {
    'dose_opens_on_overdose': dict(
        why="a dose answer whose first sentence is about overdose, not dosing. "
            "Excludes medicines GIVEN for an overdose (naloxone, glucagon, "
            "adrenaline), where the emergency IS the dosing.",
        sql="""
            select a.id, m.generic_name, a.intent, a.form_group, a.body
            from answers a join medicines m on m.id = a.medicine_id
            where a.intent = 'dose'
              and a.generated_by is not null
              and a.generated_by <> 'raw-section'
              and a.reviewed_at is null
              and left(a.body, 140) ~* '(taken too much|took too much|overdose|'
                                        'poisons centre|poisons information|dial 111|'
                                        'emergency department)'
              and m.generic_name !~* '(naloxone|glucagon|adrenaline|epinephrine|'
                                      'flumazenil|atropine|acetylcysteine|'
                                      'idarucizumab|andexanet)'
            order by m.risk_tier nulls last, m.generic_name
        """),

    'unknown_form_duplicate': dict(
        why="an answer tagged form_group='unknown' for a (medicine, intent) that "
            "ALSO has an answer with a real form. The two compete for the same "
            "lookup and say nearly the same thing. Re-run formulation.py first so "
            "the document's real form is inferred; then these are redundant.",
        sql="""
            select a.id, m.generic_name, a.intent, a.form_group, a.body
            from answers a join medicines m on m.id = a.medicine_id
            where a.form_group = 'unknown'
              and a.generated_by is not null
              and a.generated_by <> 'raw-section'
              and a.reviewed_at is null
              and exists (select 1 from answers b
                          where b.medicine_id = a.medicine_id
                            and b.intent = a.intent and b.lang = a.lang
                            and b.form_group not in ('unknown', 'multiple'))
            order by m.generic_name, a.intent
        """),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--problem', required=True, choices=sorted(PROBLEMS))
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()

    spec = PROBLEMS[args.problem]
    print(f'== {args.problem} ==')
    print(f'   {spec["why"]}\n')

    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()
        cur.execute(spec['sql'])
        rows = cur.fetchall()

        for aid, med, intent, form, body in rows:
            print(f'  {med:<34} [{intent}/{form}]')
            print(f'      "{" ".join((body or "").split())[:96]}"')

        # A reviewed answer is excluded by the SQL, but say so out loud: a
        # count of 0 should never leave you wondering whether the query ran.
        cur.execute("""select count(*) from answers
                       where reviewed_at is not null""")
        reviewed = cur.fetchone()[0]

        print(f'\n  {len(rows)} answer(s) to requeue')
        if reviewed:
            print(f'  ({reviewed} reviewed answer(s) were excluded - a signed-off '
                  f'answer is never silently regenerated)')
        if not rows:
            print('  Nothing to do.')
            return

        if args.apply:
            cur.execute("delete from answers where id = any(%s)",
                        ([r[0] for r in rows],))
            conn.commit()
            print(f'  DELETED. Now run:  python generate_answers.py --dsn "$dsn"')
        else:
            print('  Dry run - nothing deleted. Re-run with --apply.')


if __name__ == '__main__':
    main()
