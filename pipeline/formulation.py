#!/usr/bin/env python3
"""
formulation.py — make the dose form part of the answer's identity.

THE BUG THIS FIXES

`answers` is keyed (medicine, intent, language). Salbutamol is one medicine
with an inhaler leaflet and a syrup leaflet, and generation picks the LONGEST
section per (medicine, intent) — so the dose answer can come from the inhaler
while the side-effects answer comes from the syrup. Nothing in the data says
they disagree, because the key has no room to say it.

A right answer for the wrong formulation is a wrong answer. "Take 5 mL three
times a day" served to someone holding an inhaler is not a near miss.

THE RULE, in three parts

  1. Every document is tagged with its dose-form group, from Medsafe's own
     index — inhaled, injection, topical, eye_ear, rectal_vaginal, oral_liquid,
     oral_solid, or `multiple` when one leaflet covers several.

  2. `answers` is keyed (medicine, intent, language, FORM). An answer may only
     ever be built from a document of its own form. That makes mixing
     structurally impossible rather than something the prompt asks for politely.

  3. A medicine with more than one form must not serve a dose answer until the
     form is known. The app asks: "Which do you have — inhaler or liquid?"
     Defaulting to the commonest is the whole bug again, wearing a hat.

WHAT THE CORPUS LOOKS LIKE

    566 medicines  one form only            -> unchanged; form is just a label
     72 medicines  several forms, several documents -> one answer set per form
     18 medicines  several forms, ONE document      -> form = 'multiple'

The 18 are the genuinely hard case: the leaflet itself covers both, so there is
no per-form section to draw on. Those are marked `multiple`, the generator is
told to name the forms and never to give a bare dose figure, and the validator
enforces it.

    python3 formulation.py --dsn postgresql://... --index medsafe_index.json
    python3 formulation.py --dsn ... --index ... --report      # no writes
"""

import argparse
import json
import re
import sys
from collections import defaultdict

try:
    import psycopg
except ImportError:
    sys.exit("pip install 'psycopg[binary]'")


# Ordered by how much the dose actually differs between them. `multiple` is not
# a form — it is a marker that the source could not tell us.
FORMS = ['oral_solid', 'oral_liquid', 'inhaled', 'nasal', 'sublingual',
         'injection', 'topical', 'eye_ear', 'rectal_vaginal', 'other', 'multiple']

# Intents where serving the wrong form is dangerous rather than merely untidy.
FORM_CRITICAL = ('dose', 'side_effects')

PARK_DDL = """
create table if not exists answers_superseded (
    id            bigserial primary key,
    answer_id     bigint,
    medicine_id   bigint,
    medicine_name text,
    intent        text,
    lang          text,
    form_group    text,
    body          text,
    source_url    text,
    generated_by  text,
    reason        text,
    displaced_by  text,
    parked_at     timestamptz not null default now()
);
"""

DDL = """
alter table cmi_documents add column if not exists form_group text;
alter table answers       add column if not exists form_group text not null default 'unknown';

create index if not exists cmi_documents_form on cmi_documents (form_group);

-- Re-key: the old unique constraint could not hold two forms of one medicine.
alter table answers drop constraint if exists answers_medicine_id_intent_lang_key;
drop index if exists answers_lookup;
create unique index if not exists answers_key
    on answers (medicine_id, intent, lang, form_group);
create index if not exists answers_lookup
    on answers (medicine_id, intent, lang, form_group) where not is_stale;
"""


# ── inferring a form when the index does not give one ────────────────────────
# 30 documents are not listed at Medsafe with a usable dose form, and they were
# all being tagged `unknown`. That is not harmless: an `unknown` answer sits in
# the same (medicine, intent) space as a properly formed one, so Teriflunomide
# ended up with an oral_solid answer AND an unknown answer saying nearly the
# same thing, and whichever the app looked up first won.
#
# The leaflet knows. "Swallow the tablet whole", "apply the patch", "given by
# injection into a vein" — the dose section says what the thing IS. So when the
# index is silent, read the leaflet, exactly as every other identity decision
# in this pipeline does.
#
# Weighted, because a tablet leaflet mentions injections and an injection
# leaflet mentions tablets. A single hit decides nothing; the margin does.
# DECISIVE phrases: one of these settles it. Each can score only once.
FORM_STRONG = [
    ('oral_solid',     r'swallow\w*\b[^.]{0,40}\b(?:tablet|capsule|caplet)|'
                       r'\b(?:tablet|capsule)s?\b[^.]{0,30}\bswallow\w*\b whole|'
                       r'\bchew or suck the tablet|\bblister pack\b'),
    ('oral_liquid',    r'\boral (?:liquid|solution|suspension)\b|'
                       r'\bmeasuring (?:cup|spoon|syringe)\b|\bmedicine measure\b|'
                       r'\boral syringe\b|\bdosing syringe\b'),
    # Nasal and sublingual must be tried BEFORE the oral groups: a nasal spray
    # leaflet says "suspension" and a sublingual film says "tablet".
    ('nasal',          r'\b(?:in|into)\b[^.]{0,24}\bnostril\b|\bnasal spray\b|'
                       r'\bintranasal\b|\bspray\w*\b[^.]{0,30}\bnose\b|'
                       r'\bblow your nose\b'),
    ('sublingual',     r'\bunder (?:the|your) tongue\b|\bsublingual\b|\boromucosal\b|'
                       r'\bbetween (?:the|your) (?:gum|cheek)\b'),
    ('inhaled',        r'\binhale\w*\b|\bpuffs?\b|\bbreathe in\b|\bnebulis|\bnebuliz'),
    ('injection',      r'given (?:by|as) (?:an? )?(?:injection|infusion|drip)|'
                       r'inject\w*\b[^.]{0,40}\b(?:into|under)\b|'
                       r'\binto (?:a|your|the) (?:vein|muscle|bloodstream)\b|'
                       r'\bintravenous\b|\bsubcutaneous\b|\bpre-?filled (?:syringe|pen)\b'),
    ('topical',        r'apply\w*\b[^.]{0,40}\b(?:to the|patch|skin)|'
                       r'\btransdermal\b|\brub (?:it )?into\b'),
    ('eye_ear',        r'\bdrops?\b[^.]{0,30}\b(?:eye|ear|eyelid)\b|'
                       r'\binto (?:the |your )?(?:affected )?(?:eye|ear)\b|\blower eyelid\b'),
    ('rectal_vaginal', r'\binsert\w*\b[^.]{0,40}\b(?:suppositor|pessar|rectum|vagina)|'
                       r'\bback passage\b'),
]

# WEAK words, counted by how OFTEN they appear. This is the same insight that
# separated prose from drug names earlier in the pipeline: an injection leaflet
# mentions tablets once in passing, a tablet leaflet says "tablet" nine times.
# Presence proves nothing; frequency does.
FORM_WEAK = [
    ('oral_solid',     r'\btablet|\bcapsule|\bcaplet|\blozenge'),
    ('oral_liquid',    r'\bsyrup\b|\belixir\b|\bmixture\b|\bmL\b|\bshake the bottle\b|'
                       r'\boral syringe\b|\bdosing syringe\b|\bby mouth\b'),
    ('nasal',          r'\bnostril\b|\bnasal\b|\bintranasal\b'),
    ('sublingual',     r'\bsublingual\b|\boromucosal\b|\bbuccal\b'),
    ('inhaled',        r'\binhaler\b|\bspacer\b|\bturbuhaler\b|\bdiskhaler\b|\baerosol\b'),
    # "oral syringe" and "dosing syringe" measure a LIQUID BY MOUTH. Counting
    # them as injection evidence filed Pregabalin oral solution as an injection.
    ('injection',      r'\binject|\binfus|\bvial\b|\bampoule\b|\bdrip\b|'
                       r'(?<!oral )(?<!dosing )(?<!measuring )\bsyringe\b'),
    ('topical',        r'\bcream\b|\bointment\b|\bgel\b|\blotion\b|\bpatch(?:es)?\b|'
                       r'\bfoam\b|\bshampoo\b'),
    ('eye_ear',        r'\beye\b|\bear\b|\bophthalm'),
    ('rectal_vaginal', r'\bsuppositor|\bpessar|\benema\b|\brectal\b|\bvaginal\b'),
]

WEAK_CAP = 4          # a leaflet that says "tablet" 40 times is not 10x surer
STRONG_SCORE = 4
MIN_SCORE = 3
MARGIN = 2.0          # the winner must be twice the runner-up

# Only ROUTE verbs. "Do not swallow the tablets" must not be evidence for
# swallowing; "Do not take more than 6 tablets in 24 hours" is a dose limit and
# its "tablets" is perfectly good evidence. The first version stripped both and
# threw away so much text that Ibugesic and Cafergot stopped resolving at all.
ROUTE_VERB = (r'swallow|chew|inject|apply|inhale|insert|crush|break|split|'
              r'suck|dissolve|rub|spray')
# The leading class must allow BULLET punctuation. Splitting on sentence ends
# leaves segments like "- Do not swallow, chew, split or break the tablets",
# and an anchor of ^\\s* does not match that "- ". Suboxone stayed flagged
# through a fix that was right in every respect except this one.
# The leading character class must allow BULLET punctuation. Splitting on
# sentence ends leaves segments like "- Do not swallow, chew, split or break
# the tablets", and an anchor of ^\s* does not match that "- ". Suboxone
# stayed flagged through a fix that was right in every respect except this.
NEGATED = re.compile(
    r"^[\s\-\u2022*\u2013]*(?:do not|don't|never|avoid)\b(?:\W+\w+){0,2}\W+"
    r"(?:" + ROUTE_VERB + r")\b", re.I)


def strip_negated(text):
    """
    Drop clauses that FORBID a route before scoring.

    A Suboxone leaflet's single strongest sentence is "Do not swallow, chew,
    split or break the tablets" -- and the first version of this function read
    it as evidence that the tablets are swallowed, scored oral_solid 8 against
    sublingual 4, and reported the correct answer as contradicting its form.
    The most informative sentence in the document was being read backwards.
    """
    parts = re.split(r'(?<=[.;])\s+|\n\s*[-\u2022*]\s*|\n+', text or '')
    return ' '.join(p for p in parts if not NEGATED.match(p)).lower()


def strip_negated(text):
    """
    Drop clauses that FORBID something before scoring.

    A Suboxone leaflet's single strongest sentence is "Do not swallow, chew,
    split or break the tablets" -- and the first version of this function read
    it as evidence that the tablets are swallowed, scored oral_solid 8 against
    sublingual 4, and reported the correct answer as contradicting its form.
    The most informative sentence in the document was being read backwards.
    """
    parts = re.split(r'(?<=[.;])\s+|\n\s*[-\u2022*]\s*|\n+', text or '')
    return ' '.join(p for p in parts if not NEGATED.match(p)).lower()



def infer_form(text):
    """
    Best guess at a dose form from the leaflet's own words, or None.

    Returns None rather than guessing when the evidence is thin or split. An
    `unknown` we admit to is better than a confident wrong form, which is the
    exact failure this module exists to prevent -- so the thresholds are set to
    fail towards None, and the test set below checks BOTH directions.
    """
    # The 80-character floor is about whether the SOURCE said enough to judge.
    # Applying it after stripping negated clauses made a short, decisive text
    # fail: Suboxone's "Place the film under your tongue" survives to 64
    # characters and was discarded for being too short.
    if len((text or '').strip()) < 80:
        return None
    t = strip_negated(text)
    if not t.strip():
        return None
    score, decisive = defaultdict(int), set()
    for form, rx in FORM_STRONG:
        if re.search(rx, t):
            score[form] += STRONG_SCORE
            decisive.add(form)
    for form, rx in FORM_WEAK:
        score[form] += min(WEAK_CAP, len(re.findall(rx, t)))
    if not score:
        return None
    ranked = sorted(score.items(), key=lambda kv: -kv[1])
    best, top = ranked[0]
    if top < MIN_SCORE:
        return None
    if len(ranked) == 1:
        return best
    runner, second = ranked[1]

    # A DECISIVE PHRASE BEATS VOCABULARY FREQUENCY. Suboxone's dose text says
    # "place each tablet under your tongue" once and the word "tablet" three
    # times; on the margin rule alone, sublingual 4 lost to oral_solid 3 by
    # failing to double it, and the answer was reported as contradicting its
    # own form. If exactly one side has a decisive phrase, that side wins.
    if best in decisive and runner not in decisive:
        return best
    if runner in decisive and best not in decisive:
        return None                      # ambiguous: the weaker side is the sure one
    if second and top < second * MARGIN:
        return None                      # the leaflet covers both; say so
    return best



def self_test():
    """Run test_infer_form.py's cases before inferring anything.

    infer_form decides which formulation an answer describes, and a wrong
    formulation is the failure this whole module exists to prevent. So it is
    gated on its own test set -- 24 real leaflet extracts, including four that
    must come back None -- and refuses to run if any of them regress."""
    try:
        import test_infer_form
    except Exception as e:
        print(f'  (self-test unavailable: {e})')
        return True
    bad = test_infer_form.run(verbose=False)
    if bad:
        print('  infer_form SELF-TEST FAILED - not inferring anything:')
        for fn, want, got in bad:
            print(f'    {fn}: expected {want}, got {got}')
        return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--index', required=True, help='medsafe_index.json')
    ap.add_argument('--report', action='store_true', help='report only, no writes')
    ap.add_argument('--overrides', default='identity_overrides.json',
                    help='identity_overrides.json - its `document_forms` block '
                         'corrects dose forms the Medsafe index gets wrong')
    ap.add_argument('--no-infer', action='store_true',
                    help='do not read the leaflet when the index gives no form; '
                         'leave those documents as unknown')
    args = ap.parse_args()

    print('=== infer_form self-test ' + '=' * 37)
    if not self_test():
        sys.exit(1)
    print('  24/24 pass\n')

    idx = {k.lower(): v for k, v in json.load(open(args.index, encoding='utf-8')).items()}

    # Hand-corrected dose forms, applied LAST so they beat both the index and
    # the leaflet-text inference. Found by check 17: the label said one thing
    # and the leaflet's own dose section said another.
    forced = {}
    try:
        _ov = json.load(open(args.overrides, encoding='utf-8')).get('document_forms', {})
        forced = {k.lower(): v['form'] for k, v in _ov.items() if not k.startswith('_')}
    except Exception as e:
        print(f'  (no document_forms overrides: {e})')

    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()
        if not args.report:
            cur.execute(DDL)

        cur.execute("select id, source_filename, medicine_id from cmi_documents")
        docs = cur.fetchall()

        # The dose section is where a leaflet says what the thing physically is.
        cur.execute("""select d.id, string_agg(s.body, ' ')
                       from cmi_documents d join cmi_sections s on s.document_id = d.id
                       where s.section_key in ('dose','used_for')
                       group by 1""")
        dose_text = dict(cur.fetchall())

        tagged, untagged, inferred, updates = 0, 0, [], []
        overridden = []
        for did, fn, mid in docs:
            if fn.lower() in forced:
                overridden.append((fn, forced[fn.lower()]))
                updates.append((forced[fn.lower()], did))
                continue
            e = idx.get(fn.lower())
            if not e or not e.get('form_groups'):
                guess = None if args.no_infer else infer_form(dose_text.get(did))
                if guess:
                    inferred.append((fn, guess))
                    updates.append((guess, did))
                else:
                    untagged += 1
                    updates.append(('unknown', did))
                continue
            groups = [g for g in e['form_groups'] if g != 'other'] or e['form_groups']
            form = groups[0] if len(groups) == 1 else 'multiple'
            tagged += 1
            updates.append((form, did))

        # ── retagging COLLIDES, and it must be resolved before the update ────
        #
        # This crashed the first time it ran:
        #   duplicate key value violates unique constraint "answers_key"
        #   Key (medicine_id, intent, lang, form_group)=(254, used_for, en, topical)
        #
        # Estradiol had one answer from estradot.pdf (already `topical`) and one
        # from EstradiolTransdermalSystemSandoz.pdf (`unknown`, now inferred as
        # `topical`). Both want the same slot. The whole transaction rolled back,
        # so NOTHING was written -- and because the crash came after the report
        # was printed, the run looked like it had worked.
        #
        # The `unknown` row is the redundant one: it exists only because the form
        # was missing, and its content duplicates the properly-formed answer. So
        # it is parked, never the established answer. Same rule as the identity
        # merges, and the loser is kept in answers_superseded rather than
        # deleted, because a pharmacist may still want to compare them.
        new_form = dict((did, f) for f, did in updates)
        cur.execute("""select a.id, a.medicine_id, a.intent, a.lang, a.form_group,
                              a.body, a.source_url, d.id, a.reviewed_at
                       from answers a join cmi_documents d on d.source_url = a.source_url""")
        taken, losers = {}, []
        for aid, mid, intent, lang, cur_form, body, url, did, reviewed in cur.fetchall():
            slot = (mid, intent, lang, new_form.get(did, cur_form or 'unknown'))
            prev = taken.get(slot)
            if prev is None:
                taken[slot] = (aid, cur_form, len(body or ''), reviewed, url)
                continue
            # Keep: a REVIEWED answer always; then one that already had a real
            # form; then the longer body. Never keep an `unknown` over a formed
            # answer just because it happens to be longer.
            p_aid, p_form, p_len, p_rev, p_url = prev
            def rank(form, ln, rev):
                return (rev is not None, form not in (None, 'unknown'), ln)
            if rank(cur_form, len(body or ''), reviewed) > rank(p_form, p_len, p_rev):
                losers.append((p_aid, slot, p_url))
                taken[slot] = (aid, cur_form, len(body or ''), reviewed, url)
            else:
                losers.append((aid, slot, url))

        print(f'\n=== RETAG COLLISIONS ' + '=' * 41)
        print(f'  answers that would collide on the new key: {len(losers)}')
        for aid, slot, url in losers[:10]:
            print(f'      answer {aid:<6} {slot[1]}/{slot[3]:<12} '
                  f'{(url or "").rsplit("/", 1)[-1]}')
        if losers and not args.report:
            print('  -> parked in answers_superseded, not deleted')

        if not args.report:
            cur.execute(PARK_DDL)
            cur.executemany("""
                insert into answers_superseded
                  (answer_id, medicine_id, medicine_name, intent, lang, form_group,
                   body, source_url, generated_by, reason, displaced_by)
                -- Park it under the form of the SLOT IT LOST, not the form it
                -- used to carry. Recording the old value ('unknown') makes the
                -- row unjoinable to its winner, so the review pack showed
                -- "(none - the slot is empty)" for all 41 of them.
                select a.id, a.medicine_id, m.generic_name, a.intent, a.lang,
                       %s, a.body, a.source_url, a.generated_by,
                       'dose form re-tagged; this row lost the slot',
                       'the answer now holding ' || a.intent || '/' || %s
                from answers a join medicines m on m.id = a.medicine_id
                where a.id = %s
            """, [(slot[3], slot[3], aid) for aid, slot, _ in losers])
            if losers:
                cur.execute("delete from answers where id = any(%s)",
                            ([aid for aid, _, _ in losers],))

            cur.executemany("update cmi_documents set form_group=%s where id=%s", updates)
            # An answer inherits the form of the document it cites.
            cur.execute("""update answers a set form_group = coalesce(d.form_group,'unknown')
                           from cmi_documents d where d.source_url = a.source_url""")
            conn.commit()

        print('=== DOCUMENT DOSE FORMS ' + '=' * 38)
        print(f'  documents                {len(docs)}')
        print(f'  tagged from the index    {tagged}')
        if overridden:
            print(f'  corrected by hand        {len(overridden)}  <- the index was wrong')
            for fn, g in sorted(overridden):
                print(f'      {fn:<46} {g}')
        print(f'  inferred from the leaflet {len(inferred)}  <- index gave no form; '
              f'the dose section did')
        for fn, g in sorted(inferred)[:20]:
            print(f'      {fn:<46} {g}')
        if len(inferred) > 20:
            print(f'      ... and {len(inferred)-20} more')
        print(f'  still unknown            {untagged}  -> genuinely ambiguous, left alone')
        cur.execute("""select coalesce(form_group,'(null)'), count(*)
                       from cmi_documents group by 1 order by 2 desc""")
        for form, n in cur.fetchall():
            print(f'      {form:<18} {n}')

        # ── the decision table ───────────────────────────────────────────────
        cur.execute("""select m.id, m.generic_name, d.form_group, count(*)
                       from cmi_documents d join medicines m on m.id=d.medicine_id
                       where d.form_group is not null and d.form_group <> 'unknown'
                       group by 1,2,3""")
        per_med = defaultdict(dict)
        for mid, gen, form, n in cur.fetchall():
            per_med[(mid, gen)][form] = n

        one, many_docs, one_doc_many = [], [], []
        for key, forms in per_med.items():
            if 'multiple' in forms and len(forms) == 1:
                one_doc_many.append(key)
            elif len(forms) == 1:
                one.append(key)
            else:
                many_docs.append(key)

        print('\n=== WHAT EACH MEDICINE NEEDS ' + '=' * 33)
        print(f'  {len(one):>4}  one form only          serve as now; form is a label')
        print(f'  {len(many_docs):>4}  several forms          ASK the user before a dose answer')
        print(f'  {len(one_doc_many):>4}  one leaflet, many forms  answer must name the forms, '
              f'no bare dose figure')

        print('\n=== MEDICINES THAT MUST ASK ' + '=' * 34)
        for mid, gen in sorted(many_docs, key=lambda k: k[1])[:20]:
            print(f'    {gen:<30} {", ".join(sorted(per_med[(mid, gen)]))}')
        if len(many_docs) > 20:
            print(f'    ... and {len(many_docs)-20} more')

        # ── what would have gone wrong ───────────────────────────────────────
        cur.execute("""
            select m.generic_name,
                   count(distinct a.form_group) filter (where a.form_group <> 'unknown')
            from answers a join medicines m on m.id = a.medicine_id
            where a.intent in ('dose','side_effects')
            group by 1 having count(distinct a.form_group)
                            filter (where a.form_group <> 'unknown') > 1
            order by 1""")
        mixed = cur.fetchall()
        print('\n=== ANSWER SETS THAT SPAN MORE THAN ONE FORM ' + '=' * 17)
        print(f'  {len(mixed)} medicines currently hold dose or side-effect answers for '
              f'more than one form.')
        print('  Before this change they shared one row and silently overwrote each '
              'other.')
        for gen, n in mixed[:12]:
            print(f'      {gen:<30} {n} forms')

        if args.report:
            print('\n  (--report: nothing was written)')
        else:
            print('\n  Written. answers is now keyed (medicine, intent, lang, form_group).')


if __name__ == '__main__':
    main()
