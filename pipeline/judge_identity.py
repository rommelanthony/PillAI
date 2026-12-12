#!/usr/bin/env python3
"""
judge_identity.py — a model used as a CHECK, not as a generator.

Generation cannot fail: whatever the model returns is an answer, and a wrong
one looks exactly like a right one. Judging can fail, which is the whole
point of it. The question put to the model is narrow and verifiable:

    "Does this section describe <medicine>? If not, what does it describe?"

Two rules make it a check rather than another guess:

  1. TWO MODELS must agree before a verdict counts. A disagreement is not
     resolved by picking a favourite — it goes to the human queue, because a
     case two models read differently is exactly the case worth a person's
     attention.
  2. The judge NEVER writes to `medicines` or `cmi_documents`. It only files
     rows for review. A model may not silently reassign a medicine.

Cost: judging is one short call per document with a truncated section, so the
whole 1,404-document corpus is roughly a tenth of a generation run. Judge the
review queue first (--queue) and you spend almost nothing.

    export OPENAI_API_KEY=...
    python3 judge_identity.py --dsn ... --queue uncorroborated --limit 50
    python3 judge_identity.py --dsn ... --all --models gpt-5.6,gpt-5.6-mini
    python3 judge_identity.py --dsn ... --queue uncorroborated --dry-run
"""

import argparse
import json
import re
import sys
import time

try:
    import psycopg
except ImportError:
    sys.exit("pip install 'psycopg[binary]'")

SYSTEM = """You verify which medicine a Consumer Medicine Information section \
is about. You are a checker, not a writer.

You are given a medicine name and one section of a leaflet. Decide whether the \
section is describing THAT medicine.

Rules:
- A leaflet routinely mentions OTHER medicines — interactions, alternatives, \
things not to take alongside. Mentioning another medicine is not evidence.
- Judge by what the section says the medicine IS and DOES, not by which names \
appear.
- If the section is about a different medicine, name that medicine.
- If the section genuinely does not say, answer "unclear". Do not guess.

Reply with JSON only, no other text:
{"verdict": "yes" | "no" | "unclear", "actual": "<medicine name or null>", \
"why": "<at most 15 words>"}"""


def build_prompt(generic, key, heading, body):
    return (f'Medicine claimed: {generic}\n'
            f'Section: {key}\n'
            f'Heading: {heading}\n'
            f'--- SECTION ---\n{(body or "")[:4000]}\n--- END ---')


def ask(client, model, generic, key, heading, body):
    r = client.chat.completions.create(
        model=model,
        messages=[{'role': 'system', 'content': SYSTEM},
                  {'role': 'user', 'content': build_prompt(generic, key, heading, body)}],
        temperature=0,
    )
    txt = (r.choices[0].message.content or '').strip()
    m = re.search(r'\{.*\}', txt, re.S)
    if not m:
        return {'verdict': 'unclear', 'actual': None, 'why': 'unparseable reply'}
    try:
        return json.loads(m.group())
    except json.JSONDecodeError:
        return {'verdict': 'unclear', 'actual': None, 'why': 'unparseable reply'}


QUEUES = {
    # Documents whose identity nothing except the leaflet text supports.
    'uncorroborated': """
        select d.id, d.source_filename, m.generic_name, s.section_key, s.heading, s.body
        from cmi_documents d
        join medicines m on m.id = d.medicine_id
        join cmi_sections s on s.document_id = d.id and s.section_key = 'used_for'
        where position(lower(regexp_replace(m.generic_name,'[^a-zA-Z]','','g'))
                       in lower(regexp_replace(d.source_filename,'[^a-zA-Z]','','g'))) = 0
        order by d.id""",
    # Everything with a used_for section.
    'all': """
        select d.id, d.source_filename, m.generic_name, s.section_key, s.heading, s.body
        from cmi_documents d
        join medicines m on m.id = d.medicine_id
        join cmi_sections s on s.document_id = d.id and s.section_key = 'used_for'
        order by d.id""",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--queue', choices=list(QUEUES), default='uncorroborated')
    ap.add_argument('--models', default='gpt-5.6-mini,gpt-5.6',
                    help='two models; both must agree for a verdict to count')
    ap.add_argument('--limit', type=int, default=50)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--out', default='judge_results.json')
    args = ap.parse_args()

    models = [m.strip() for m in args.models.split(',') if m.strip()]
    if len(models) < 2 and not args.dry_run:
        sys.exit('two models are required — a single judge is just another guess')

    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()
        cur.execute(QUEUES[args.queue])
        rows = cur.fetchall()[:args.limit]

    print(f'{len(rows)} documents to judge, models: {", ".join(models)}')
    if args.dry_run:
        did, fn, gen, key, heading, body = rows[0]
        print('\n--- SYSTEM ---\n' + SYSTEM)
        print('\n--- USER ---\n' + build_prompt(gen, key, heading, body)[:1200])
        print(f'\n(dry run — no API calls; would judge {len(rows)} documents '
              f'with {len(models)} models = {len(rows)*len(models)} calls)')
        return

    try:
        from openai import OpenAI
    except ImportError:
        sys.exit("pip install openai")
    client = OpenAI()

    agree_yes, agree_no, disagree, unclear, results = 0, 0, 0, 0, []
    for i, (did, fn, gen, key, heading, body) in enumerate(rows, 1):
        try:
            vs = [ask(client, m, gen, key, heading, body) for m in models]
        except Exception as err:
            print(f'  [{i}/{len(rows)}] {fn}: API error {err}')
            time.sleep(2)
            continue
        verdicts = [v.get('verdict') for v in vs]
        rec = {'file': fn, 'claimed': gen, 'verdicts': vs}
        if len(set(verdicts)) > 1:
            disagree += 1
            rec['outcome'] = 'DISAGREE -> human'
        elif verdicts[0] == 'yes':
            agree_yes += 1
            rec['outcome'] = 'confirmed'
        elif verdicts[0] == 'no':
            agree_no += 1
            rec['outcome'] = 'CONTRADICTED -> human'
            print(f'  [{i}] {fn}: claimed {gen}, both models say '
                  f'{vs[0].get("actual")} — {vs[0].get("why")}')
        else:
            unclear += 1
            rec['outcome'] = 'unclear'
        results.append(rec)
        if i % 20 == 0:
            print(f'  [{i}/{len(rows)}] confirmed={agree_yes} contradicted={agree_no} '
                  f'disagree={disagree} unclear={unclear}')

    json.dump(results, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'\nconfirmed by both models   {agree_yes}')
    print(f'CONTRADICTED by both       {agree_no}   <- treat as errors, verify by hand')
    print(f'models disagreed           {disagree}   <- human queue')
    print(f'unclear                    {unclear}')
    print(f'\nwrote {args.out}. Nothing in the database was changed — by design.')


if __name__ == '__main__':
    main()
