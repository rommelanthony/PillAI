#!/usr/bin/env python3
"""
gen_patient_intents.py - the questions patients actually ask (12 Dec 2026).

Seven new answer intents, each pulled ONLY from the leaflet's own sections:

  missed_dose     What should I do if I miss a dose?
  how_to_take     How do I take it (food, water, time of day, swallowing)?
  first_week      What to expect when I start (how soon it works, early effects)?
  alcohol         Can I drink alcohol?
  driving         Can I drive or use machines?
  stopping        How do I stop safely?
  storage_travel  How do I store it, and travel with it?

Two phases, so nothing reaches the database without a dry run first:

  python gen_patient_intents.py generate --out runs/intents.jsonl [--limit 40 --random]
      calls the model, runs the grounding gate, writes JSONL only.
  python gen_patient_intents.py apply --in runs/intents.jsonl [--commit]
      snapshots, then inserts rows that passed the gate. Without --commit it
      rolls back (a dry run of the write). Every row: reviewed_at = NULL.

The leaflet is the only source. If it does not answer the question, the model
returns NOT_IN_SECTION and no row is written - the app then says it has no
answer rather than inventing one.
"""
import argparse, json, os, random, re, sys
from concurrent.futures import ThreadPoolExecutor, as_completed

import psycopg
import db
from common import PLAIN_STYLE, gate, chat, fk_grade, PIPE

sys.path.insert(0, PIPE)
from generate_answers import SYSTEM as BASE_SYSTEM, MULTIFORM_RULE  # noqa: E402

INTENTS = {
    'missed_dose': dict(
        q='What should I do if I forget or miss a dose of {name}?',
        sections=['dose', 'warnings'], need=r'forget|miss(?:ed)? (?:a |your |the )?dose|missed',
        focus='Answer only about a missed or forgotten dose: whether to take it when \
remembered, when to skip it, and never to double up - exactly as the leaflet says. \
If the leaflet gives no missed-dose advice, reply NOT_IN_SECTION.'),
    'how_to_take': dict(
        q='How should I take {name}?',
        sections=['dose'], need=r'.',
        focus='Answer about HOW to take or use it: with or without food, with water, \
time of day, swallowing whole or not, how to use the device, how long to keep \
taking it. Give dose amounts only if the leaflet states them, copied exactly.'),
    'first_week': dict(
        q='What can I expect in the first week or so after starting {name}?',
        sections=['dose', 'side_effects', 'warnings'],
        need=r'first (?:few )?(?:day|week|dose|month)|start(?:ing)? (?:to )?(?:take|use|treatment)|'
             r'(?:begin|start)s? to work|take[s]? (?:a few |several |some )?(?:days|weeks)|'
             r'when you (?:first )?start',
        focus='Answer only about the START of treatment: how soon it begins to work, \
effects the leaflet says can happen when starting or in the first days or weeks, \
and any checks or dose changes at the start. Only use what the leaflet ties to \
starting. Do not list every side effect, and do not repeat the whole dosing \
schedule. If the leaflet says nothing tied to the start of treatment, reply \
NOT_IN_SECTION.'),
    'alcohol': dict(
        q='Can I drink alcohol while taking {name}?',
        sections=['warnings', 'dose', 'side_effects', 'storage'], need=r'alcohol',
        focus='Answer only about alcohol, using what the leaflet says. If the \
leaflet only mentions alcohol as an ingredient (for example "contains alcohol"), \
say that instead. If it says nothing about alcohol, reply NOT_IN_SECTION.'),
    'driving': dict(
        q='Can I drive or use machines while taking {name}?',
        sections=['warnings', 'dose', 'side_effects', 'storage'],
        need=r'\bdriv|machiner|operat(?:e|ing) machines',
        focus='Answer only about driving, using machines or doing things that need \
you to be alert, and the effects the leaflet gives as the reason. If it says \
nothing about this, reply NOT_IN_SECTION.'),
    'stopping': dict(
        q='Can I stop taking {name}, and how do I stop safely?',
        sections=['dose', 'warnings', 'storage'],
        need=r'stop (?:taking|using|your|treatment)|do not stop|suddenly|without (?:first )?'
             r'(?:checking|talking|asking)|how long to (?:take|use)|reduc',
        focus='Answer only about stopping: whether to keep taking it even when you \
feel well, not stopping suddenly, what can happen if you stop, and that the \
doctor decides how to stop - all only as the leaflet says. Do not advise anyone \
to stop. If the leaflet says nothing about stopping or how long to take it, \
reply NOT_IN_SECTION.'),
    'storage_travel': dict(
        q='How should I store {name}, and what about when I travel?',
        sections=['storage', 'dose', 'warnings'], need=r'stor|keep|fridge|refrigerat|temperature|°C',
        focus='Answer about storage, using only the points the leaflet actually \
gives (for example temperature, fridge, light and moisture, keeping it in the \
pack, away from children, how long it lasts once opened, disposal). Skip any \
point the leaflet does not cover - never list what it leaves out. Mention travel ONLY with what the leaflet says \
(for example not leaving it in a car, carrying it with you). Do not invent \
travel advice; if the leaflet has none, do not mention travel.'),
}

MULTI_SECTION_NOTE = """
For this question you are given SEVERAL sections of the same leaflet, each \
labelled. Treat them together as "the section": the grounding rules apply to \
all of them. The question is narrower than any one section; answer only it."""


def system_for(intent, form):
    return (BASE_SYSTEM + MULTI_SECTION_NOTE + (MULTIFORM_RULE if form == 'multiple' else '')
            + '\n\nTHIS QUESTION:\n' + INTENTS[intent]['focus'] + '\n' + PLAIN_STYLE)


def load_slots(cur, only_meds=None):
    """One document per (medicine, form_group): the one with the longest dose
    section, matching how generate_answers.py picks its source."""
    cur.execute("""
        select m.id, m.generic_name, d.id, coalesce(d.form_group,'unknown'), d.source_url,
               d.raw_text, s.section_key, s.heading, s.body
        from cmi_documents d
        join medicines m on m.id = d.medicine_id
        join cmi_sections s on s.document_id = d.id
        where d.withdrawn_at is null and m.is_active
          -- consumer leaflets only: data-sheet medicines get the 3 core answers
          -- (generate_answers.py), not patient questions or quiz items
          and d.source_type = 'cmi'
        order by m.id, d.id, s.ordinal""")
    docs = {}
    for mid, gen, did, form, url, raw, key, head, body in cur.fetchall():
        d = docs.setdefault(did, dict(mid=mid, gen=gen, did=did, form=form, url=url,
                                      raw=raw or '', sec={}))
        if key in d['sec']:
            d['sec'][key] = (d['sec'][key][0], d['sec'][key][1] + '\n' + (body or ''))
        else:
            d['sec'][key] = (head, body or '')
    best = {}
    for d in docs.values():
        k = (d['mid'], d['form'])
        ln = len(d['sec'].get('dose', ('', ''))[1])
        if k not in best or ln > best[k][0]:
            best[k] = (ln, d)
    out = [v[1] for v in best.values()]
    if only_meds:
        out = [d for d in out if d['mid'] in only_meds]
    cur.execute("""select medicine_id, string_agg(distinct name, ', ' order by name)
                   from medicine_names where kind='brand' group by 1""")
    brands = dict(cur.fetchall())
    for d in out:
        d['brands'] = brands.get(d['mid'], '')
    return out


def build(d, intent):
    spec = INTENTS[intent]
    parts = []
    for key in spec['sections']:
        if key in d['sec']:
            h, b = d['sec'][key]
            parts.append(f'[{key.upper()} - "{h}"]\n{b[:9000]}')
    text = '\n\n'.join(parts)
    if not text.strip() or not re.search(spec['need'], text, re.I):
        return None, None
    who = f"{d['gen']} (sold in New Zealand as {d['brands']})" if d['brands'] else d['gen']
    user = (f"Medicine: {who}\nQuestion: {spec['q'].format(name=d['gen'])}\n"
            f"--- CMI SECTIONS START ---\n{text}\n--- CMI SECTIONS END ---")
    return user, text


def work(d, intent, model):
    user, text = build(d, intent)
    base = dict(medicine_id=d['mid'], generic=d['gen'], form_group=d['form'], intent=intent,
                source_url=d['url'], document_id=d['did'],
                source_sections=INTENTS[intent]['sections'])
    if user is None:
        return dict(base, status='no_source_text')
    system = system_for(intent, d['form'])
    body = chat(system, user, model)
    tries = 1
    while True:
        if body.strip().startswith('NOT_IN_SECTION') or len(body) < 40:
            return dict(base, status='not_in_leaflet')
        probs = gate(body, text, d['raw'], intent)
        if not probs or tries >= 3:
            break
        body = chat(system, user + '\n\nYOUR LAST ANSWER WAS REJECTED. Problems:\n- '
                    + '\n- '.join(probs) + '\nWrite it again, fixing these. Only use the leaflet.\n'
                    + 'Rejected answer:\n' + body, model)
        tries += 1
    return dict(base, status='ok' if not probs else 'failed_gate', problems=probs,
                body=body, grade=fk_grade(body), tries=tries)


def cmd_generate(a):
    with psycopg.connect(db.dsn()) as conn:
        only = {int(x) for x in a.medicines.split(',') if x.strip()} if a.medicines else None
        docs = load_slots(conn.cursor(), only)
        have = set()
        if a.missing_only:
            c2 = conn.cursor()
            c2.execute("select medicine_id, form_group, intent from answers where intent = any(%s)",
                       (list(INTENTS),))
            have = set(c2.fetchall())
    intents = a.intents.split(',') if a.intents else list(INTENTS)
    jobs = [(d, i) for d in docs for i in intents if (d['mid'], d['form'], i) not in have]
    done = set()
    if os.path.exists(a.out) and not a.fresh:
        for line in open(a.out, encoding='utf-8'):
            r = json.loads(line)
            done.add((r['medicine_id'], r['form_group'], r['intent']))
    jobs = [(d, i) for d, i in jobs if (d['mid'], d['form'], i) not in done]
    if a.random:
        random.Random(a.seed).shuffle(jobs)
    if a.limit:
        jobs = jobs[:a.limit]
    print(f'{len(docs)} slots, {len(jobs)} jobs to run ({len(done)} already in {a.out})', flush=True)
    counts = {}
    with open(a.out, 'a' if not a.fresh else 'w', encoding='utf-8') as f, \
            ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(work, d, i, a.model): (d, i) for d, i in jobs}
        for n, fu in enumerate(as_completed(futs), 1):
            d, i = futs[fu]
            try:
                r = fu.result()
            except Exception as e:
                r = dict(medicine_id=d['mid'], generic=d['gen'], form_group=d['form'], intent=i,
                         status='api_error', error=str(e)[:300])
            if r['status'] != 'api_error':
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
                f.flush()
            counts[r['status']] = counts.get(r['status'], 0) + 1
            if n % 100 == 0 or n == len(jobs):
                print(f'  {n}/{len(jobs)} {counts}', flush=True)
    print('done', counts)


def cmd_apply(a):
    rows = [json.loads(l) for l in open(a.inp, encoding='utf-8')]
    ok = [r for r in rows if r['status'] == 'ok']
    print(f'{len(rows)} results, {len(ok)} passed the gate')
    with psycopg.connect(db.dsn()) as conn:
        cur = conn.cursor()
        label = f'patient-intents-{a.label}'
        cur.execute("""insert into answer_snapshots (snapshot_label, taken_at, answer_id, medicine_id,
                       intent, lang, form_group, body, source_url, generated_by, generated_at)
                       select %s, now(), id, medicine_id, intent, lang, form_group, body, source_url,
                              generated_by, generated_at from answers where intent = any(%s)""",
                    (label, list(INTENTS)))
        print(f'snapshot {label}: {cur.rowcount} existing rows of these intents')
        written = kept = 0
        for r in ok:
            cur.execute("""
                insert into answers (medicine_id, intent, lang, body, source_url, generated_by,
                                     reviewed_at, form_group, source_sections)
                values (%s,%s,'en',%s,%s,%s,null,%s,%s)
                on conflict (medicine_id, intent, lang, form_group) do update
                   set body = excluded.body, source_url = excluded.source_url,
                       generated_by = excluded.generated_by, generated_at = now(),
                       source_sections = excluded.source_sections, reviewed_at = null
                 where answers.reviewed_at is null
                returning id""",
                        (r['medicine_id'], r['intent'], r['body'], r['source_url'],
                         a.generated_by, r['form_group'], r['source_sections']))
            if cur.fetchone():
                written += 1
            else:
                kept += 1
        cur.execute("select count(*) from answers where intent = any(%s) and reviewed_at is not null",
                    (list(INTENTS),))
        print(f'written {written} | kept (already reviewed) {kept} | reviewed rows of new intents: '
              f'{cur.fetchone()[0]}')
        if a.commit:
            conn.commit()
            print('COMMITTED. All new rows are unreviewed and not served until a pharmacist signs off.')
        else:
            conn.rollback()
            print('DRY RUN - rolled back. Add --commit to write.')


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest='cmd', required=True)
    g = sp.add_parser('generate')
    g.add_argument('--out', required=True)
    g.add_argument('--model', default='gpt-5.6-luna')
    g.add_argument('--intents')
    g.add_argument('--medicines', help='comma-separated medicine ids: only these medicines')
    g.add_argument('--missing-only', action='store_true',
                   help='skip (medicine, form, intent) slots that already have an answer')
    g.add_argument('--limit', type=int)
    g.add_argument('--random', action='store_true')
    g.add_argument('--seed', type=int, default=7)
    g.add_argument('--workers', type=int, default=8)
    g.add_argument('--fresh', action='store_true')
    p = sp.add_parser('apply')
    p.add_argument('--in', dest='inp', required=True)
    p.add_argument('--label', default='2026-12-12')
    p.add_argument('--generated-by', default='gpt-5.6-luna+patient-v1')
    p.add_argument('--commit', action='store_true')
    a = ap.parse_args()
    (cmd_generate if a.cmd == 'generate' else cmd_apply)(a)


if __name__ == '__main__':
    main()
