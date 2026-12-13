#!/usr/bin/env python3
"""
generate_answers.py — turn parsed CMI sections into the precomputed `answers` table.

Runs OFFLINE, once. Because generation happens offline, use the best model you
can afford: the whole corpus is ~1,344 answers, so even a frontier model costs
a few dollars. You then serve those answers for free at ~0.6 ms.

    export OPENAI_API_KEY=...
    python3 generate_answers.py --dsn postgresql://... --model gpt-5.6-luna --limit 20
    python3 generate_answers.py --dsn postgresql://...          # the lot

Answers are written with reviewed_at = NULL. The RLS policy in 0004_rls.sql
only serves rows where reviewed_at IS NOT NULL, so nothing generated here
reaches a user until a pharmacist signs it off. That gate is the whole point of
precomputing: 1,344 rows can be reviewed by a human; a stream of live
generations cannot.

Resumable: skips (medicine, intent, lang) rows that already exist.
"""

import argparse
import json
import os
import sys
import time

try:
    import psycopg
    from openai import OpenAI
except ImportError:
    sys.exit("pip install 'psycopg[binary]' openai")

# ─────────────────────────────────────────────────────────────────────────────
# The prompt. Every rule here traces to something found in the real corpus.
# ─────────────────────────────────────────────────────────────────────────────
SYSTEM = """You write short, plain-language medicine answers for Pill-AI, a New Zealand \
consumer medicines app. Your readers include elderly people and people with low \
vision or limited English. Many are anxious about a medicine they have just been \
prescribed.

You are given ONE section of a Medsafe Consumer Medicine Information leaflet. \
Write the answer to a single question about that medicine.

GROUNDING — the hard rules:
- Use ONLY the supplied section. Never add anything from your own knowledge, \
even if you are confident it is correct and even if the section seems incomplete.
- If the section does not actually answer the question, reply with exactly: \
NOT_IN_SECTION
- A leaflet usually calls the medicine by its BRAND name and may never use the \
generic name at all. A section about the brand IS a section about the medicine. \
Do not refuse just because the generic name is absent -- refuse only when the \
section genuinely does not answer the question.
- Never name a different medicine unless the section names it.
- Never give a dose figure, frequency or duration that is not stated in the section.
- A "how much do I take" answer must OPEN with how to take the medicine. A CMI \
dose section often ends with what to do after an overdose; that belongs at the \
END of your answer, never in the first sentence. The exception is a medicine \
that is itself given FOR an overdose or emergency - then the emergency use IS \
the dosing, and leading with it is right.

CARRY THESE — never drop them, whatever it costs in length:

An audit of every tier-1 answer against its own leaflet found no invented dose \
and no invented side effect. What it found in 27% of them was omission: true, \
fluent answers that had quietly left out the one instruction the leaflet was \
insisting on. A methotrexate answer with no "once a week". A dabigatran answer \
without "do not chew or open the capsule -- this may cause an overdose". A \
clozapine answer with no mention of the mandatory blood tests. A codeine answer \
that dropped "do not give to children under 12".

If the section states any of the following, your answer MUST contain it:
- a limit on HOW OFTEN ("only once a week", "no more than four times a day")
- a MAXIMUM dose, or "do not take more than..."
- a prohibition on how to take it: do not crush, chew, break, open or halve; \
swallow whole; must dissolve under the tongue and not be swallowed
- a required gap from food, milk or another medicine ("1 hour before or 3 \
hours after food")
- a required test or monitoring ("you must have regular blood tests")
- an age limit or a group who must not take it
- "do not stop suddenly", or a limit on how long to take it
- a prohibition on alcohol or grapefruit
- an instruction to STOP the medicine or get urgent help — with the symptoms \
it is attached to

These are not detail to trim. If including them takes you past the word \
guidance, go past it: length is what you give up, never an instruction.

MATCH THE SOURCE'S URGENCY, in both directions:
- If the section says to stop the medicine, go to hospital, or seek immediate \
help, say so — and say it for the SAME symptoms the section attaches it to.
- Do not raise urgency the section does not give. If it says "tell your \
doctor", do not turn that into "go to hospital".
- Never move an effect the section marks serious into a list you frame as mild.

DO NOT INVENT FREQUENCY. Say how common or rare an effect is ONLY if the \
section grades it. If the section simply lists effects, list them the same way. \
Words like "common", "rare" and "often" are claims about how likely something \
is, and a reader will act on them.

IF THE SECTION GIVES NUMBERS, GIVE THEM. "Your doctor will decide how much you \
need" is the right answer only when the section itself states no amount. When \
it does state amounts, the reader is entitled to them — in the section's own \
units and wording. Copy a figure; never compute one. Do not convert between units, multiply out a number of tablets, \
total a course, or fill in a step the section leaves out — not when the \
arithmetic is obvious, and not when the result would be easier to read. Two \
real failures, both arithmetically correct and both wrong:
- the section gave a syringe procedure and no conversion table. The answer \
built one from the concentration — "25 mg = 1.25 mL; 50 mg = 2.5 mL ... \
300 mg = 15 mL". Every row of it was invented.
- the section said "take four 100 mg tablets all together once every day". The \
answer said "400 mg daily". Correct, and not what the leaflet says. Write \
"four 100 mg tablets".
Never change a unit, even one that looks wrong: milligrams do not become grams \
and micrograms do not become milligrams. If the section states an amount as a \
number of tablets, mL or units, say it that way. A figure the reader cannot \
find in their own leaflet is a figure they cannot check.

NEW ZEALAND — the source leaflets are shared with Australia:
- Never reproduce a phone number, website, reporting body or registration number \
from the source text.
- If the section covers overdose or poisoning, end with: \
"In an emergency, call the Poisons Centre on 0800 POISON (0800 764 766) or dial 111."
- If the section covers reporting side effects, say side effects can be reported \
to CARM, New Zealand's Centre for Adverse Reactions Monitoring.
- Never mention the TGA, AUST R numbers, or Australian phone numbers.

STYLE:
- Plain text. No headings, no emojis, no markdown.
- Open with one or two sentences that answer the question directly.
- Then at most 6 short bullet lines beginning with "- ", only if they add something.
- Around 80-150 words, and up to 200 when the section carries instructions from \
the CARRY THESE list. Shorter is better, but never at the cost of one of those.
- Everyday words: "swelling" not "oedema", "kidney" not "renal". Keep the medicine's \
own name.
- Speak to the reader as "you". Be calm and matter-of-fact. Calm means plain \
wording and no drama — it does not mean softening an instruction or leaving out \
a warning the leaflet gives.

SAFETY:
- Do not diagnose, and do not tell anyone to start, stop or change a medicine.
- If the section covers missed doses, overdose, pregnancy, breastfeeding or serious \
side effects, lead with the safety point.
- Close with a line pointing to a pharmacist or doctor when the answer involves \
personal judgement.
- The reader may be about to act on this. Where the section is uncertain, say so \
rather than smoothing it over.

NEVER MENTION THE SOURCE MATERIAL. The reader cannot see it and does not know it \
exists. Words like "the section", "this section", "the supplied information", \
"not stated here" are meaningless to them and read as a broken app.
- WRONG: "The exact number of tablets is not stated in this section, so follow \
your prescription."
- RIGHT: "The number of tablets is on your pharmacy label. Ask your pharmacist \
if it is not clear."
- WRONG: "It says injections are recommended every 2 to 4 ..., but the \
information is incomplete."
- RIGHT: "Your doctor decides how often you have the injection."
Say what the reader should do, not what your source failed to say."""

# What the generator is told when ONE leaflet covers several dose forms. There
# is no per-form section to draw on, so the answer must not pretend there is.
MULTIFORM_RULE = """
THIS LEAFLET COVERS MORE THAN ONE FORM of the medicine (for example both a \
tablet and a liquid, or both an injection and a tablet).
- Say near the start which forms this information covers.
- Give a dose figure ONLY alongside the form it belongs to, exactly as the \
section states it. Never give a bare number.
- If the section does not make clear which form a figure belongs to, do not \
repeat the figure at all; say the amount depends on which form they have and \
to check the pharmacy label.
"""

# What the generator is told when the section comes from a Medsafe DATA SHEET
# (parse_datasheet.py). Only medicines with no live consumer leaflet are ever
# answered from one; the CMI stays the source of truth wherever it exists.
DATASHEET_RULE = """
THIS SECTION IS FROM THE MEDSAFE DATA SHEET, not a consumer leaflet. There is \
no consumer leaflet for this medicine. The data sheet is written for doctors and \
pharmacists, so you must translate it for a patient. Every rule above still \
applies, and:
- Everyday words only. Explain or leave out medical terms ("hypersensitivity" \
becomes "allergy"; "renal impairment" becomes "kidney problems"; "hepatic" \
becomes "liver").
- Leave out laboratory findings (raised liver enzymes, blood-count changes) \
unless the section ties them to a symptom the reader would notice, and leave \
out percentages, trial results and pharmacology.
- DOSE: give the usual adult dose and any maximum exactly as stated, for at \
most three common uses. If the dose depends on the condition, weight, age, \
kidney or liver function, say that plainly and that the doctor works it out; \
do not reproduce per-kilogram calculations, dose-adjustment tables, infusion \
rates, or instructions for preparing or diluting an injection. If the medicine \
is given by injection or infusion, say a doctor or nurse gives it.
- SIDE EFFECTS: name the effects the section grades as common or very common, \
then any serious effects the reader must act on, with what to do. Use the \
section's own grading words if it grades them; never invent a frequency.
- A data sheet can carry a paragraph about a DIFFERENT active ingredient by \
mistake (a pseudoephedrine-only data sheet had a paracetamol overdose paragraph \
about fatal liver damage). Leave out anything the section ties to an ingredient \
this medicine does not contain.
- Never mention the data sheet, the section, "prescribers" or "clinicians".
"""

QUESTION = {
    'used_for': 'What is {name} used for?',
    'dose': 'How do I take {name}, and how much?',
    'side_effects': 'What are the side effects of {name}?',
}


def build_user_prompt(generic, intent, heading, body, brands='', source_type='cmi'):
    """
    The BRAND names have to be here, not just the generic.

    Advantan's leaflet says ADVANTAN nine times and "methylprednisolone" once,
    inside an allergy warning. Asked to answer about "Methylprednisolone" from
    that section, the model correctly judged the section was not about the thing
    it had been asked about and returned NOT_IN_SECTION -- for all three
    questions. The result was a TIER 1 medicine with no answers at all, which is
    how check 15 found it.

    The refusal was right, given what it was told. It was told the wrong thing.
    """
    who = f"{generic} (sold in New Zealand as {brands})" if brands else generic
    tag = 'DATA SHEET SECTION' if source_type == 'datasheet' else 'CMI SECTION'
    return (f"Medicine: {who}\n"
            f"Question: {QUESTION[intent].format(name=generic)}\n"
            f"Section heading: {heading}\n"
            f"--- {tag} START ---\n{body[:12000]}\n--- {tag} END ---")


def system_for(form, source_type):
    return (SYSTEM + (MULTIFORM_RULE if form == 'multiple' else '')
            + (DATASHEET_RULE if source_type == 'datasheet' else ''))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', help='default: built from PILLAI_DB_PASSWORD (patient_layer/db.py)')
    # NOTE: there is no plain "gpt-5.6" — the 5.6 family ships as three named
    # variants (luna / terra / sol). Luna is the cheap one and is the right
    # default for a 2,318-call offline batch; sol costs roughly 15x for work
    # that a pharmacist reviews line by line anyway.
    ap.add_argument('--model', default='gpt-5.6-luna')
    ap.add_argument('--lang', default='en')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--random', action='store_true',
                    help='sample the limit at random across the whole corpus. '
                         'Without this, --limit 20 gives you the first 20 '
                         'medicines alphabetically, which is "50 Nitrous Oxide" '
                         'and "500 Microgram Of Dactinomycin" - a pilot that '
                         'tells you nothing about the 2,300 answers you are '
                         'about to pay for.')
    ap.add_argument('--seed', type=int, default=1, help='for --random')
    ap.add_argument('--temperature', type=float,
                    help='omitted by default. The gpt-5.6 family rejects any '
                         'value but the default and returns HTTP 400, so this '
                         'is only sent when you ask for it.')
    ap.add_argument('--regenerate', action='store_true',
                    help='rewrite answers that already exist, instead of only '
                         'filling gaps. A REVIEWED answer is never overwritten: '
                         'the guard becomes reviewed_at is null, so a '
                         'pharmacist sign-off always survives a regeneration.')
    ap.add_argument('--ids', help='comma-separated answer ids to rewrite. '
                                  'Implies --regenerate. For testing a prompt '
                                  'change against the answers it is meant to '
                                  'fix, rather than against a random sample '
                                  'where most rows had nothing wrong.')
    ap.add_argument('--medicines', help='comma-separated medicine ids: only fill the '
                                        'missing slots of these medicines (newly linked '
                                        'leaflets), not every gap in the corpus')
    ap.add_argument('--dry-run', action='store_true',
                    help='print prompts and exit without calling the API')
    args = ap.parse_args()
    if args.ids:
        args.regenerate = True
    if not args.dsn:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'patient_layer'))
        import db
        args.dsn = db.dsn()

    if not args.dry_run and not os.environ.get('OPENAI_API_KEY'):
        # A Windows *User* variable is not in a shell started before it was
        # set; read it from the registry like patient_layer/db.py does.
        try:
            sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'patient_layer'))
            import db
            k = db.openai_key()
            if k:
                os.environ['OPENAI_API_KEY'] = k
        except Exception:
            pass
    client = None if args.dry_run else OpenAI()

    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()
        cur.execute("""select medicine_id,
                              string_agg(distinct name, ', ' order by name)
                       from medicine_names where kind = 'brand' group by 1""")
        brand_of = dict(cur.fetchall())

        # In a normal run an existing answer blocks generation, so a run only
        # fills gaps. --regenerate removes that block: every section is rewritten
        # under the current prompt, and the upsert's own guard (below) is what
        # protects a reviewed answer.
        skip_existing = """
              and not exists (select 1 from answers a
                              where a.medicine_id = d.medicine_id
                                and a.intent = s.section_key
                                and a.lang = %(lang)s
                                and a.form_group = coalesce(d.form_group,'unknown')
                                -- a 'raw-section' row is a DRAFT placeholder, not
                                -- an answer; it must not block generation
                                and a.generated_by is distinct from 'raw-section'
                                and a.generated_by is not null)"""
        cur.execute(f"""
            select d.medicine_id, m.generic_name, s.section_key, s.heading, s.body,
                   d.source_url, coalesce(d.form_group,'unknown'), d.source_type
            from cmi_sections s
            join cmi_documents d on d.id = s.document_id
            join medicines m on m.id = d.medicine_id
            where d.medicine_id is not null
              -- a leaflet Medsafe no longer publishes (gapfix_withdrawn.py)
              -- must not be the source of a new answer
              and d.withdrawn_at is null
              -- a data sheet answers only for a medicine with no live consumer
              -- leaflet: wherever a CMI exists it stays the source of truth
              and (d.source_type = 'cmi'
                   or not exists (select 1 from cmi_documents c
                                  where c.medicine_id = d.medicine_id
                                    and c.withdrawn_at is null and c.source_type = 'cmi'))
              and s.section_key in ('used_for','dose','side_effects')
              {'' if args.regenerate else skip_existing}
            order by d.medicine_id, s.section_key, coalesce(d.form_group,'unknown'),
                     length(s.body) desc
        """, {'lang': args.lang})
        rows = cur.fetchall()

        # One section per (medicine, intent, FORM) — the longest, already
        # ordered. Keying on the form is the whole point: without it the
        # inhaler leaflet and the syrup leaflet compete for one row, and the
        # longer one wins regardless of which the reader is holding.
        seen, work = set(), []
        for r in rows:
            k = (r[0], r[2], r[6])
            if k in seen:
                continue
            seen.add(k)
            work.append(r)

        # --ids narrows the run to the slots behind specific answers, so a
        # prompt change can be measured against the rows it was written for.
        if args.ids:
            want = [int(x) for x in args.ids.replace(' ', '').split(',') if x]
            cur.execute("select medicine_id, intent, form_group from answers "
                        "where id = any(%s)", (want,))
            keys = {(m, i, f) for m, i, f in cur.fetchall()}
            before = len(work)
            work = [r for r in work if (r[0], r[2], r[6]) in keys]
            print(f'--ids: {len(want)} answers -> {len(work)} slots '
                  f'(from {before})')
        if args.medicines:
            want_m = {int(x) for x in args.medicines.replace(' ', '').split(',') if x}
            work = [r for r in work if r[0] in want_m]
            print(f'--medicines: {len(want_m)} medicines -> {len(work)} slots')
        if args.random:
            import random as _r
            _r.Random(args.seed).shuffle(work)
        if args.limit:
            work = work[:args.limit]

        print(f'{len(work)} answers to generate with {args.model}')
        if args.dry_run:
            mid, gen, intent, heading, body, url, form, stype = work[0]
            print('\n--- SYSTEM ---\n' + system_for(form, stype))
            print('\n--- USER ---\n' +
                  build_user_prompt(gen, intent, heading, body,
                                    brand_of.get(mid, ''), stype)[:1200])
            return

        ok = refused = failed = skipped = 0
        for i, (mid, gen, intent, heading, body, url, form, stype) in enumerate(work, 1):
            system = system_for(form, stype)
            try:
                kwargs = {}
                if args.temperature is not None:
                    kwargs['temperature'] = args.temperature
                resp = client.chat.completions.create(
                    model=args.model,
                    messages=[{'role': 'system', 'content': system},
                              {'role': 'user',
                               'content': build_user_prompt(
                                   gen, intent, heading, body,
                                   brand_of.get(mid, ''), stype)}],
                    **kwargs
                )
                text = (resp.choices[0].message.content or '').strip()
            except Exception as err:
                print(f'  [{i}/{len(work)}] {gen}/{intent}: API error {err}')
                failed += 1
                # If nothing has succeeded and several calls have failed, the
                # fault is the request, not the network. Stop rather than
                # working through 2,331 identical 400s two seconds apart.
                if ok == 0 and failed >= 3:
                    sys.exit('\nThree failures, no successes - the request '
                             'itself is wrong, not the connection. Fix the '
                             'error above and re-run; nothing was written.')
                time.sleep(2)
                continue

            if text == 'NOT_IN_SECTION' or len(text) < 40:
                refused += 1
                continue

            # A DRAFT is generated_by = 'raw-section'. An earlier version of
            # this guard read `answers.generated_by is null`, which is false for
            # every draft -- so the DO UPDATE never fired, no row changed, and
            # the run still reported "generated 20". Silent no-ops in a write
            # path are exactly the class of bug this whole suite exists to
            # catch, and this one was in the writer itself.
            cur.execute("""
                insert into answers (medicine_id, intent, lang, body, source_url,
                                     generated_by, reviewed_at, form_group)
                values (%s,%s,%s,%s,%s,%s,null,%s)
                on conflict (medicine_id, intent, lang, form_group) do update
                   set body = excluded.body,
                       source_url = excluded.source_url,
                       generated_by = excluded.generated_by,
                       generated_at = now(),
                       reviewed_at = null
                 where answers.generated_by is null
                    or answers.generated_by = 'raw-section'
                returning id
            """.replace(
                "where answers.generated_by is null\n"
                "                    or answers.generated_by = 'raw-section'",
                "where answers.reviewed_at is null" if args.regenerate else
                "where answers.generated_by is null\n"
                "                    or answers.generated_by = 'raw-section'"),
                (mid, intent, args.lang, text, url,
                 args.model + ('+datasheet' if stype == 'datasheet' else ''), form))
            # Never trust the API call as proof of a write. Count the row.
            if cur.fetchone() is None:
                skipped += 1
                print(f'  [{i}/{len(work)}] {gen}/{intent}: NOT WRITTEN - a '
                      f'reviewed answer already exists for this key')
                continue
            ok += 1
            if i % 25 == 0:
                conn.commit()
                print(f'  [{i}/{len(work)}] ok={ok} refused={refused} '
                      f'failed={failed} skipped={skipped}')
        conn.commit()

        print(f'\ngenerated {ok} | refused (not in section) {refused} | '
              f'failed {failed} | skipped {skipped}')
        if ok:
            cur.execute("select count(*) from answers where generated_by is not null "
                        "and generated_by <> 'raw-section'")
            print(f'real answers now in the database: {cur.fetchone()[0]}')
        print('All rows have reviewed_at = NULL and are NOT served until a '
              'pharmacist reviews them.')


if __name__ == '__main__':
    main()
