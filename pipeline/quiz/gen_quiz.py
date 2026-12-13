#!/usr/bin/env python3
"""
gen_quiz.py - Learn-tab quiz questions, made offline and pharmacist-reviewed.

The app used to ask gpt-4o for a fresh question every time, so patients saw
medicine facts nobody had checked. Now every question is generated here from
the medicine's own Medsafe leaflet sections, passes a grounding gate, and is
only served once a pharmacist approves it (RLS on quiz_questions: reviewed and
not stale). Nothing in this file ever sets reviewed_at except `import`, which
copies a pharmacist's signed decision from the review workbook.

  python gen_quiz.py generate --out runs/quiz.jsonl [--limit 20 --random] [--per-med 3]
      calls the model, runs the gate, writes JSONL only.
  python gen_quiz.py apply --in runs/quiz.jsonl [--commit]
      inserts rows that passed the gate (reviewed_at NULL). Dry run without --commit.
  python gen_quiz.py export --xlsx "Pill-AI quiz review.xlsx"
      unreviewed questions -> a workbook for the pharmacist.
  python gen_quiz.py import --xlsx "Pill-AI quiz review.xlsx" [--apply]
      APPROVE publishes, REJECT records and stays hidden, blank is left alone.
  python gen_quiz.py stale [--commit]
      after a Medsafe refresh: a question whose leaflet section changed, or
      whose leaflet was withdrawn, stops serving until regenerated.

Gate (a question failing any check is dropped, never published):
  - no digits in the question or any choice: no dose amounts in a quiz, so a
    wrong option can never be a dangerous dose
  - 4 distinct choices, no "all/none of the above", exactly one correct index
  - the model's quote must appear word for word in that leaflet section
  - every number in the explanation must appear in that section
"""
import argparse, datetime as dt, hashlib, json, os, random, re, sys
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'patient_layer'))
import psycopg  # noqa: E402
import db  # noqa: E402
from common import chat  # noqa: E402

SECTIONS = ('used_for', 'dose', 'warnings', 'side_effects', 'storage')
LABEL = {'used_for': 'What it is used for', 'dose': 'How to take it',
         'warnings': 'Before and while you take it', 'side_effects': 'Side effects',
         'storage': 'Storage'}

SYSTEM = """You write short multiple-choice quiz questions that help New Zealand \
patients learn about a medicine they take. You are given labelled sections of \
the medicine's official Medsafe Consumer Medicine Information leaflet. They are \
your ONLY source.

Rules:
- Every fact in the question, the correct choice and the explanation must be \
stated in the given sections. Do not use outside knowledge.
- Never ask about dose amounts, strengths, numbers, times or ages. Use no digits \
anywhere in the question or choices.
- Ask about things that matter for safe use: what it treats, how to take it \
(with food, swallow whole, keep taking it), when to see a doctor, storage, \
common or serious side effects, what to avoid.
- Avoid form-specific details (injection technique, inhaler steps) unless the \
leaflet only covers one form.
- Wrong choices must be plausible but clearly wrong by the leaflet. Never make a \
wrong choice that would be dangerous if someone believed it was right.
- Never ask which symptom is serious, mild or needs help: a wrong choice there \
would teach someone to ignore a symptom. For side effects, name one symptom the \
leaflet gives and ask what to do about it, with actions as the choices.
- Each wrong choice must be something the leaflet does not say, and must not be \
true for this medicine in general.
- No "all of the above" or "none of the above".
- Plain English for a Year 8 reader. Question under 20 words, choices under 12 words.
- Explanation: one or two sentences saying why the answer is right, from the leaflet.
- quote: a short exact phrase (5 to 20 words) copied word for word from the \
section that supports the correct answer.

Reply with JSON only:
{"questions":[{"section":"<section key>","question":"...","choices":["...","...","...","..."],\
"correct_index":0,"explanation":"...","quote":"..."}]}"""


def norm(s):
    s = (s or '').lower().replace('’', "'").replace('‘', "'")
    s = re.sub(r'[‐-―]', '-', s)
    return re.sub(r'\s+', ' ', s).strip()


def h(t):
    return hashlib.sha256((t or '').encode('utf-8')).hexdigest()[:32]


def join_bodies(bodies):
    """How a section's rows become one text. stale uses it too, so the hashes match."""
    out = ''
    for b in bodies:
        out = (out + '\n' + (b or '')).strip()
    return out


def section_text(sections, keys):
    return '\n'.join(f'{k}:{sections.get(k, "")}' for k in sorted(keys))


def gate(q, sections):
    probs = []
    sec = q.get('section')
    if sec not in sections:
        return [f'unknown section {sec!r}']
    choices = q.get('choices') or []
    if len(choices) != 4 or len({norm(c) for c in choices}) != 4:
        probs.append('needs 4 distinct choices')
    ci = q.get('correct_index')
    if not isinstance(ci, int) or not 0 <= ci <= 3:
        probs.append('bad correct_index')
    if re.search(r'\d', q.get('question', '') + ' '.join(choices)):
        probs.append('digit in question or choices')
    if any(re.search(r'\b(all|none) of the above\b', c, re.I) for c in choices):
        probs.append('all/none of the above')
    body = norm(sections[sec])
    quote = norm(q.get('quote'))
    if len(quote.split()) < 4 or quote not in body:
        probs.append('quote not found in section')
    for n in re.findall(r'\d+(?:\.\d+)?', q.get('explanation', '')):
        if n not in body:
            probs.append(f'number {n} not in section')
    if not q.get('explanation') or not q.get('question'):
        probs.append('missing text')
    return probs


def load_meds(cur):
    """One leaflet per medicine: the live one with the most text in used_for + dose."""
    cur.execute("""
        select m.id, m.generic_name, d.id, d.source_url, s.section_key, s.body
        from cmi_documents d
        join medicines m on m.id = d.medicine_id
        join cmi_sections s on s.document_id = d.id
        where d.withdrawn_at is null and m.is_active
          -- consumer leaflets only: data-sheet medicines get the 3 core answers
          -- (generate_answers.py), not patient questions or quiz items
          and d.source_type = 'cmi'
        order by m.id, d.id, s.section_key, s.ordinal""")
    docs = {}
    for mid, name, did, url, key, body in cur.fetchall():
        d = docs.setdefault(did, dict(mid=mid, name=name, url=url, sections={}))
        if key in SECTIONS:
            d['sections'][key] = join_bodies([d['sections'].get(key, ''), body])
    best = {}
    for d in docs.values():
        size = len(d['sections'].get('used_for', '')) + len(d['sections'].get('dose', ''))
        if d['mid'] not in best or size > best[d['mid']][0]:
            best[d['mid']] = (size, d)
    return [d for _, d in best.values() if d['sections']]


def gen_one(med, per_med, model):
    user = (f'Medicine: {med["name"]}\nWrite up to {per_med} questions, each from a different section.\n\n'
            + '\n\n'.join(f'[{k}] {LABEL[k]}\n{v}' for k, v in med['sections'].items()))
    raw = chat(SYSTEM, user, model)
    m = re.search(r'\{.*\}', raw, re.S)
    try:
        qs = json.loads(m.group(0))['questions'] if m else []
    except (json.JSONDecodeError, KeyError, TypeError):
        qs = []
    out = []
    rnd = random.Random(med['mid'])
    for q in qs[:per_med]:
        if isinstance(q.get('section'), str):  # models sometimes echo the label: "[dose]"
            q['section'] = q['section'].strip().strip('[]').strip()
        probs = gate(q, med['sections'])
        if not probs:  # models put the answer first; spread it over A-D
            order = list(range(4)); rnd.shuffle(order)
            q['choices'] = [q['choices'][i] for i in order]
            q['correct_index'] = order.index(q['correct_index'])
        sec = q.get('section')
        out.append(dict(medicine_id=med['mid'], medicine=med['name'], source_url=med['url'],
                        section=sec, question=q.get('question'), choices=q.get('choices'),
                        correct_index=q.get('correct_index'), explanation=q.get('explanation'),
                        quote=q.get('quote'), model=model,
                        source_hash=h(section_text(med['sections'], [sec])) if sec in med['sections'] else None,
                        status='ok' if not probs else 'rejected', problems=probs))
    if not out:
        out.append(dict(medicine_id=med['mid'], medicine=med['name'], status='no_output', problems=['model gave no questions']))
    return out


def cmd_generate(a):
    with psycopg.connect(db.dsn()) as conn:
        cur = conn.cursor()
        meds = load_meds(cur)
        if a.skip_existing:
            cur.execute('select distinct medicine_id from quiz_questions where not is_stale')
            have = {r[0] for r in cur.fetchall()}
            meds = [m for m in meds if m['mid'] not in have]
    if a.random:
        random.Random(a.seed).shuffle(meds)
    if a.limit:
        meds = meds[:a.limit]
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    n = {'ok': 0, 'rejected': 0, 'no_output': 0}
    with open(a.out, 'w', encoding='utf-8') as f, ThreadPoolExecutor(a.workers) as ex:
        futs = [ex.submit(gen_one, m, a.per_med, a.model) for m in meds]
        for i, fu in enumerate(as_completed(futs), 1):
            try:
                rows = fu.result()
            except Exception as e:  # noqa
                rows = [dict(status='no_output', problems=[f'error: {type(e).__name__}'])]
            for r in rows:
                n[r['status']] += 1
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
            if i % 25 == 0:
                print(f'  {i}/{len(meds)} medicines', flush=True)
    print(f'{len(meds)} medicines | questions ok {n["ok"]} | rejected by gate {n["rejected"]} | '
          f'no output {n["no_output"]} -> {a.out}')


def cmd_apply(a):
    rows = [json.loads(l) for l in open(a.inp, encoding='utf-8')]
    ok = [r for r in rows if r['status'] == 'ok']
    with psycopg.connect(db.dsn()) as conn:
        cur = conn.cursor()
        cur.executemany("""insert into quiz_questions (medicine_id, question, choices, correct_index,
                             explanation, source_url, source_sections, source_hash, generated_by)
                           values (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        [(r['medicine_id'], r['question'], r['choices'], r['correct_index'],
                          r['explanation'], r['source_url'], [r['section']], r['source_hash'],
                          f'{r["model"]}+quiz-v1') for r in ok])
        print(f'{len(ok)} question(s) inserted, unreviewed (of {len(rows)} lines)')
        conn.commit() if a.commit else conn.rollback()
        print('COMMITTED' if a.commit else 'DRY RUN - rolled back')


HEAD = ['question_id', 'medicine', 'section', 'question', 'choice A', 'choice B', 'choice C',
        'choice D', 'correct', 'explanation', 'leaflet', 'decision', 'note', 'reviewer']


def cmd_export(a):
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment
    from openpyxl.worksheet.datavalidation import DataValidation
    with psycopg.connect(db.dsn()) as conn:
        cur = conn.cursor()
        cur.execute("""select q.id, m.generic_name, q.source_sections[1], q.question, q.choices,
                              q.correct_index, q.explanation, q.source_url
                       from quiz_questions q join medicines m on m.id = q.medicine_id
                       where q.reviewed_at is null and not q.is_stale
                         and coalesce(q.review_decision,'') <> 'REJECT'
                       order by m.generic_name, q.id""")
        rows = cur.fetchall()
    wb = Workbook(); ws = wb.active; ws.title = 'Quiz'
    ws.append(['Pill-AI quiz review. Decision: APPROVE publishes the question; REJECT keeps it hidden '
               '(say why in note); leave blank to skip. Check the correct answer against the leaflet.'])
    ws.append(HEAD)
    for c in ws[2]:
        c.font = Font(bold=True)
    for qid, med, sec, q, ch, ci, ex, url in rows:
        ws.append([qid, med, LABEL.get(sec, sec), q, *ch, 'ABCD'[ci], ex, url, '', '', ''])
    dv = DataValidation(type='list', formula1='"APPROVE,REJECT"', allow_blank=True)
    ws.add_data_validation(dv); dv.add(f'L3:L{max(3, ws.max_row)}')
    for col, w in zip('ABCDEFGHIJKLMN', (10, 22, 18, 40, 24, 24, 24, 24, 8, 40, 30, 12, 24, 14)):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=3):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical='top')
    wb.save(a.xlsx)
    print(f'{len(rows)} unreviewed question(s) -> {a.xlsx}')


def cmd_import(a):
    from openpyxl import load_workbook
    ws = load_workbook(a.xlsx, data_only=True)['Quiz']
    head = [str(c.value or '').strip().lower() for c in ws[2]]
    col = {k: head.index(k) for k in ('question_id', 'decision', 'note', 'reviewer')}
    todo = []
    for row in ws.iter_rows(min_row=3, values_only=True):
        if row[col['question_id']] is None:
            continue
        dec = str(row[col['decision']] or '').strip().upper()
        if not dec:
            continue
        if dec not in ('APPROVE', 'REJECT'):
            print(f'  question {row[col["question_id"]]}: unknown decision {dec!r}, skipped'); continue
        who = str(row[col['reviewer']] or '').strip()
        if not who:
            print(f'  question {row[col["question_id"]]}: no reviewer name, skipped'); continue
        todo.append((int(row[col['question_id']]), dec, str(row[col['note']] or '').strip() or None, who))
    with psycopg.connect(db.dsn()) as conn:
        cur = conn.cursor()
        n = {'APPROVE': 0, 'REJECT': 0, 'missing': 0, 'stale': 0}
        for qid, dec, note, who in todo:
            cur.execute('select is_stale from quiz_questions where id = %s', (qid,))
            r = cur.fetchone()
            if not r:
                n['missing'] += 1; print(f'  question {qid} not in database'); continue
            if r[0]:
                n['stale'] += 1; print(f'  question {qid} went stale since export, not published'); continue
            cur.execute("""update quiz_questions set review_decision = %s, review_note = %s, reviewed_by = %s,
                             reviewed_at = case when %s then now() else null end where id = %s""",
                        (dec, note, who, dec == 'APPROVE', qid))
            n[dec] += 1
        print(f'approve {n["APPROVE"]} | reject {n["REJECT"]} | not found {n["missing"]} | stale {n["stale"]}')
        conn.commit() if a.apply else conn.rollback()
        print('APPLIED' if a.apply else 'DRY RUN - nothing changed (add --apply)')


def cmd_stale(a):
    with psycopg.connect(db.dsn()) as conn:
        cur = conn.cursor()
        cur.execute("""
            select q.id, q.source_hash, q.is_stale, d.withdrawn_at,
                   q.source_sections[1],
                   (select array_agg(s.body order by s.ordinal)
                      from cmi_sections s where s.document_id = d.id and s.section_key = q.source_sections[1])
            from quiz_questions q
            left join lateral (select * from cmi_documents d where d.source_url = q.source_url
                               and d.medicine_id = q.medicine_id order by d.withdrawn_at nulls first limit 1) d on true""")
        changed = withdrawn = 0
        for qid, old, stale, wd, sec, bodies in cur.fetchall():
            if stale:
                continue
            new = h(section_text({sec: join_bodies(bodies or [])}, [sec]))
            if wd is not None:
                cur.execute("""update quiz_questions set is_stale = true, stale_at = now(),
                               stale_reason = 'source leaflet withdrawn' where id = %s""", (qid,)); withdrawn += 1
            elif old and old != new:
                cur.execute("""update quiz_questions set is_stale = true, stale_at = now(),
                               stale_reason = 'source section changed - regenerate' where id = %s""", (qid,)); changed += 1
        print(f'quiz: changed -> stale {changed} | withdrawn -> stale {withdrawn}')
        conn.commit() if a.commit else conn.rollback()
        print('COMMITTED' if a.commit else 'DRY RUN - rolled back')


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest='cmd', required=True)
    g = sp.add_parser('generate')
    g.add_argument('--out', default=os.path.join(HERE, 'runs', f'quiz-{dt.date.today()}.jsonl'))
    g.add_argument('--model', default='gpt-5.6-luna')
    g.add_argument('--per-med', type=int, default=3)
    g.add_argument('--limit', type=int, default=0)
    g.add_argument('--random', action='store_true')
    g.add_argument('--seed', type=int, default=7)
    g.add_argument('--workers', type=int, default=8)
    g.add_argument('--skip-existing', action='store_true', help='only medicines with no live questions')
    p = sp.add_parser('apply'); p.add_argument('--in', dest='inp', required=True); p.add_argument('--commit', action='store_true')
    e = sp.add_parser('export'); e.add_argument('--xlsx', default='Pill-AI quiz review.xlsx')
    i = sp.add_parser('import'); i.add_argument('--xlsx', required=True); i.add_argument('--apply', action='store_true')
    s = sp.add_parser('stale'); s.add_argument('--commit', action='store_true')
    a = ap.parse_args()
    {'generate': cmd_generate, 'apply': cmd_apply, 'export': cmd_export,
     'import': cmd_import, 'stale': cmd_stale}[a.cmd](a)


if __name__ == '__main__':
    main()
