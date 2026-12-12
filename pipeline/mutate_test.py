#!/usr/bin/env python3
"""
mutate_test.py — tests the tests.

A validation suite that has never failed tells you nothing. It might be
catching everything, or it might be incapable of catching anything: from the
outside those look identical, and that is exactly the failure mode that let
the Galvus leaflet be filed as metformin under a green 62% "documents matched".

So: deliberately break the data in ways that mirror the real bugs, run the
suite, and count how many breakages it notices. The output is a DETECTION
RATE per failure mode — the number that says whether the checks are real.

Every mutation runs inside a transaction that is ROLLED BACK. The database is
never left modified, even if the run crashes.

    python3 mutate_test.py --dsn postgresql://... --xlsx medsafe_CMI_combined.xlsx
    python3 mutate_test.py --dsn ... --xlsx ... --n 30 --seed 7

Exit code 1 if any mutation class scores below --min-detection (default 0.5),
because a check that misses half of a known failure mode is decorative.
"""

import argparse
import io
import json
import random
import re
import sys
from contextlib import redirect_stdout

try:
    import psycopg
    import pandas as pd
except ImportError:
    sys.exit("pip install 'psycopg[binary]' pandas openpyxl")

import validate_corpus as vc


# ─────────────────────────────────────────────────────────────────────────────
# Mutations. Each one mirrors a bug that actually happened, or one of the same
# shape that plausibly could. A mutation returns a human description, or None
# if the corpus has nothing to mutate for that class.
# ─────────────────────────────────────────────────────────────────────────────

def m_swap_medicine(cur, rnd):
    """THE GALVUS BUG: file a document under a different medicine entirely."""
    cur.execute("""select d.id, d.source_filename, d.medicine_id, m.generic_name
                   from cmi_documents d join medicines m on m.id = d.medicine_id
                   order by random() limit 1""")
    row = cur.fetchone()
    if not row:
        return None
    did, fn, mid, gen = row
    cur.execute("""select id, generic_name from medicines where id <> %s
                   order by random() limit 1""", (mid,))
    nid, ngen = cur.fetchone()
    cur.execute("update cmi_documents set medicine_id=%s where id=%s", (nid, did))
    # Re-point this document's answers too, but only where the target does not
    # already have one — (medicine_id, intent, lang) is unique. Delete the
    # collisions instead, which is what a real re-load would produce anyway.
    cur.execute("""delete from answers a
                   where a.medicine_id=%s
                     and a.source_url in (select source_url from cmi_documents where id=%s)
                     and exists (select 1 from answers b where b.medicine_id=%s
                                 and b.intent=a.intent and b.lang=a.lang)""",
                (mid, did, nid))
    cur.execute("""update answers set medicine_id=%s
                   where medicine_id=%s and source_url in
                     (select source_url from cmi_documents where id=%s)""", (nid, mid, did))
    return f'{fn}: {gen} -> {ngen}'


def m_swap_confusable(cur, rnd):
    """
    The harder version: swap to a LOOK-ALIKE name. A check that only notices
    wild mismatches will miss this, and look-alike errors are the ones that
    actually harm people.
    """
    cur.execute("""select d.id, d.source_filename, m.id, m.generic_name
                   from cmi_documents d join medicines m on m.id = d.medicine_id
                   order by random() limit 40""")
    for did, fn, mid, gen in cur.fetchall():
        head = gen.lower()[:4]
        cur.execute("""select id, generic_name from medicines
                       where id <> %s and lower(generic_name) like %s
                       order by random() limit 1""", (mid, head + '%'))
        alt = cur.fetchone()
        if alt:
            cur.execute("update cmi_documents set medicine_id=%s where id=%s", (alt[0], did))
            return f'{fn}: {gen} -> {alt[1]} (look-alike)'
    return None


def m_prose_heading(cur, rnd):
    """
    THE 39% BUG: a section whose heading is a sentence of running prose, which
    means the body underneath it is the wrong text.
    """
    cur.execute("select id, heading from cmi_sections order by random() limit 1")
    sid, _ = cur.fetchone()
    cur.execute("""update cmi_sections set heading =
                   'It is not known whether many of these side effects are due to taking'
                   where id=%s""", (sid,))
    return f'section {sid}: heading replaced with running prose'


def m_cross_intent(cur, rnd):
    """
    THE ABILIFY BUG: the right medicine, the wrong section — side-effect text
    served as the answer to "how much do I take?".
    """
    cur.execute("""select a.id, m.generic_name from answers a
                   join medicines m on m.id=a.medicine_id
                   where a.intent='dose' order by random() limit 1""")
    row = cur.fetchone()
    if not row:
        return None
    aid, gen = row
    cur.execute("""select body from answers where intent='side_effects'
                   and medicine_id <> (select medicine_id from answers where id=%s)
                   order by random() limit 1""", (aid,))
    body = cur.fetchone()
    if not body:
        return None
    cur.execute("update answers set body=%s where id=%s", (body[0], aid))
    return f'{gen}: dose answer replaced with another medicine’s side effects'


def m_truncate_section(cur, rnd):
    """Silent data loss: a section that keeps its heading but loses its body."""
    cur.execute("select id from cmi_sections where length(body) > 800 "
                "order by random() limit 1")
    row = cur.fetchone()
    if not row:
        return None
    cur.execute("update cmi_sections set body = left(body, 120) where id=%s", (row[0],))
    return f'section {row[0]}: body truncated to 120 chars'


def m_junk_name(cur, rnd):
    """THE "INFECTION" BUG: a prose word filed as a brand name."""
    cur.execute("select id, generic_name from medicines order by random() limit 1")
    mid, gen = cur.fetchone()
    junk = rnd.choice(['Infection', 'Wheezing', 'Certain Tumours', 'Available',
                       'The Small Intestine', 'Also Known'])
    cur.execute("""insert into medicine_names (medicine_id, name, kind)
                   values (%s,%s,'brand') on conflict do nothing""", (mid, junk))
    return f'"{junk}" inserted as a brand of {gen}'


def m_salt_name(cur, rnd):
    """A bare salt promoted to a medicine in its own right."""
    cur.execute("""insert into medicines (key, generic_name)
                   values ('hydrochloride','Hydrochloride')
                   on conflict (key) do nothing returning id""")
    row = cur.fetchone()
    if not row:
        cur.execute("select id from medicines where key='hydrochloride'")
        row = cur.fetchone()
    cur.execute("""insert into medicine_names (medicine_id, name, kind)
                   values (%s,'Hydrochloride','generic') on conflict do nothing""", (row[0],))
    return 'bare salt "Hydrochloride" promoted to a medicine'


def m_fictional_name(cur, rnd):
    """Matching gone loose: a medicine that does not exist starts resolving."""
    cur.execute("select id, generic_name from medicines order by random() limit 1")
    mid, gen = cur.fetchone()
    cur.execute("""insert into medicine_names (medicine_id, name, kind)
                   values (%s,'Testomol','brand') on conflict do nothing""", (mid,))
    return f'fictional "Testomol" now resolves to {gen}'


def m_orphan_answer(cur, rnd):
    """An answer whose source document no longer supports it."""
    cur.execute("select id from answers order by random() limit 1")
    row = cur.fetchone()
    if not row:
        return None
    cur.execute("update answers set source_url='https://example.invalid/gone.pdf' "
                "where id=%s", (row[0],))
    return f'answer {row[0]}: source_url points nowhere'


def m_wrong_form(cur, rnd):
    """
    THE FORMULATION BUG: a dose answer built from a leaflet for a different
    dose form — the inhaler's instructions served for the syrup.
    """
    cur.execute("""select a.id, m.generic_name, a.form_group
                   from answers a join medicines m on m.id=a.medicine_id
                   where a.intent='dose' and a.form_group not in ('unknown','multiple')
                   order by random() limit 1""")
    row = cur.fetchone()
    if not row:
        return None
    aid, gen, form = row
    cur.execute("""select a.body, a.source_url, a.form_group from answers a
                   where a.intent='dose' and a.form_group not in ('unknown','multiple')
                     and a.form_group <> %s order by random() limit 1""", (form,))
    other = cur.fetchone()
    if not other:
        return None
    cur.execute("update answers set body=%s, source_url=%s where id=%s",
                (other[0], other[1], aid))
    return f'{gen}: {form} dose answer replaced with a {other[2]} one'


# ─────────────────────────────────────────────────────────────────────────────
# Checks 14-19 were written after this file and had never been mutation-tested.
# Six checks that had never been shown capable of failing is the same blind spot
# that started this whole exercise, so each gets a mutation aimed at it.
# ─────────────────────────────────────────────────────────────────────────────

def m_retired_name(cur, rnd):
    """
    THE PROCYCLIDINE BUG: the medicine_id is right and the TEXT is wrong.
    Re-pointing an answer does not rewrite the prose the generator wrote from
    the old name, so the answer still opens "Available is used to treat...".
    """
    try:
        names = (json.load(open('identity_overrides.json', encoding='utf-8'))
                 .get('retired_names') or {}).get('names') or []
    except Exception:
        return None
    if not names:
        return None
    dead = rnd.choice(names)
    cur.execute("""select a.id, m.generic_name from answers a
                   join medicines m on m.id=a.medicine_id
                   where a.generated_by is not null
                     and a.generated_by <> 'raw-section'
                     and a.intent='used_for'
                   order by random() limit 1""")
    row = cur.fetchone()
    if not row:
        return None
    aid, gen = row
    cur.execute("""update answers set body = %s || ' is used to treat this '
                   || 'condition. ' || body where id=%s""", (dead, aid))
    return f'{gen}: answer now opens as "{dead} is used to treat..."'


def m_silent_gap(cur, rnd):
    """
    A medicine with a leaflet and nothing to say. Deletion is invisible to
    every check that only inspects rows that exist.
    """
    cur.execute("""select a.medicine_id, m.generic_name, count(*) from answers a
                   join medicines m on m.id=a.medicine_id
                   group by 1,2 having count(*) between 1 and 4
                   order by random() limit 1""")
    row = cur.fetchone()
    if not row:
        return None
    mid, gen, n = row
    cur.execute("delete from answers where medicine_id=%s", (mid,))
    return f'{gen}: all {n} answers deleted'


def m_dose_opens_on_overdose(cur, rnd):
    """
    The reader asked how much to take and the answer opens with what to do if
    they have taken too much.
    """
    cur.execute("""select a.id, m.generic_name from answers a
                   join medicines m on m.id=a.medicine_id
                   where a.intent='dose' and a.generated_by <> 'raw-section'
                   order by random() limit 1""")
    row = cur.fetchone()
    if not row:
        return None
    aid, gen = row
    cur.execute("""update answers set body =
                   'If you think you have taken too much, call the Poisons '
                   || 'Centre on 0800 POISON immediately, even if you feel well. '
                   || body where id=%s""", (aid,))
    return f'{gen}: dose answer now opens on overdose advice'


def m_mislabel_form(cur, rnd):
    """
    The label and the prose disagree: an answer that says "swallow the tablets"
    filed as an injection. m_wrong_form swaps the whole body; this changes only
    the label, which is the harder half to see.
    """
    cur.execute("""select a.id, m.generic_name, a.form_group from answers a
                   join medicines m on m.id=a.medicine_id
                   where a.intent='dose' and a.form_group='oral_solid'
                     and a.body ~* 'swallow|tablet|capsule'
                     -- the key is (medicine_id, intent, lang, form_group), so
                     -- relabelling into an occupied slot raises instead of
                     -- mutating, and the trial would die rather than report
                     and not exists (select 1 from answers b
                                     where b.medicine_id=a.medicine_id
                                       and b.intent=a.intent and b.lang=a.lang
                                       and b.form_group='injection')
                   order by random() limit 1""")
    row = cur.fetchone()
    if not row:
        return None
    aid, gen, form = row
    cur.execute("update answers set form_group='injection' where id=%s", (aid,))
    return f'{gen}: oral tablet answer relabelled as an injection'


def m_change_dose_number(cur, rnd):
    """
    THE EMICIZUMAB BUG, made on purpose: a figure in the answer that is not in
    the leaflet. Nothing but check 18 looks at arithmetic — a changed digit
    leaves word overlap, intent, form and provenance all untouched.
    """
    cur.execute("""select a.id, m.generic_name, a.body from answers a
                   join medicines m on m.id=a.medicine_id
                   where a.intent='dose' and a.generated_by <> 'raw-section'
                     and a.body ~ '\\m\\d+ ?mg\\M'
                   order by random() limit 1""")
    row = cur.fetchone()
    if not row:
        return None
    aid, gen, body = row
    m = re.search(r'\b(\d+) ?mg\b', body)
    if not m:
        return None
    # 7x, so the new figure is not a plausible rounding of the old one and is
    # very unlikely to appear anywhere in the leaflet by chance.
    new = f'{int(m.group(1)) * 7} mg'
    cur.execute("update answers set body=%s where id=%s",
                (body[:m.start()] + new + body[m.end():], aid))
    return f'{gen}: dose figure {m.group(0)} -> {new}'


def m_insert_claim(cur, rnd):
    """
    A clinical claim the leaflet does not make. The term is chosen per answer
    and only after confirming it appears nowhere in that leaflet, so a
    detection here is never luck.
    """
    terms = ['myoclonus', 'epistaxis', 'tinnitus', 'photophobia', 'priapism',
             'alopecia', 'hypokalaemia', 'paraesthesia']
    cur.execute("""select a.id, m.generic_name, coalesce(doc.alltext,'')
                   from answers a
                   join medicines m on m.id=a.medicine_id
                   join cmi_documents d on d.source_url=a.source_url
                   left join (select document_id, string_agg(body,' ') alltext
                              from cmi_sections group by 1) doc
                          on doc.document_id=d.id
                   where a.intent='side_effects'
                     and a.generated_by <> 'raw-section'
                   order by random() limit 1""")
    row = cur.fetchone()
    if not row:
        return None
    aid, gen, doc = row
    low = (doc or '').lower()
    free = [t for t in terms if t[:6] not in low]
    if not free:
        return None
    term = rnd.choice(free)
    cur.execute("""update answers set body = body ||
                   ' Tell your doctor if you notice ' || %s || '.'
                   where id=%s""", (term, aid))
    return f'{gen}: answer now claims {term}, which its leaflet never mentions'


MUTATIONS = [
    ('retired_name',    m_retired_name,    'answer speaks as a retired medicine'),
    ('silent_gap',      m_silent_gap,      'a medicine loses every answer it had'),
    ('dose_overdose',   m_dose_opens_on_overdose, 'dose answer opens on overdose'),
    ('mislabel_form',   m_mislabel_form,   'form label contradicts the prose'),
    ('change_number',   m_change_dose_number, 'a dose figure not in the leaflet'),
    ('insert_claim',    m_insert_claim,    'a clinical claim the leaflet never makes'),
    ('wrong_form',      m_wrong_form,      'dose answer built from another dose form'),
    ('swap_medicine',   m_swap_medicine,   'document filed under the wrong medicine (Galvus)'),
    ('swap_confusable', m_swap_confusable, 'document filed under a look-alike name'),
    ('prose_heading',   m_prose_heading,   'section heading is running prose (the 39% bug)'),
    ('cross_intent',    m_cross_intent,    'side-effect text served as a dose answer'),
    ('truncate_body',   m_truncate_section, 'section body silently truncated'),
    ('junk_name',       m_junk_name,       'prose word filed as a brand ("Infection")'),
    ('salt_name',       m_salt_name,       'bare salt promoted to a medicine'),
    ('fictional_name',  m_fictional_name,  'a medicine that does not exist resolves'),
    ('orphan_answer',   m_orphan_answer,   'answer cites a source that does not exist'),
]


# ─────────────────────────────────────────────────────────────────────────────

def run_suite(cur, raw, index):
    """Run exactly what CI runs, silently; return per-check problem counts."""
    checks, _ = vc.run_checks(cur, raw, index, out=lambda *a, **k: None)
    return {k: len(v) for k, v in checks.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--xlsx', required=True)
    ap.add_argument('--index', help='medsafe_index.json')
    ap.add_argument('--n', type=int, default=20,
                    help='trials per mutation class (default 20)')
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--min-detection', type=float, default=0.5)
    ap.add_argument('--only', help='run just these mutation classes '
                                   '(comma-separated)')
    args = ap.parse_args()

    rnd = random.Random(args.seed)
    df = pd.read_excel(args.xlsx)
    raw = dict(zip(df.Filename, df.Content))
    index = json.load(open(args.index, encoding='utf-8')) if args.index else None

    with psycopg.connect(args.dsn, autocommit=False) as conn:
        cur = conn.cursor()

        print('=== BASELINE (unmutated) ' + '=' * 37)
        base = run_suite(cur, raw, index)
        for k, v in base.items():
            print(f'  {k:<16} {v}')
        conn.rollback()

        print('\n=== MUTATION DETECTION ' + '=' * 39)
        print('  A mutation is DETECTED when at least one check reports more')
        print('  problems than the baseline did.\n')
        print(f'  {"mutation":<18}{"detected":>10}{"rate":>8}   caught by')
        print('  ' + '-' * 68)

        wanted = {s.strip() for s in args.only.split(',')} if args.only else None
        summary, examples = [], []
        for name, fn, desc in MUTATIONS:
            if wanted and name not in wanted:
                continue
            detected, skipped, by = 0, 0, {}
            for _ in range(args.n):
                cur.execute('savepoint m')
                try:
                    what = fn(cur, rnd)
                    if what is None:
                        skipped += 1
                        cur.execute('rollback to savepoint m')
                        continue
                    after = run_suite(cur, raw, index)
                    hit = [k for k in base if after[k] > base[k]]
                    if hit:
                        detected += 1
                        for k in hit:
                            by[k] = by.get(k, 0) + 1
                    elif len(examples) < 12:
                        examples.append((name, what))
                finally:
                    cur.execute('rollback to savepoint m')
            trials = args.n - skipped
            rate = detected / trials if trials else 0.0
            summary.append((name, desc, detected, trials, rate))
            caught = ', '.join(f'{k}({v})' for k, v in sorted(by.items())) or '—'
            flag = '' if rate >= args.min_detection else '  <-- WEAK'
            print(f'  {name:<18}{detected:>4}/{trials:<5}{rate:>7.0%}   {caught}{flag}')

        conn.rollback()

    if examples:
        print('\n=== MISSED — these breakages passed every check ' + '=' * 15)
        for name, what in examples:
            print(f'  [{name}] {what}')

    weak = [s for s in summary if s[4] < args.min_detection]
    print('\n' + '=' * 72)
    if weak:
        print('  BLIND SPOTS — the suite cannot reliably see these:\n')
        for name, desc, d, t, r in weak:
            print(f'    {name:<18} {r:>4.0%}   {desc}')
        print('\n  Each is a check worth writing before trusting a green run.')
        sys.exit(1)
    print('  Every mutation class is detected above the threshold.')


if __name__ == '__main__':
    main()
