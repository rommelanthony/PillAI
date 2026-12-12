#!/usr/bin/env python3
"""
plain_rewrite.py - the plain-language layer (12 Dec 2026).

Rewrites existing used_for / dose / side_effects answers to about a Year 8
reading level, with a "Key points:" line first. The model sees the current
answer AND the leaflet section it came from, and may use nothing else.

A rewrite is written only if it passes the grounding gate (common.gate) PLUS:
  - it keeps every dose figure the current answer carries
  - it keeps 0800 POISON / 111 / CARM / ONCE A WEEK where the current answer has them
  - it keeps every hand safety fix in safety_fixes.json
Otherwise the current body stays and the row is listed for a human.

The review gate is untouched: a rewritten row is written with reviewed_at = NULL
(and the DB trigger 'answers_reset_review' nulls it anyway if a reviewed body
ever changes). The pre-rewrite bodies go to answer_snapshots first.

  python plain_rewrite.py generate --out runs/plain.jsonl [--limit 30 --random]
  python plain_rewrite.py apply --in runs/plain.jsonl [--commit]
"""
import argparse, json, os, random
from concurrent.futures import ThreadPoolExecutor, as_completed

import psycopg
import db
from common import PLAIN_STYLE, gate, chat, fk_grade

SYSTEM = """You rewrite medicine answers for Pill-AI, a New Zealand consumer \
medicines app, so that people with low literacy, low vision or limited English \
can understand them.

You get: the CURRENT ANSWER, and the Medsafe leaflet SECTION it was written from.

RULES:
- Rewrite the current answer in plainer words. Do not add facts. Everything you \
say must be in the current answer or the section; when in doubt, follow the section.
- Keep EVERY instruction, limit, warning, age limit, "do not" rule, dose figure \
(copied exactly, same units), frequency, and "get help now" instruction from the \
current answer. Keep the Poisons Centre line (0800 POISON (0800 764 766) or dial \
111) and the CARM line if the current answer has them.
- Do not say how common an effect is unless the section grades it.
- Never mention the section, the leaflet or "the information". The reader cannot \
see it.
- Do not tell anyone to start, stop or change a medicine.
- Keep a closing line pointing to a pharmacist or doctor if the current answer has one.
""" + PLAIN_STYLE


def load(cur, ids=None):
    cur.execute("""
        select a.id, a.intent, a.form_group, a.body, m.generic_name, d.raw_text,
               (select string_agg(s.body, E'\n' order by s.ordinal) from cmi_sections s
                 where s.document_id = d.id and s.section_key = a.intent) as sec
        from answers a
        join medicines m on m.id = a.medicine_id
        join lateral (select * from cmi_documents d where d.source_url = a.source_url
                      and d.medicine_id = a.medicine_id order by d.withdrawn_at nulls first limit 1) d on true
        where a.intent in ('used_for','dose','side_effects')
          and a.generated_by is not null and a.generated_by <> 'raw-section'
          and a.reviewed_at is null
          and a.body not like 'Key points:%%'
          """ + (" and a.id = any(%(ids)s)" if ids else "") + " order by a.id", {'ids': ids})
    return cur.fetchall()


def work(row, model):
    aid, intent, form, body, gen, raw, sec = row
    base = dict(answer_id=aid, intent=intent, generic=gen, form_group=form)
    if not sec:
        return dict(base, status='no_section')
    user = (f'Medicine: {gen}\nQuestion type: {intent}\n'
            f'--- CURRENT ANSWER ---\n{body}\n--- END ---\n'
            f'--- SECTION ---\n{sec[:12000]}\n--- END ---')
    new = chat(SYSTEM, user, model)
    tries = 1
    while True:
        probs = gate(new, sec, raw or '', intent, answer_id=aid, old_body=body)
        if not probs or tries >= 3:
            break
        new = chat(SYSTEM, user + '\n\nYOUR LAST REWRITE WAS REJECTED. Problems:\n- '
                   + '\n- '.join(probs) + '\nRewrite again, fixing these.\nRejected rewrite:\n' + new,
                   model)
        tries += 1
    return dict(base, status='ok' if not probs else 'failed_gate', problems=probs, body=new,
                old_grade=fk_grade(body), grade=fk_grade(new), tries=tries)


def cmd_generate(a):
    with psycopg.connect(db.dsn()) as conn:
        rows = load(conn.cursor(), [int(x) for x in a.ids.split(',')] if a.ids else None)
    done = set()
    if os.path.exists(a.out) and not a.fresh:
        done = {json.loads(l)['answer_id'] for l in open(a.out, encoding='utf-8')}
    rows = [r for r in rows if r[0] not in done]
    if a.random:
        random.Random(a.seed).shuffle(rows)
    if a.limit:
        rows = rows[:a.limit]
    print(f'{len(rows)} answers to rewrite ({len(done)} already done)', flush=True)
    counts = {}
    with open(a.out, 'w' if a.fresh else 'a', encoding='utf-8') as f, ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(work, r, a.model): r for r in rows}
        for n, fu in enumerate(as_completed(futs), 1):
            try:
                r = fu.result()
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
                f.flush()
            except Exception as e:
                r = {'status': 'api_error'}
                print('  api error', futs[fu][0], str(e)[:200])
            counts[r['status']] = counts.get(r['status'], 0) + 1
            if n % 100 == 0 or n == len(rows):
                print(f'  {n}/{len(rows)} {counts}', flush=True)


def cmd_apply(a):
    rows = [json.loads(l) for l in open(a.inp, encoding='utf-8')]
    ok = [r for r in rows if r['status'] == 'ok']
    print(f'{len(rows)} results, {len(ok)} passed the gate')
    with psycopg.connect(db.dsn()) as conn:
        cur = conn.cursor()
        label = f'pre-plain-{a.label}'
        cur.execute("""insert into answer_snapshots (snapshot_label, taken_at, answer_id, medicine_id,
                       intent, lang, form_group, body, source_url, generated_by, generated_at)
                       select %s, now(), id, medicine_id, intent, lang, form_group, body, source_url,
                              generated_by, generated_at from answers where id = any(%s)""",
                    (label, [r['answer_id'] for r in ok]))
        print(f'snapshot {label}: {cur.rowcount} rows')
        n = 0
        for r in ok:
            cur.execute("""update answers set body = %s, reviewed_at = null,
                             generated_by = generated_by || '+plain-v1', generated_at = now()
                           where id = %s and reviewed_at is null and body not like 'Key points:%%'""",
                        (r['body'], r['answer_id']))
            n += cur.rowcount
        print(f'rewritten {n}')
        if a.commit:
            conn.commit()
            print('COMMITTED (all unreviewed).')
        else:
            conn.rollback()
            print('DRY RUN - rolled back. Add --commit to write.')


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest='cmd', required=True)
    g = sp.add_parser('generate')
    g.add_argument('--out', required=True)
    g.add_argument('--model', default='gpt-5.6-luna')
    g.add_argument('--ids')
    g.add_argument('--limit', type=int)
    g.add_argument('--random', action='store_true')
    g.add_argument('--seed', type=int, default=3)
    g.add_argument('--workers', type=int, default=8)
    g.add_argument('--fresh', action='store_true')
    p = sp.add_parser('apply')
    p.add_argument('--in', dest='inp', required=True)
    p.add_argument('--label', default='2026-12-12')
    p.add_argument('--commit', action='store_true')
    a = ap.parse_args()
    (cmd_generate if a.cmd == 'generate' else cmd_apply)(a)


if __name__ == '__main__':
    main()
