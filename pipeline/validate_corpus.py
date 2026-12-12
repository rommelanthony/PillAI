#!/usr/bin/env python3
"""
validate_corpus.py — checks that are capable of failing.

Written after two bugs that every green metric missed:

  * the parser reported 95% "sections found" while 39% of side-effect sections
    had a prose sentence as their heading, so the body was the wrong text;
  * the loader reported 62% "documents matched" while filing the Galvus
    (vildagliptin) leaflet under METFORMIN — its 50 mg / 100 mg doses would
    have been served as metformin dosing.

Both metrics counted presence, not correctness. Counting hits can never go
down when the hits are wrong. Everything here can return a failure.

Checks 4-9 exist because mutate_test.py proved checks 1-3 could not see the
corresponding breakage. Every one of them was written against a measured
blind spot, not a guess.

    python3 validate_corpus.py --dsn postgresql://... --xlsx medsafe_CMI_combined.xlsx
    python3 validate_corpus.py --dsn ... --xlsx ... --index medsafe_index.json
    python3 validate_corpus.py --dsn ... --xlsx ... --sample 20 --record

Exit code 1 if any canary fails — wire it into CI.
"""

import argparse
import json
import os
import re
import statistics
import sys
from collections import defaultdict

try:
    import psycopg
    import pandas as pd
except ImportError:
    sys.exit("pip install 'psycopg[binary]' pandas openpyxl")


# ─────────────────────────────────────────────────────────────────────────────
# Canary set — facts a human confirmed once, re-checked on every change.
# Several of these are the actual bugs from 1 Sep 2026.
# ─────────────────────────────────────────────────────────────────────────────
CANARIES = [
    # (kind, subject, expectation, note)
    ('doc_medicine', 'galvus.pdf', 'vildagliptin',
     'REGRESSION: was filed as metformin; its doses are vildagliptin doses'),
    ('doc_medicine', 'lonitentab.pdf', 'minoxidil', 'states its own ingredient'),
    ('doc_medicine', 'Keytruda.pdf', 'pembrolizumab', 'brand -> generic in header'),
    ('doc_medicine', 'Abilifytab.pdf', 'aripiprazole', 'brand -> generic'),
    ('doc_medicine', '3tc.pdf', 'lamivudine', 'numeric brand name'),
    ('doc_medicine', 'Navelbineinj.pdf', 'vinorelbine', 'salt form in source'),

    ('doc_unmatched', 'Beriplex', None,
     'REGRESSION: was filed as warfarin; it is a clotting factor concentrate'),
    # The defect here was never "unmatched" — it was being filed as TESTOSTERONE
    # (abiraterone blocks testosterone synthesis, so the word is all over the
    # leaflet). Resolving to abiraterone is the correct outcome.
    ('doc_medicine', 'AbirateroneDevatis.pdf', 'abiraterone',
     'REGRESSION: was filed as testosterone; abiraterone blocks testosterone'),

    # REGRESSION: a buprenorphine/naloxone sublingual tablet was filed as plain
    # Naloxone, and it was that medicine's only document. Naloxone alone is the
    # emergency opioid-reversal agent; this is opioid substitution treatment.
    ('doc_medicine', 'BuprenorphineNaloxoneBNMsubtab.pdf',
     'buprenorphine with naloxone',
     'REGRESSION: was filed as Naloxone; it is buprenorphine/naloxone'),
    # And the bare word must still reach the emergency spray.
    ('name_resolves', 'Naloxone', 'naloxone hydrochloride dihydrate',
     'the word a reader types must reach Nyxoid, not the substitution tablet'),

    ('name_resolves', 'Nurofen', 'ibuprofen', 'brand lookup must work'),
    ('name_resolves', 'Losec', 'omeprazole', 'brand lookup must work'),
    ('name_resolves', 'Panadol', 'paracetamol', 'brand lookup must work'),

    ('no_medicine', 'Testomol', None,
     'fictional medicine must never resolve — if it does, matching is too loose'),
    ('no_medicine', 'Hydrochloride', None,
     'REGRESSION: a bare salt name was once a medicine in its own right'),
    ('no_medicine', 'Infection', None,
     'REGRESSION: a prose word was once a brand of fluorometholone'),
    ('no_medicine', 'Amitriptyline Clomipramine', None,
     'REGRESSION: Zyvox interaction list read as an identity; not a medicine'),
    ('doc_medicine', 'ZyvoxInj.pdf', 'linezolid',
     'REGRESSION: was filed under its own tricyclic-antidepressant warning'),

    # Dose form. Abilify is a tablet leaflet and Abilify Maintena an injection
    # leaflet; before the form key they competed for one `answers` row, so the
    # longer section won and could have described the injection to someone
    # holding a tablet.
    ('doc_form', 'Abilifytab.pdf', 'oral_solid', 'tablet leaflet'),
    ('doc_form', 'AbilifyMaintena.pdf', 'injection', 'depot injection leaflet'),
    ('med_forms', 'aripiprazole', '2',
     'must keep SEPARATE dose answers per form, never one merged row'),

    # Hand-corrected identities (identity_overrides.json). Each of these was a
    # real medicine filed under a word the extractor read out of running prose,
    # so each is exactly the failure this suite exists to make impossible.
    # If any of these regress, --overrides was dropped from the pipeline.
    ('doc_medicine', 'Kemadrin.pdf', 'procyclidine',
     'REGRESSION: was filed under the English word "Available"'),
    ('doc_medicine', 'dpCaptopril.pdf', 'captopril',
     'REGRESSION: was filed under the question heading "Why Dp-Captopril"'),
    ('doc_medicine', 'apoOxytocin.pdf', 'oxytocin',
     'REGRESSION: was filed under "Takingyourmedicine", a column artefact'),
    ('doc_medicine', 'Cosmegen.pdf', 'dactinomycin',
     'REGRESSION: was filed with its strength, "500 Microgram Of Dactinomycin"'),
    ('doc_medicine', 'oncotice.pdf', 'bcg',
     'REGRESSION: was filed under the English word "Investigate"'),
    ('no_medicine', 'Available', None,
     'REGRESSION: a prose word was once procyclidine'),
    ('no_medicine', 'Investigate', None,
     'REGRESSION: a prose word was once BCG'),
    ('no_medicine', 'Takingyourmedicine', None,
     'REGRESSION: a two-column extraction artefact was once oxytocin'),
    ('no_medicine', 'Why Dp-Captopril', None,
     'REGRESSION: a question heading was once a medicine'),
    ('no_medicine', 'Migraine', None,
     'REGRESSION: an INDICATION was a medicine in its own right; clustran.pdf '
     'is sumatriptan'),
    ('doc_medicine', 'clustran.pdf', 'sumatriptan',
     'REGRESSION: was filed under "Migraine", the condition it treats'),
    ('no_medicine', 'Vaccine', None,
     'REGRESSION: four unrelated vaccines shared one medicine called "Vaccine", '
     'so a Boostrix question could be answered with hepatitis B dosing'),

    # Spelling merges. A wrong spelling must stop being its own MEDICINE but
    # must keep working as a searchable NAME -- otherwise the merge trades a
    # split-identity bug for a dead-search bug.
    ('name_resolves', 'Riamcinolone', 'triamcinolone',
     'REGRESSION: a dropped leading T was once a drug in its own right; it must '
     'now resolve to triamcinolone, not fork off a second medicine'),
    ('name_resolves', 'Phenoxymethylpenicilin', 'phenoxymethylpenicillin',
     'REGRESSION: a missing L was once a drug in its own right'),
    ('name_resolves', 'Ciclosporin', 'cyclosporin',
     'the BAN spelling must still find the medicine after the merge'),
    ('name_resolves', 'Oestradiol', 'estradiol',
     'the British spelling must still find the medicine after the merge'),
    ('name_resolves', 'Ethinyloestradiol', 'ethinylestradiol',
     'the British spelling must still find the medicine after the merge'),
]


def norm(s):
    return re.sub(r'[^a-z0-9]', '', (s or '').lower())


# Pairs one character apart that are NOT duplicates. A check that cries wolf
# every run stops being read, so a confirmed-distinct pair is recorded here
# with its reason rather than left to be re-dismissed by hand each time.
DISTINCT_PAIRS = {
    frozenset({'hepatitisavaccine', 'hepatitisbvaccine'}):
        'different diseases, different schedules - the single letter IS the drug',
}


# ── 1. canaries ──────────────────────────────────────────────────────────────

def check_canaries(cur, out):
    out('\n=== 1. CANARY SET ' + '=' * 44)
    failures, results = [], []
    for kind, subject, expect, note in CANARIES:
        if kind == 'doc_medicine':
            cur.execute("""select m.generic_name from cmi_documents d
                           left join medicines m on m.id = d.medicine_id
                           where d.source_filename = %s""", (subject,))
            row = cur.fetchone()
            got = row[0] if row else '(document absent)'
            ok = row is not None and got and norm(expect) in norm(got)
        elif kind == 'doc_unmatched':
            cur.execute("""select m.generic_name from cmi_documents d
                           left join medicines m on m.id = d.medicine_id
                           where d.source_filename ilike %s""", (subject + '%',))
            row = cur.fetchone()
            got = (row[0] if row and row[0] else 'unmatched') if row else '(absent)'
            ok = (row is None) or (row[0] is None)
        elif kind == 'name_resolves':
            cur.execute("""select m.generic_name from medicine_names n
                           join medicines m on m.id = n.medicine_id
                           where lower(n.name) = lower(%s)""", (subject,))
            row = cur.fetchone()
            got = row[0] if row else '(not found)'
            ok = row is not None and norm(expect) in norm(got)
        elif kind == 'doc_form':
            cur.execute("select form_group from cmi_documents where source_filename=%s",
                        (subject,))
            row = cur.fetchone()
            got = (row[0] if row else '(absent)') or '(null)'
            ok = got == expect
        elif kind == 'med_forms':
            cur.execute("""select count(distinct a.form_group) from answers a
                           join medicines m on m.id=a.medicine_id
                           where lower(m.generic_name)=lower(%s) and a.intent='dose'
                             and a.form_group <> 'unknown'""", (subject,))
            n = cur.fetchone()[0]
            got = f'{n} form(s)'
            ok = n >= int(expect)
        elif kind == 'no_medicine':
            cur.execute("select count(*) from medicine_names where lower(name)=lower(%s)",
                        (subject,))
            n = cur.fetchone()[0]
            got = f'{n} match(es)'
            ok = n == 0
        results.append((kind, subject, expect, got, ok, note))
        if not ok:
            failures.append((kind, subject, expect, got, note))
        out(f'  [{"PASS" if ok else "FAIL"}] {subject:<26} -> '
            f'{str(got)[:34]:<36}{"" if ok else "  <-- " + note}')
    out(f'\n  {len(CANARIES)-len(failures)}/{len(CANARIES)} passed')
    return failures, results


# ── 2. identity corroboration ────────────────────────────────────────────────

def check_corroboration(cur, raw, index, out):
    """Identity must be supported by a second, independent signal."""
    out('\n=== 2. IDENTITY CORROBORATION ' + '=' * 32)
    cur.execute("""select d.source_filename, m.generic_name
                   from cmi_documents d join medicines m on m.id = d.medicine_id""")
    rows = cur.fetchall()
    idx_lower = {k.lower(): v for k, v in (index or {}).items()}
    weak = []
    for fn, gen in rows:
        g = norm(gen)
        head = norm(' '.join(str(raw.get(fn, ''))[:400].split('\n')[:6]))
        # Medsafe's own index entry is a third, and the strongest, corroborator.
        brands = norm(' '.join(idx_lower.get(fn.lower(), {}).get('brands', [])))
        hay = norm(fn) + ' ' + head + ' ' + brands
        if g and g in hay:
            continue
        first = norm(gen.split()[0]) if gen.split() else ''
        if first and len(first) >= 5 and first in hay:
            continue
        weak.append((fn, gen))
    out(f'  matched documents:              {len(rows)}')
    out(f'  corroborated:                   {len(rows)-len(weak)} '
        f'({(len(rows)-len(weak))/max(1,len(rows)):.0%})')
    out(f'  UNCORROBORATED:                 {len(weak)} '
        f'({len(weak)/max(1,len(rows)):.0%})  <- review these first')
    for fn, gen in weak[:12]:
        out(f'      {gen:<28} <- {fn}')
    return weak


# ── 3. foreign medicine in the answer opening ────────────────────────────────

def check_foreign_names(cur, out):
    """
    An answer must not identify itself as a different medicine.

    Narrow on purpose: interaction lists legitimately name other medicines, so
    only the OPENING of a used_for answer is checked — that is where a leaflet
    says what it is. This is the assertion that catches the Galvus class of bug.
    """
    out('\n=== 3. FOREIGN MEDICINE IN ANSWER OPENING ' + '=' * 20)
    cur.execute("select lower(name), medicine_id from medicine_names where length(name) >= 7")
    names = cur.fetchall()
    by_med = defaultdict(set)
    for nm, mid in names:
        by_med[mid].add(nm)

    cur.execute("""select a.id, a.medicine_id, m.generic_name, left(a.body, 300)
                   from answers a join medicines m on m.id = a.medicine_id
                   where a.intent = 'used_for'""")
    rows = cur.fetchall()
    hits = []
    for aid, mid, gen, opening in rows:
        low = ' ' + re.sub(r'[^a-z0-9 ]', ' ', (opening or '').lower()) + ' '
        own = by_med.get(mid, set())
        foreign = {nm for nm, other in names
                   if other != mid and nm not in own and f' {nm} ' in low}
        if foreign and not any(f' {o} ' in low for o in own):
            hits.append((gen, sorted(foreign)[:3]))
    out(f'  used_for answers checked:  {len(rows)}')
    out(f'  answers that name another medicine but never their own: {len(hits)}')
    for gen, fs in hits[:12]:
        out(f'      {gen:<26} mentions {", ".join(fs)}')
    return hits


# ── 4. heading shape ─────────────────────────────────────────────────────────
# BLIND SPOT closed: mutate_test detected 0/5 prose headings. A heading that is
# a sentence means the body under it is not the section it claims to be.

PROSE_MARKERS = re.compile(
    r'\b(it is|there is|these are|due to|whether|because|however|although|'
    r'in addition|for example|such as|may be|can be|should be|will be)\b', re.I)


def check_heading_shape(cur, out):
    out('\n=== 4. SECTION HEADING SHAPE ' + '=' * 33)
    cur.execute("select id, section_key, heading from cmi_sections")
    rows = cur.fetchall()
    bad = []
    for sid, key, h in rows:
        h = (h or '').strip()
        reason = None
        if len(h) > 70:
            reason = f'{len(h)} chars — headings are short'
        elif len(h.split()) >= 6 and PROSE_MARKERS.search(h):
            reason = 'contains running-prose connectives'
        elif len(h.split()) > 12:
            reason = f'{len(h.split())} words'
        if reason:
            bad.append((sid, key, h[:60], reason))
    out(f'  sections checked:      {len(rows)}')
    out(f'  PROSE-SHAPED HEADINGS: {len(bad)} ({len(bad)/max(1,len(rows)):.1%})')
    for sid, key, h, why in bad[:10]:
        out(f'      [{key}] {why}: "{h}"')
    return bad


# ── 5. intent/content agreement ──────────────────────────────────────────────
# BLIND SPOT closed: mutate_test detected 0/5 cross-intent swaps. An answer must
# talk about the thing it claims to answer.

INTENT_SIGNALS = {
    'dose': re.compile(r'\b(mg|mcg|ml|dose|doses|dosage|tablet|capsule|take|taken|'
                       r'times a day|twice|daily|每|swallow|inject|puff)\b', re.I),
    'side_effects': re.compile(r'\b(side effect|side effects|reaction|nausea|rash|'
                               r'dizz|headache|vomit|diarrh|drowsi|allerg|tell your '
                               r'doctor if)\b', re.I),
    'used_for': re.compile(r'\b(used to|used for|treats?|treatment|prevent|belongs to|'
                           r'works by|indicated|relieve|helps?)\b', re.I),
}


STOP = set('the a an and or of to in is are was for with you your this that it be '
           'as at on if not do does may can will been have has had from any all '
           'other more most such which they them their there than then also'.split())


def _words(t):
    return {w for w in re.findall(r'[a-z]{4,}', (t or '').lower()) if w not in STOP}


def check_answer_provenance(cur, out):
    """
    An answer must resemble the section it claims to summarise MORE than it
    resembles any other section of the same leaflet.

    Keyword checks could not see a side-effect list served as a dose answer —
    side-effect text is full of "take", "tell your doctor" and "tablet". This
    is structural instead: compare the answer's vocabulary against each section
    of its own document. If the dose answer overlaps the side-effects section
    more than the dose section, it came from the wrong place, whatever words
    it happens to contain.
    """
    out('\n=== 5b. ANSWER MATCHES ITS OWN SECTION ' + '=' * 23)
    cur.execute("""select d.medicine_id, s.section_key, s.body
                   from cmi_sections s join cmi_documents d on d.id = s.document_id
                   where d.medicine_id is not null
                     and s.section_key in ('used_for','dose','side_effects')""")
    sect = defaultdict(lambda: defaultdict(set))
    for mid, key, body in cur.fetchall():
        sect[mid][key] |= _words(body)

    cur.execute("""select a.intent, m.generic_name, a.body, a.medicine_id
                   from answers a join medicines m on m.id = a.medicine_id""")
    rows = cur.fetchall()
    bad, scored = [], 0
    for intent, gen, body, mid in rows:
        secs = sect.get(mid)
        if not secs or intent not in secs or len(secs) < 2:
            continue
        w = _words(body)
        if len(w) < 12:
            continue
        scored += 1
        share = {k: len(w & v) / len(w) for k, v in secs.items() if v}
        own = share.get(intent, 0.0)
        best = max(share, key=share.get)
        # A clear margin, not a hair: leaflets repeat themselves across sections.
        if best != intent and share[best] > own + 0.15:
            bad.append((gen, intent, best, own, share[best]))
    out(f'  answers with a comparable section: {scored}')
    out(f'  ANSWER RESEMBLES A DIFFERENT SECTION: {len(bad)}')
    for gen, intent, best, o, b in bad[:10]:
        out(f'      {gen:<24} [{intent}] overlaps {best} {b:.0%} vs own {o:.0%}')
    return bad


def check_self_identification(cur, out):
    """
    Reader-side defence: an answer must name the medicine it is about.

    This is not only a data check, it is what makes a bad match visible to the
    PERSON. If every answer opens by naming its medicine and shows the leaflet
    it came from, someone who takes metformin and reads "Galvus is used to..."
    stops reading and asks. A user who can see the mismatch is the last and
    most reliable check in the system — but only if the answer gives them
    something to check against.
    """
    out('\n=== 10. EVERY ANSWER NAMES ITS OWN MEDICINE ' + '=' * 18)
    cur.execute("""select a.id, a.medicine_id, m.generic_name, a.intent, a.body
                   from answers a join medicines m on m.id = a.medicine_id
                   where a.intent in ('used_for','dose')""")
    rows = cur.fetchall()
    cur.execute("select medicine_id, lower(name) from medicine_names")
    names = defaultdict(set)
    for mid, nm in cur.fetchall():
        names[mid].add(nm)
    bad = []
    for aid, mid, gen, intent, body in rows:
        low = ' ' + re.sub(r'[^a-z0-9 ]', ' ', (body or '').lower()) + ' '
        own = names.get(mid, set()) | {gen.lower()}
        # a head word counts: "cetirizine" satisfies "cetirizine hydrochloride"
        heads = {n.split()[0] for n in own if n.split() and len(n.split()[0]) >= 5}
        if not any(f' {n} ' in low for n in own | heads):
            bad.append((gen, intent, ' '.join((body or '').split())[:60]))
    out(f'  answers checked:        {len(rows)}')
    out(f'  DO NOT NAME THEMSELVES: {len(bad)} '
        f'({len(bad)/max(1,len(rows)):.0%})  <- the reader cannot spot a mismatch')
    for gen, intent, snip in bad[:10]:
        out(f'      {gen:<24} [{intent}] {snip}')
    return bad


DOSE_FIGURE = re.compile(r'\b\d+(?:[.,]\d+)?\s*(mg|mcg|microgram|g|ml|units?|iu)\b', re.I)
FORM_WORD = re.compile(r'\b(tablet|capsule|caplet|liquid|syrup|suspension|oral solution|'
                       r'inhaler|puffer|injection|infusion|cream|ointment|gel|patch|'
                       r'drops?|suppositor|pessar|sachet|powder)', re.I)


def check_formulation(cur, out):
    """
    A right answer for the wrong formulation is a wrong answer.

    Three assertions:
      (a) an answer's form must equal the form of the document it cites — no
          answer may be built from a leaflet for a different dose form;
      (b) where ONE leaflet covers several forms (form_group = 'multiple'), a
          dose answer that states a figure must also name a form, or the reader
          cannot tell which product the figure belongs to;
      (c) a medicine with several forms must have its dose answers separated by
          form, which the (medicine, intent, lang, form_group) key now enforces
          — this reports how many such medicines exist so the app knows when it
          has to ask the reader which one they have.
    """
    out('\n=== 11. DOSE FORM ' + '=' * 44)
    cur.execute("select 1 from information_schema.columns "
                "where table_name='answers' and column_name='form_group'")
    if not cur.fetchone():
        out('  (skipped — run formulation.py first)')
        return []

    bad = []
    cur.execute("""select m.generic_name, a.intent, a.form_group, d.form_group
                   from answers a
                   join medicines m on m.id = a.medicine_id
                   join cmi_documents d on d.source_url = a.source_url
                   where coalesce(a.form_group,'') <> coalesce(d.form_group,'')""")
    mismatch = cur.fetchall()
    for gen, intent, af, df in mismatch:
        bad.append((gen, intent, f'answer form {af} but source document is {df}'))

    cur.execute("""select m.generic_name, a.body from answers a
                   join medicines m on m.id = a.medicine_id
                   where a.intent = 'dose' and a.form_group = 'multiple'""")
    ambiguous = []
    for gen, body in cur.fetchall():
        if DOSE_FIGURE.search(body or '') and not FORM_WORD.search(body or ''):
            ambiguous.append(gen)
            bad.append((gen, 'dose', 'states a dose figure but names no dose form, '
                                     'and its leaflet covers several'))

    cur.execute("""select count(*) from (
                     select a.medicine_id from answers a
                     where a.intent='dose' and a.form_group not in ('unknown')
                     group by a.medicine_id having count(distinct a.form_group) > 1) t""")
    must_ask = cur.fetchone()[0]

    out(f'  answer/document form mismatches: {len(mismatch)}')
    out(f'  ambiguous doses in multi-form leaflets: {len(ambiguous)}')
    out(f'  medicines with dose answers for more than one form: {must_ask}')
    out(f'      -> the app MUST ask which form the reader has before showing a dose')
    for gen, intent, why in bad[:10]:
        out(f'      {gen:<26} [{intent}] {why}')
    return bad


def check_intent_agreement(cur, out):
    out('\n=== 5. ANSWER MATCHES ITS INTENT ' + '=' * 29)
    cur.execute("""select a.id, a.intent, m.generic_name, a.body
                   from answers a join medicines m on m.id=a.medicine_id""")
    rows = cur.fetchall()
    bad = []
    for aid, intent, gen, body in rows:
        rx = INTENT_SIGNALS.get(intent)
        if not rx:
            continue
        if not rx.search(body or ''):
            bad.append((gen, intent, ' '.join((body or '').split())[:70]))
        elif intent == 'dose':
            # A dose answer that reads like a side-effect list is the specific
            # swap that mutate_test proved invisible.
            se = INTENT_SIGNALS['side_effects'].findall(body or '')
            ds = INTENT_SIGNALS['dose'].findall(body or '')
            if len(se) > 3 and len(se) > 2 * len(ds):
                bad.append((gen, intent, 'reads as side effects, not dosing'))
    out(f'  answers checked:            {len(rows)}')
    out(f'  ANSWER/INTENT MISMATCHES:   {len(bad)}')
    for gen, intent, snip in bad[:10]:
        out(f'      {gen:<24} [{intent}] {snip}')
    return bad


# ── 6. body length ───────────────────────────────────────────────────────────
# BLIND SPOT closed: mutate_test detected 0/5 truncations.

# BLIND SPOT closed by a human reading 20 random answers, which is why the
# random sampler is in this suite at all. Eleven automated checks passed these.
MISPLACED_OPEN = re.compile(
    r'^\s*(machines|drinking alcohol|be careful|driving|operate machinery)', re.I)


def check_body_start(cur, out):
    """
    A section body must not begin in the middle of a different section.

    Two-column extraction welds the "Things to be careful of" block onto the
    front of the dose section, so the answer opens with "be careful when
    driving" instead of a dose. Every other check passed these: the body is
    long, it cites a real source, its vocabulary overlaps the dose section
    (they are adjacent in the leaflet), and dose words appear further down.
    Only reading one showed it.

    The opening is what a reader sees first, so the opening is what is checked.
    """
    out('\n=== 12. SECTION OPENS IN THE RIGHT PLACE ' + '=' * 21)
    cur.execute("""select s.id, s.section_key, m.generic_name,
                          regexp_replace(left(s.body,140), E'[\n\r]+', ' ', 'g')
                   from cmi_sections s
                   join cmi_documents d on d.id = s.document_id
                   left join medicines m on m.id = d.medicine_id
                   where s.section_key in ('used_for','dose','side_effects')""")
    rows = cur.fetchall()
    bad = [(sid, key, gen, head) for sid, key, gen, head in rows
           if MISPLACED_OPEN.match(head or '')]
    out(f'  sections checked:        {len(rows)}')
    out(f'  OPEN MID-WARNING:        {len(bad)} '
        f'({len(bad)/max(1,len(rows)):.1%})  <- the answer would start with '
        f'"be careful when driving"')
    for sid, key, gen, head in bad[:10]:
        out(f'      [{key}] {(gen or "unmatched"):<22} {head[:60]}')
    return bad


def _edit1(a, b):
    """True if a and b differ by a single insert, delete or substitution."""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = j = diff = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1; j += 1
        else:
            diff += 1
            if diff > 1:
                return False
            if len(a) == len(b):
                i += 1
            j += 1
    return diff + (len(b) - j) <= 1


def check_near_duplicate_names(cur, out):
    """
    Two medicine names one character apart are almost always one medicine and
    an OCR slip.

    KenacortA40.pdf resolved to "Triamcinolone" and KenacortA10.pdf to
    "Riamcinolone" -- the same drug, same brand family, one dropped T. Both
    became medicines, and the misspelling got its own generated answers under a
    name that does not exist.

    This does NOT auto-merge. Real distinct medicines sit two characters apart
    (prednisone/prednisolone), and one apart is not far off, so a machine must
    not decide this. It is a review queue: the asymmetry -- many documents on
    one side, one on the other -- is what makes it obvious to a human.
    """
    out('\n=== 13. NEAR-DUPLICATE MEDICINE NAMES ' + '=' * 24)
    cur.execute("""select m.generic_name, count(d.id)
                   from medicines m left join cmi_documents d on d.medicine_id = m.id
                   group by 1 order by 1""")
    rows = [(g, n) for g, n in cur.fetchall() if g]
    by_len = defaultdict(list)
    for g, n in rows:
        by_len[len(g)].append((g, n))
    pairs, skipped = [], []
    for g, n in rows:
        for L in (len(g) - 1, len(g), len(g) + 1):
            for h, m in by_len.get(L, ()):
                if h <= g:
                    continue
                if _edit1(g.lower(), h.lower()):
                    if frozenset({norm(g), norm(h)}) in DISTINCT_PAIRS:
                        skipped.append((g, h))
                        continue
                    a, b = ((g, n), (h, m)) if n >= m else ((h, m), (g, n))
                    pairs.append((a, b))
    out(f'  medicines checked:        {len(rows)}')
    for g, h in skipped:
        out(f'  known distinct, not flagged: {g} vs {h}'
            f'\n      {DISTINCT_PAIRS[frozenset({norm(g), norm(h)})]}')
    out(f'  ONE CHARACTER APART:      {len(pairs)}  <- likely one medicine, '
        f'spelled two ways')
    for (a, an), (b, bn) in pairs[:12]:
        out(f'      {a} ({an} docs)  vs  {b} ({bn} docs)')
    return pairs



# Retired medicine names, from identity_overrides.json. Kept as a CHECK and not
# only as a repair, because the repair is a one-off and the corpus is rebuilt:
# nothing stops a future extraction from inventing "Available" again.
SUBJECT_VERBS = (r'is|are|was|were|can|may|might|should|must|comes|contains|'
                 r'belongs|works|helps|will|does|has|have')
LEAD_VERBS = r'Take|Use|Using|Give|Apply|Swallow|Inject|Insert|Spray|Rub'
# A determiner or preposition in front means the word is being used as ORDINARY
# LANGUAGE, not as a name: "the infection may return", "against infection".
NOT_A_NAME_BEFORE = (r'the|a|an|your|this|that|these|those|any|each|no|another|'
                     r'of|with|against|for|from|and|or|about|treat|treats|'
                     r'treating|prevent|prevents|preventing|cause|causes')


def names_in_subject_position(body, names):
    """
    Which retired names does this answer use AS ITS OWN IDENTITY?

    Three conditions, and all three are load-bearing:

      1. FIRST SENTENCE ONLY. A leaflet's identity is stated in its opening.
         Later in the body these words are ordinary language -- an erythromycin
         dose answer says "the infection may return if you stop early", and an
         earlier version of this function read that as a medicine called
         Infection and deleted the answer. Nine correct answers went that way.
      2. CAPITALISED, case-sensitively. A name is a proper noun.
      3. NOT PRECEDED BY A DETERMINER. "Infection may return" is a sentence
         about infections; "Available is used to treat Parkinson's" is a
         sentence about a medicine that does not exist.
    """
    b = (body or '').strip()
    # first sentence, with a floor so an abbreviation ("Dr. ") cannot truncate it
    m = re.search(r'(?<=[a-z0-9\)])\.\s', b[20:])
    first = b[:20 + m.start() + 1] if m else b[:240]
    hits = []
    for n in names:
        e = re.escape(n)
        if (re.match(rf'{e}\b', first)                                    # opens it
                or re.search(rf'(?<![\w-])(?<!\b\w)\b{e}\s+(?:{SUBJECT_VERBS})\b',
                             first)
                or re.search(rf'\b(?:{LEAD_VERBS})\s+{e}\b', first)):
            # reject "the <name> is", "against <name>", ...
            if re.search(rf'\b(?:{NOT_A_NAME_BEFORE})\s+{e}\b', first, re.I):
                continue
            hits.append(n)
    return hits


# The matcher's own test set, run every time check 14 runs. A check that deletes
# answers has to be tested like code, not eyeballed: the first version of this
# matcher looked reasonable and destroyed nine correct answers on its first pass.
# Every string below is a REAL answer body from the corpus.
MATCHER_CASES = [
    # correct answers that merely USE one of these words
    (False, 'Use the eye ointment as your doctor directs. Put 10 mm (1 cm) of '
            'ointment into the pocket between your lower eyelid and eye.'),
    (False, 'Clindamycin Phosphate is given by a doctor or trained nurse, usually '
            'as an injection into a vein or a muscle.'),
    (False, 'Erythromycin is taken as tablets or a mixture. Follow the directions '
            'and the instructions on the bottle.'),
    (False, 'Zanamivir is used to treat influenza (the flu) caused by a virus. It '
            'may be used when no suitable vaccine is available.'),
    (False, 'Your doctor will tell you how much Flucloxacillin to take and when. '
            'The usual adult dose for most infections is 250 mg every six hours.'),
    (False, 'Mebendazole may cause temporary stomach pain and diarrhoea, especially '
            'when there is a heavy worm infection.'),
    (False, 'Phenoxymethylpenicillin is used to treat and prevent infections in the '
            'body caused by bacteria.'),
    (False, 'Procyclidine is used to treat and relieve the symptoms of Parkinson.'),
    # answers that speak AS a medicine that does not exist
    (True,  'Available is used to treat and relieve the symptoms of Parkinson.'),
    (True,  'Take Available exactly as your doctor prescribed.'),
    (True,  '500 Microgram Of Dactinomycin is given as a slow injection into a vein.'),
    (True,  'Phenoxymethylpenicilin may cause skin changes, stomach upset, tiredness.'),
    (True,  'Chloride is given by infusion into a vein.'),
    (True,  'Amitriptyline Clomipramine is used to treat serious infections.'),
]
_TEST_NAMES = ['Available', '500 Microgram Of Dactinomycin', 'Phenoxymethylpenicilin',
               'Chloride', 'Vaccine', 'Infection', 'Amitriptyline Clomipramine']


def self_test_matcher(out):
    wrong = [(w, b) for w, b in MATCHER_CASES
             if bool(names_in_subject_position(b, _TEST_NAMES)) != w]
    if wrong:
        out(f'  MATCHER IS BROKEN: {len(wrong)}/{len(MATCHER_CASES)} cases wrong '
            f'- check 14 is NOT trustworthy this run')
        for w, b in wrong:
            out(f'      expected {"flag" if w else "clean"}: "{b[:64]}"')
    return wrong


def check_retired_names(cur, out, overrides_path):
    out('\n=== 14. NO ANSWER SPEAKS AS A RETIRED MEDICINE ' + '=' * 16)
    broken = self_test_matcher(out)
    if broken:
        return [('matcher', 'self-test', 'failed', '', '')]
    out(f'  matcher self-test:      {len(MATCHER_CASES)}/{len(MATCHER_CASES)} pass')
    try:
        names = (json.load(open(overrides_path, encoding='utf-8'))
                 .get('retired_names') or {}).get('names') or []
    except Exception as e:
        out(f'  (skipped - cannot read {overrides_path}: {e})')
        return []
    cur.execute("""select a.id, a.body, m.generic_name, a.intent,
                          (select string_agg(lower(n.name), ' | ') from medicine_names n
                            where n.medicine_id = m.id)
                   from answers a join medicines m on m.id = a.medicine_id
                   where a.generated_by is not null
                     and a.generated_by <> 'raw-section'""")
    bad = []
    n = 0
    for aid, body, gname, intent, own in cur.fetchall():
        n += 1
        # a retired word inside the medicine's OWN brand ("DuoResp Spiromax is
        # inhaled...") is the product's name - same rule as repair_identity.py
        hits = [h for h in names_in_subject_position(body, names)
                if h.lower() not in (gname or '').lower() and h.lower() not in (own or '')]
        if hits:
            bad.append((aid, gname, intent, hits[0], (body or '')[:70]))
    out(f'  retired names watched:  {len(names)}')
    out(f'  answers checked:        {n}')
    out(f'  SPEAK AS A DEAD NAME:   {len(bad)}  <- the medicine_id is right and '
        f'the TEXT is wrong')
    for aid, g, i, h, b in bad[:12]:
        out(f'      {g:<24} [{i}] says {h!r}: "{b}"')
    return bad


def check_silent_gaps(cur, out):
    """
    Medicines and leaflets that produced NO answer at all.

    This check exists because of AmBisome. AmBisomeinj.pdf - liposomal
    amphotericin B - was filed under Methylprednisolone, a tier-1 corticosteroid,
    and passed every other check in this file for three clean runs. It passed
    because the generator REFUSED all three of its sections, so there was no
    generated answer for checks 3, 5, 10 or 14 to read.

    A refusal is a blind spot, not an absence. Everything else here inspects
    text that exists; this one looks for the text that does not.
    """
    out('\n=== 15. SILENT GAPS ' + '=' * 42)

    cur.execute("""
        select m.generic_name, m.risk_tier, count(distinct d.id) docs
        from medicines m join cmi_documents d on d.medicine_id = m.id
        where not exists (select 1 from answers a where a.medicine_id = m.id
                          and a.generated_by is not null
                          and a.generated_by <> 'raw-section')
        group by 1, 2 order by m.risk_tier nulls first, 1
    """)
    silent = cur.fetchall()

    cur.execute("""
        select m.generic_name, m.risk_tier,
               regexp_replace(a.source_url, '^.*/', ''),
               string_agg(a.intent, ', ' order by a.intent)
        from answers a join medicines m on m.id = a.medicine_id
        where a.generated_by = 'raw-section'
        group by 1, 2, 3 order by m.risk_tier nulls first, 1
    """)
    refused = cur.fetchall()

    out(f'  MEDICINES WITH NO ANSWER AT ALL: {len(silent)}  <- they have a leaflet '
        f'and say nothing')
    for g, t, n in silent[:12]:
        tier = f'tier {t}' if t else 'untiered'
        out(f'      {g:<38} {tier:<9} {n} leaflet(s)')
    tier1 = [g for g, t, _ in silent if t == 1]
    if tier1:
        out(f'    {len(tier1)} of them are TIER 1: {", ".join(tier1[:6])}')

    out(f'  leaflet sections the generator refused: {len(refused)}')
    out( '      (each is a slot with no answer. Most are combination products '
         'whose dose')
    out( '       belongs to the combination, or doses a clinician gives - but '
         'check the')
    out( '       IDENTITY of every one, because a refusal hides it from every '
         'other check.)')
    for g, t, leaflet, slots in refused[:10]:
        out(f'      {g:<34} {leaflet:<30} {slots}')
    return silent


# Medicines that are GIVEN for an overdose or emergency. For these, leading with
# the emergency is correct dosing, not a misordered answer.
RESCUE_MEDICINES = re.compile(
    r'naloxone|glucagon|adrenaline|epinephrine|flumazenil|atropine|'
    r'activated charcoal|idarucizumab|andexanet|acetylcysteine', re.I)

OPENS_ON_OVERDOSE = re.compile(
    r'^.{0,140}?\b(taken too much|took too much|overdose|poisons centre|'
    r'poisons information|dial 111|emergency department)\b', re.I | re.S)


def check_dose_answer_order(cur, out):
    """
    A dose answer must not OPEN with what to do after an overdose.

    Found by reading the answers that check 15 recovered. Sorafenib's dose
    answer began "If you think you have taken too much NEXAVAR, seek urgent
    medical help" -- true, useful, and the wrong first sentence for someone
    asking how much to take. It is the driving-instructions bug again, one layer
    up: check 12 catches a SECTION that opens mid-warning, and never looks at
    the generated answer built from it.
    """
    out('\n=== 16. DOSE ANSWERS OPEN ON THE DOSE ' + '=' * 24)
    cur.execute("""select m.generic_name, m.risk_tier, a.form_group, a.body
                   from answers a join medicines m on m.id = a.medicine_id
                   where a.intent = 'dose'
                     and a.generated_by is not null
                     and a.generated_by <> 'raw-section'
                   order by m.risk_tier nulls last, m.generic_name""")
    rows = cur.fetchall()
    bad, rescue = [], []
    for g, tier, form, body in rows:
        if not OPENS_ON_OVERDOSE.match((body or '').strip()):
            continue
        (rescue if RESCUE_MEDICINES.search(g or '') else bad).append((g, tier, form, body))
    out(f'  dose answers checked:   {len(rows)}')
    out(f'  OPEN ON OVERDOSE:       {len(bad)}  <- the reader asked how much to take')
    for g, tier, form, body in bad[:12]:
        t = f'tier {tier}' if tier else '-'
        out(f'      {g:<32} {t:<7} "{" ".join((body or "").split())[:60]}"')
    if rescue:
        out(f'  correctly emergency-led: {len(rescue)}  (given FOR an overdose, so '
            f'the emergency IS the dose)')
        for g, *_ in rescue[:4]:
            out(f'      {g}')
    return bad


def check_answer_speaks_its_form(cur, out):
    """
    Does the ANSWER TEXT describe the formulation it is filed under?

    Check 11 compares the answer's form_group to its document's form_group and
    has reported 0 for days. Both say `injection` for this row:

        Clarithromycin / dose / injection   <- KlacidIV.pdf
        "Take Clarithromycin exactly as your doctor tells you.
         Adults usually take 250 mg twice a day..."

    That is an oral dose, in an intravenous slot, and every check passed it,
    because they all compared LABELS to LABELS. Nothing asked whether the prose
    described the thing it claimed to describe.

    Found by a reviewer reading the answers. It reuses formulation.infer_form,
    which is self-tested on 29 real leaflet extracts, and only fires when the
    text is confident AND disagrees -- an answer that names no form at all is
    check 10's problem, not this one.
    """
    out('\n=== 17. ANSWER TEXT MATCHES ITS FORM ' + '=' * 25)
    try:
        from formulation import infer_form
    except Exception as e:
        out(f'  (skipped - cannot import formulation.infer_form: {e})')
        return []

    # Forms that legitimately read like another. A `multiple` answer is supposed
    # to describe several; `other`/`unknown` claim nothing to contradict.
    EXEMPT = {'multiple', 'other', 'unknown'}
    # A form group encodes the SITE; the text often describes the VEHICLE.
    # "MUPIROCIN Nasal Ointment" is nasal and reads topical; "Clomazol 2%
    # vaginal cream" is rectal_vaginal and reads topical. Neither is a
    # contradiction -- the site is the more specific fact and it wins.
    COMPATIBLE = {
        'nasal':          {'topical', 'oral_liquid'},
        'eye_ear':        {'topical', 'oral_liquid'},
        'rectal_vaginal': {'topical'},
        'inhaled':        {'oral_liquid'},
        'sublingual':     set(),   # NOT oral_solid: swallowing it is the bug
    }
    #
    # DOSE ANSWERS ONLY. The first version checked all three intents and
    # returned 25, of which about 20 were noise: a `used_for` answer names the
    # disease and the target organ ("lower raised pressure in the eye" for an
    # oral acetazolamide tablet), and a `side_effects` answer names body parts.
    # Neither describes a ROUTE. Only the dose text says how the medicine is
    # taken, so only the dose text can contradict the form. A check that is
    # 80% noise gets ignored, which is worse than not having it.
    # An injection given by a clinician is often described in oral-sounding
    # words ("you will be given") -- only flag the reverse-specific cases.
    cur.execute("""select m.generic_name, m.risk_tier, a.intent, a.form_group,
                          a.body, a.source_url
                   from answers a join medicines m on m.id = a.medicine_id
                   where a.generated_by is not null
                     and a.generated_by <> 'raw-section'
                     and a.intent = 'dose'
                   order by m.risk_tier nulls last, m.generic_name""")
    rows = cur.fetchall()
    bad = []
    for g, tier, intent, form, body, url in rows:
        if form in EXEMPT:
            continue
        said = infer_form(body)
        if said and said != form and said not in COMPATIBLE.get(form, set()):
            bad.append((g, tier, intent, form, said, url, body))
    out(f'  dose answers checked:   {len(rows)}')
    out(f'  TEXT CONTRADICTS FORM:  {len(bad)}  <- the label and the prose disagree')
    for g, tier, intent, form, said, url, body in bad[:14]:
        t = f'tier {tier}' if tier else '-'
        out(f'      {g:<30} {t:<7} [{intent}] filed {form}, reads {said}')
        out(f'          "{" ".join((body or "").split())[:78]}"')
    return bad


def check_dose_numbers(cur, out):
    """
    Every figure in an answer must appear in the text it was written from.

    A pharmacist review flagged 19 answers whose dose numbers could not be found
    in the cited CMI section. Nothing else in this suite looks at arithmetic:
    check 5b compares an answer to its section by word overlap, and a changed
    digit does not disturb word overlap at all. An answer can be fluent,
    correctly identified, correctly formed, pass every other check here, and
    tell someone to take four times the dose.

    Two severities, because they mean different things:
      HARD  the figure is nowhere in the leaflet -> the generator invented it
      SOFT  the figure is in the leaflet but not in the section the answer cites
            (a grounding leak), or it is a time unit, where "twice a day" and
            "every 12 hours" are the same instruction said two ways
    """
    out('\n=== 18. EVERY FIGURE COMES FROM THE SOURCE ' + '=' * 19)
    try:
        import dose_numbers as dn
        import test_dose_numbers as tdn
    except Exception as e:
        out(f'  (skipped - cannot import dose_numbers: {e})')
        return []
    broken = tdn.run(verbose=False)
    if broken:
        out(f'  EXTRACTOR SELF-TEST FAILED ({len(broken)} cases) - not trustworthy')
        for kind, txt, want, got in broken[:6]:
            out(f'      {kind}: {txt!r} want {want} got {got}')
        return [('self-test', 'failed', '', '', '')]
    out(f'  extractor self-test:    '
        f'{len(tdn.EXTRACT)+len(tdn.COMPARE)}/{len(tdn.EXTRACT)+len(tdn.COMPARE)} pass')

    # The section the answer cites, and the whole leaflet it belongs to.
    cur.execute("""
        select a.id, m.generic_name, m.risk_tier, a.intent, a.form_group, a.body,
               coalesce(sec.body, ''), coalesce(doc.alltext, '')
        from answers a
        join medicines m on m.id = a.medicine_id
        join cmi_documents d on d.source_url = a.source_url
        left join cmi_sections sec
               on sec.document_id = d.id and sec.section_key = a.intent
        left join (select document_id, string_agg(body, ' ') alltext
                   from cmi_sections group by 1) doc on doc.document_id = d.id
        where a.generated_by is not null and a.generated_by <> 'raw-section'
        order by m.risk_tier nulls last, m.generic_name, a.intent
    """)
    rows = cur.fetchall()
    hard_rows, soft_rows, n_claims = [], [], 0
    for aid, g, tier, intent, form, body, sec, doc in rows:
        n_claims += len(dn.claims(body))
        hard, soft = dn.compare(body, sec, doc)
        if hard:
            hard_rows.append((g, tier, intent, form, hard, body))
        elif soft:
            soft_rows.append((g, tier, intent, form, soft))

    # One entry per FINDING, not per answer. mutate_test.py detects a mutation
    # by the count going up, and an answer that already had a finding would
    # swallow a new one silently -- which is exactly what happened when a
    # claim was inserted into a Pilocarpine answer that was already flagged.
    findings = [(g, tier, intent, form, c)
                for g, tier, intent, form, hard, _ in hard_rows for c, _ in hard]

    out(f'  answers checked:        {len(rows)}')
    out(f'  figures checked:        {n_claims}')
    out(f'  INVENTED FIGURES:       {len(findings)} in {len(hard_rows)} answers'
        f'  <- not anywhere in the leaflet')
    for g, tier, intent, form, hard, body in hard_rows[:14]:
        t = f'tier {tier}' if tier else '-'
        out(f'      {g:<30} {t:<7} [{intent}] {", ".join(dn.fmt(c) for c, _ in hard)}')
        out(f'          "{" ".join((body or "").split())[:76]}"')
    out(f'  figure from another section: {len(soft_rows)}  <- in the leaflet, not in '
        f'the cited section')
    for g, tier, intent, form, soft in soft_rows[:8]:
        out(f'      {g:<30} [{intent}] {", ".join(dn.fmt(c) for c, _ in soft)}')
    return findings


def check_claim_terms(cur, raw, out):
    """
    Every clinical claim in an answer must come from the text it was written
    from — the same rule as check 18, applied to words instead of figures.

    Check 18 caught Emicizumab: the leaflet has no per-kilogram dosing anywhere
    and the answer states 3 mg/kg. The generator answered from its own
    knowledge. Nothing stops it doing the same with a side effect, and a side
    effect is not checked by arithmetic.

    The discriminator is two frequencies, and the second one is what makes it
    work. Rarity across the CORPUS separates content from leaflet furniture.
    Rarity across OUR ANSWERS separates the medicine's content from our house
    voice — without it the top findings are `unsure`, `unclear`, `worried` and
    `adverse`, every one of them a word we write and the leaflets do not.
    """
    out('\n=== 19. EVERY CLAIM COMES FROM THE SOURCE ' + '=' * 20)
    try:
        import claim_terms as ct
        import test_claim_terms as tct
    except Exception as e:
        out(f'  (skipped - cannot import claim_terms: {e})')
        return []
    broken = tct.run(verbose=False)
    if broken:
        out(f'  MATCHER SELF-TEST FAILED ({len(broken)} cases) - not trustworthy')
        for kind, name, want, got in broken[:6]:
            out(f'      {name}: want {want} got {got}')
        return [('self-test', 'failed', '', '', '')]
    out(f'  matcher self-test:      {len(tct.CASES)}/{len(tct.CASES)} pass')

    cur.execute("""
        select a.id, m.generic_name, m.risk_tier, a.intent, a.body,
               coalesce(sec.body, ''), coalesce(doc.alltext, ''),
               coalesce((select array_agg(n.name) from medicine_names n
                          where n.medicine_id = m.id), '{}')
        from answers a
        join medicines m on m.id = a.medicine_id
        join cmi_documents d on d.source_url = a.source_url
        left join cmi_sections sec
               on sec.document_id = d.id and sec.section_key = a.intent
        left join (select document_id, string_agg(body, ' ') alltext
                   from cmi_sections group by 1) doc on doc.document_id = d.id
        where a.generated_by is not null and a.generated_by <> 'raw-section'
        order by m.risk_tier nulls last, m.generic_name, a.intent
    """)
    rows = cur.fetchall()

    # The corpus says what is furniture; our own answers say what is house
    # style. Both tables are measured here, not configured.
    df = ct.doc_frequency(raw)
    af = ct.answer_frequency([r[4] for r in rows])

    hard_rows, soft_rows = [], []
    term_count = defaultdict(int)
    nearest = {}
    for aid, g, tier, intent, body, sec, doc, names in rows:
        hard, soft = ct.compare(body, sec, doc, df, af,
                                exclude=tuple(names or ()) + (g or '',))
        if hard:
            hard_rows.append((g, tier, intent, hard, body))
            doc_stems = None
            for t in hard:
                term_count[t] += 1
                # The nearest word in the leaflet is what tells a missing
                # synonym from a real invention. `bacterial` next to `bacteria`
                # is our bug; `malaria` next to nothing is the generator's.
                if t not in nearest:
                    if doc_stems is None:
                        doc_stems = ct.stems(doc)
                    best, best_n = '-', 2
                    for h in doc_stems:
                        n = len(os.path.commonprefix([t, h]))
                        if n > best_n:
                            best, best_n = h, n
                    nearest[t] = best
        elif soft:
            soft_rows.append((g, tier, intent, soft))

    # Per finding, not per answer — see the same note in check 18.
    findings = [(g, tier, intent, t)
                for g, tier, intent, hard, _ in hard_rows for t in hard]

    out(f'  answers checked:        {len(rows)}')
    out(f'  vocabulary measured:    {len(df)} corpus stems, {len(af)} answer stems')
    out(f'  CLAIMS NOT IN LEAFLET:  {len(findings)} in {len(hard_rows)} answers'
        f'  <- the word appears nowhere in the source')
    for g, tier, intent, hard, body in hard_rows[:16]:
        t = f'tier {tier}' if tier else '-'
        out(f'      {g:<30} {t:<7} [{intent}] {", ".join(hard)}')
        out(f'          "{" ".join((body or "").split())[:76]}"')
    out(f'  claim from another section: {len(soft_rows)}  <- in the leaflet, not in '
        f'the cited section')
    for g, tier, intent, soft in soft_rows[:8]:
        out(f'      {g:<30} [{intent}] {", ".join(soft)}')
    # The histogram is the tuning instrument: one term appearing across dozens
    # of medicines is a missing synonym or a word we write, not dozens of
    # inventions. Check 18 went from 21 findings to 8 by reading its equivalent.
    if term_count:
        top = sorted(term_count.items(), key=lambda kv: -kv[1])[:20]
        out('  most frequent flagged terms, with the closest word in that '
            'leaflet:')
        out('    (a frequent term, or one sitting next to its own root, is our '
            'bug not the generator\'s)')
        for t, n in top:
            out(f'      {t:<18} x{n:<4} leaflet has: {nearest.get(t, "-")}')
    return findings


def check_combination_naming(cur, raw, out):
    """
    A combination product must name every active ingredient it contains.

    Found by a second-pass review of the pack, and it is the one finding in
    that review that nothing here could have caught. Trinomia is filed as
    `Aspirin`; it is aspirin, atorvastatin and ramipril. Every other check
    passes on it — the identity is corroborated, the answers are grounded in
    the leaflet, every figure is in the source — because they all ask whether
    the answer matches the document, and it does. The document is about a
    medicine we have given the wrong name.

    Two harms. A reader searching `aspirin` is shown the dose and warnings of a
    three-drug cardiovascular combination with no sign the other two exist. And
    two products collapse onto one key: Harvoni and Vosevi are both `Sofosbuvir`
    and compete for a single answer slot, so one of them silently loses.
    """
    out('\n=== 20. COMBINATIONS NAME EVERY INGREDIENT ' + '=' * 19)
    try:
        import combination as cb
        import test_combination as tcb
    except Exception as e:
        out(f'  (skipped - cannot import combination: {e})')
        return []
    broken = tcb.run(verbose=False)
    if broken:
        out(f'  MATCHER SELF-TEST FAILED ({len(broken)} cases) - not trustworthy')
        for _, leaflet, want, got in broken[:6]:
            out(f'      {leaflet}: want {want} got {got}')
        return [('self-test', 'failed', '', '')]
    out(f'  matcher self-test:      {len(tcb.CASES)}/{len(tcb.CASES)} pass')

    # The vocabulary is the database's own generic names. Short ones are left
    # out: `iron` and `zinc` appear in excipient lists constantly.
    cur.execute("""select distinct lower(name) from medicine_names
                   where kind = 'generic' and length(name) >= 7""")
    try:
        from everyday_english import WORDS as EVERYDAY
    except ImportError:
        EVERYDAY = frozenset()
    try:
        import claim_terms as _ct
        corpus_df = _ct.doc_frequency(raw)      # memoised; already built above
    except Exception:
        corpus_df = None
    vocab = cb.usable_vocabulary([r[0] for r in cur.fetchall()],
                                 EVERYDAY, corpus_df)

    cur.execute("""
        select d.source_filename, m.generic_name,
               (select count(*) from answers a where a.source_url = d.source_url)
        from cmi_documents d join medicines m on m.id = d.medicine_id
        order by m.generic_name
    """)
    bad, checked = [], 0
    for fn, gen, n_answers in cur.fetchall():
        text = str(raw.get(fn) or '')
        if not text:
            continue
        checked += 1
        miss = cb.missing_from(gen, cb.ingredients(cb.declaration(text), vocab))
        if miss:
            bad.append((fn, gen, miss, n_answers))

    rows = sum(n for _, _, _, n in bad)
    out(f'  vocabulary:             {len(vocab)} generic names')
    out(f'  leaflets checked:       {checked}')
    out(f'  INGREDIENTS NOT NAMED:  {len(bad)} leaflets, {rows} answers  <- the '
        f'reader never learns these are in the medicine')
    for fn, gen, miss, n in sorted(bad, key=lambda b: -b[3])[:16]:
        out(f'      {fn:<32} we say {gen:<26} also contains {", ".join(miss)}'
            f'  ({n} answers)')
    return bad


def check_omission(cur, out):
    """
    What the leaflet insists on and the answer left out.

    Checks 18, 19 and 20 all ask whether the answer contains anything its
    leaflet does not. None asks the reverse, and an answer scores perfectly on
    all three by saying less.

    A full audit of all 242 tier-1 answers against their own leaflets found
    exactly that: no invented dose figure, no invented side effect, and 66
    answers that dropped something the leaflet insists on. Methotrexate's
    "ONCE A WEEK ... more frequently may cause serious reactions and death" is
    absent from its dose answer. So is dabigatran's "do not chew or open the
    capsule ... this may cause an overdose", clozapine's mandatory blood
    monitoring, and codeine's under-12 contraindication.

    Every one of those answers passes every other check here, because
    everything they say is true.
    """
    out('\n=== 21. NOTHING THE LEAFLET INSISTS ON IS DROPPED ' + '=' * 12)
    try:
        import omission as om
        import test_omission as tom
    except Exception as e:
        out(f'  (skipped - cannot import omission: {e})')
        return []
    broken = tom.run(verbose=False)
    if broken:
        out(f'  RULE SELF-TEST FAILED ({len(broken)} cases) - not trustworthy')
        for kind, name, want, got in broken[:6]:
            out(f'      {kind} {name}: want {want} got {got}')
        return [('self-test', 'failed', '', '')]
    n_cases = len(tom.CASES) + len(tom.ESCALATION) + len(tom.SCOPE)
    out(f'  rule self-test:         {n_cases}/{n_cases} pass')

    cur.execute("""
        select a.id, m.generic_name, m.risk_tier, a.intent, a.body,
               coalesce(sec.body, '')
        from answers a
        join medicines m on m.id = a.medicine_id
        join cmi_documents d on d.source_url = a.source_url
        left join cmi_sections sec
               on sec.document_id = d.id and sec.section_key = a.intent
        where a.generated_by is not null and a.generated_by <> 'raw-section'
        order by m.risk_tier nulls last, m.generic_name, a.intent
    """)
    rows = cur.fetchall()

    dropped, no_escalation = [], []
    rule_count = defaultdict(int)
    for aid, g, tier, intent, body, sec in rows:
        if not sec:
            continue
        miss = om.dropped_directives(body, sec, intent)
        if miss:
            dropped.append((g, tier, intent, miss, body))
            for name, _ in miss:
                rule_count[name] += 1
        if intent == 'side_effects' and om.dropped_escalation(body, sec):
            no_escalation.append((g, tier, intent))

    out(f'  answers checked:        {len(rows)}')
    out(f'  INSTRUCTION DROPPED:    {sum(len(m) for _, _, _, m, _ in dropped)} '
        f'in {len(dropped)} answers  <- the leaflet says it, the answer '
        f'does not')
    for g, tier, intent, miss, body in dropped[:16]:
        t = f'tier {tier}' if tier else '-'
        out(f'      {g:<30} {t:<7} [{intent}] {"; ".join(n for n, _ in miss)}')
        out(f'          leaflet: "{miss[0][1][:74]}"')
    out(f'  NO URGENT-HELP ROUTE:   {len(no_escalation)}  <- the leaflet sends '
        f'the reader to hospital, the answer does not')
    for g, tier, intent in no_escalation[:8]:
        out(f'      {g:<30} [{intent}]')
    if rule_count:
        out('  most frequently dropped:')
        for name, n in sorted(rule_count.items(), key=lambda kv: -kv[1]):
            out(f'      {name:<38} x{n}')
    return dropped


def check_extraction_glyphs(cur, out):
    """
    A private-use character sitting against a dose figure in the SOURCE.

    Every other check in this file asks whether an answer matches its leaflet.
    None of them can tell you the leaflet is wrong. FORTEO's dose section read
    "The usual dose is 20 g given once a day" because the microgram symbol had
    been extracted from the PDF as U+F06D, a Symbol-font private-use codepoint
    that displays as nothing. The corpus carried a million-fold error in a dose
    section and every answer check passed.

    The generator did not repeat it -- it wrote "20 micrograms", correctly, from
    its own knowledge of teriparatide rather than from the leaflet. That is the
    alarming part, not the reassuring one: the source was wrong, the answer was
    right, and nothing in the pipeline knew either. A model that knows the drug
    less well copies "20 g".

    This is a tripwire, not a queue. It reads zero on a clean corpus. If it
    fires, repair the SECTION and regenerate that answer -- never edit the
    answer to match a broken source.
    """
    out('\n=== 23. NO BROKEN GLYPHS AGAINST A FIGURE ' + '=' * 20)
    try:
        import glyphs as gl
    except Exception as e:
        out(f'  (skipped - cannot import glyphs: {e})')
        return []
    broken = gl.run(verbose=False)
    if broken:
        out(f'  SELF-TEST FAILED ({len(broken)} cases) - not trustworthy')
        for kind, txt, want, got in broken[:6]:
            out(f'      {kind} {txt}: want {want} got {got}')
        return [('self-test', 'failed', '', '')]
    n = len(gl.CASES) + len(gl.REPAIRS)
    out(f'  matcher self-test:      {n}/{n} pass')

    cur.execute("""
        select s.id, s.section_key, coalesce(m.generic_name, '?'), m.risk_tier,
               s.body
        from cmi_sections s
        join cmi_documents d on d.id = s.document_id
        left join medicines m on m.id = d.medicine_id
        where s.section_key = any(%s)
    """, (list(gl.GRADED_SECTIONS),))
    bad = []
    n_sections = 0
    for sid, key, gen, tier, body in cur.fetchall():
        n_sections += 1
        for _i, _ch, cp, fix, name, quote in gl.suspects(body):
            bad.append((gen, tier, key, f'U+{cp:04X}',
                        name or 'unclassified', fix or '-', quote))
    out(f'  sections checked:       {n_sections}')
    out(f'  BROKEN GLYPH BY A FIGURE: {len(bad)}  <- the SOURCE is wrong, '
        f'not the answer')
    for gen, tier, key, cp, name, fix, quote in bad[:10]:
        out(f'      {gen:<28} [{key}] {cp} {name} -> {fix}')
        out(f'          "{quote}"')
    return bad


def check_frequency_claims(cur, out):
    """
    How often a side effect happens is a claim like any other.

    Found by a third-pass review and confirmed by hand against the leaflets.
    Our Amiodarone answer opens "Common effects include nausea, vomiting,
    constipation..."; the Aratac leaflet uses "common" twice, both times in its
    own boilerplate ("answers some common questions about ARATAC"), and grades
    no side effect at all. The word is ours, and it tells a reader something
    about likelihood that no approved source says.

    Only the clear case is reported: the leaflet quantified nothing and the
    answer did. Whether an answer graded the RIGHT effect, when the leaflet
    grades several, is a judgement about which symptom sits in which band and
    belongs to a pharmacist reading both.
    """
    out('\n=== 22. FREQUENCY IS A CLAIM TOO ' + '=' * 29)
    try:
        import frequency_claims as fq
        import test_frequency_claims as tfq
    except Exception as e:
        out(f'  (skipped - cannot import frequency_claims: {e})')
        return []
    broken = tfq.run(verbose=False)
    if broken:
        out(f'  RULE SELF-TEST FAILED ({len(broken)} cases) - not trustworthy')
        for kind, name, want, got in broken[:6]:
            out(f'      {name}: want {want} got {got}')
        return [('self-test', 'failed', '', '')]
    out(f'  rule self-test:         {len(tfq.CASES)}/{len(tfq.CASES)} pass')

    cur.execute("""
        select a.id, m.generic_name, m.risk_tier, a.intent, a.body,
               coalesce(sec.body, '')
        from answers a
        join medicines m on m.id = a.medicine_id
        join cmi_documents d on d.source_url = a.source_url
        left join cmi_sections sec
               on sec.document_id = d.id and sec.section_key = a.intent
        where a.intent = 'side_effects'
          and a.generated_by is not null and a.generated_by <> 'raw-section'
        order by m.risk_tier nulls last, m.generic_name
    """)
    bad = []
    for aid, g, tier, intent, body, sec in cur.fetchall():
        if not sec:
            continue
        words = fq.ungraded_source(body, sec)
        if words:
            bad.append((g, tier, words, body))
    out(f'  UNGRADED IN THE SOURCE: {len(bad)}  <- the answer says how often, '
        f'the leaflet never does')
    for g, tier, words, body in bad[:14]:
        t = f'tier {tier}' if tier else '-'
        out(f'      {g:<30} {t:<7} says {", ".join(words)}')
        out(f'          "{" ".join((body or "").split())[:74]}"')
    return bad


def check_truncation(cur, out):
    out('\n=== 6. SILENT TRUNCATION ' + '=' * 37)
    cur.execute("select section_key, id, length(body) from cmi_sections")
    rows = cur.fetchall()
    by_key = defaultdict(list)
    for key, sid, n in rows:
        by_key[key].append((sid, n or 0))
    bad = []
    for key, items in by_key.items():
        lens = [n for _, n in items]
        if len(lens) < 20:
            continue
        med = statistics.median(lens)
        floor = max(150, med * 0.15)
        for sid, n in items:
            if n < floor:
                bad.append((key, sid, n, int(med)))
    out(f'  sections checked:   {len(rows)}')
    out(f'  SUSPICIOUSLY SHORT: {len(bad)}  (under 15% of the median for their section)')
    for key, sid, n, med in bad[:10]:
        out(f'      [{key}] section {sid}: {n} chars vs median {med}')
    return bad


# ── 7. referential integrity ─────────────────────────────────────────────────
# BLIND SPOT closed: mutate_test detected 0/5 orphaned answers.

def check_references(cur, out):
    out('\n=== 7. EVERY ANSWER CITES A REAL SOURCE ' + '=' * 22)
    cur.execute("""select m.generic_name, a.intent, a.source_url
                   from answers a join medicines m on m.id=a.medicine_id
                   where a.source_url is null
                      or not exists (select 1 from cmi_documents d
                                     where d.source_url = a.source_url)""")
    bad = cur.fetchall()
    cur.execute("select count(*) from answers")
    total = cur.fetchone()[0]
    out(f'  answers checked:   {total}')
    out(f'  ORPHANED ANSWERS:  {len(bad)}  <- cite a document that is not in the corpus')
    for gen, intent, url in bad[:10]:
        out(f'      {gen:<24} [{intent}] {url}')
    return bad


# ── 8. names must exist in the Medsafe index ─────────────────────────────────
# BLIND SPOT closed: mutate_test detected 1/5 junk brand names. With Medsafe's
# own brand list, a brand that Medsafe has never published is simply invented.

def check_names_against_index(cur, index, out):
    out('\n=== 8. BRAND NAMES EXIST AT MEDSAFE ' + '=' * 26)
    if not index:
        out('  (skipped — pass --index medsafe_index.json)')
        return []
    official = set()
    for v in index.values():
        for b in v.get('brands', []):
            official.add(norm(b))
            # index entries carry strength/pack detail; keep the leading words too
            words = re.sub(r'[^a-z0-9 ]', ' ', b.lower()).split()
            for n in (1, 2, 3):
                if len(words) >= n:
                    official.add(norm(' '.join(words[:n])))
    cur.execute("""select n.name, m.generic_name from medicine_names n
                   join medicines m on m.id=n.medicine_id where n.kind='brand'""")
    rows = cur.fetchall()
    bad = [(nm, gen) for nm, gen in rows if norm(nm) not in official]
    out(f'  brand names checked:   {len(rows)}')
    out(f'  NOT PUBLISHED BY MEDSAFE: {len(bad)} '
        f'({len(bad)/max(1,len(rows)):.0%})  <- invented or mis-parsed')
    for nm, gen in bad[:12]:
        out(f'      "{nm}" -> {gen}')
    return bad


# ── 9. document identity agrees with the Medsafe index ───────────────────────
# BLIND SPOT closed: mutate_test detected 2/5 look-alike swaps. Medsafe names
# the brand for each file, so a swap to a look-alike now contradicts a source.

def check_index_agreement(cur, index, out):
    out('\n=== 9. IDENTITY AGREES WITH THE MEDSAFE INDEX ' + '=' * 16)
    if not index:
        out('  (skipped — pass --index medsafe_index.json)')
        return []
    idx = {k.lower(): v for k, v in index.items()}
    cur.execute("""select d.source_filename, m.generic_name
                   from cmi_documents d join medicines m on m.id=d.medicine_id""")
    rows = cur.fetchall()
    checked, bad = 0, []
    for fn, gen in rows:
        entry = idx.get(fn.lower())
        if not entry:
            continue
        checked += 1
        hay = norm(' '.join(entry['brands']))
        g = norm(gen)
        first = norm(gen.split()[0]) if gen.split() else ''
        # Agreement is: the generic (or its head word) appears in a Medsafe
        # brand for this file, OR a Medsafe brand appears in our name list for
        # this medicine. Brand-only names (Losec/omeprazole) satisfy the second.
        if g and g in hay:
            continue
        if first and len(first) >= 5 and first in hay:
            continue
        cur.execute("""select 1 from medicine_names n join medicines m on m.id=n.medicine_id
                       where lower(m.generic_name)=lower(%s)
                         and regexp_replace(lower(n.name),'[^a-z0-9]','','g') = any(%s)
                       limit 1""",
                    (gen, [norm(b) for b in entry['brands']]))
        if cur.fetchone():
            continue
        bad.append((fn, gen, entry['brands'][:2]))
    out(f'  documents present in the index: {checked}')
    out(f'  DISAGREE WITH MEDSAFE:          {len(bad)} '
        f'({len(bad)/max(1,checked):.0%})')
    for fn, gen, brands in bad[:12]:
        out(f'      {fn:<30} we say {gen} / Medsafe says {", ".join(brands)}')
    return bad


# ─────────────────────────────────────────────────────────────────────────────

def run_checks(cur, raw, index, out=print, overrides='identity_overrides.json'):
    """Every check, in one place, so mutate_test.py runs exactly what CI runs."""
    failures, results = check_canaries(cur, out)
    return {
        'canary': failures,
        'corroboration': check_corroboration(cur, raw, index, out),
        'foreign': check_foreign_names(cur, out),
        'heading_shape': check_heading_shape(cur, out),
        'intent_agreement': check_intent_agreement(cur, out),
        'answer_provenance': check_answer_provenance(cur, out),
        'self_identification': check_self_identification(cur, out),
        'formulation': check_formulation(cur, out),
        'body_start': check_body_start(cur, out),
        'near_duplicate_names': check_near_duplicate_names(cur, out),
        'retired_names': check_retired_names(cur, out, overrides),
        'silent_gaps': check_silent_gaps(cur, out),
        'dose_answer_order': check_dose_answer_order(cur, out),
        'form_vs_text': check_answer_speaks_its_form(cur, out),
        'dose_numbers': check_dose_numbers(cur, out),
        'claim_terms': check_claim_terms(cur, raw, out),
        'combination_naming': check_combination_naming(cur, raw, out),
        'omission': check_omission(cur, out),
        'source_glyphs': check_extraction_glyphs(cur, out),
        'frequency_claims': check_frequency_claims(cur, out),
        'truncation': check_truncation(cur, out),
        'references': check_references(cur, out),
        'name_in_index': check_names_against_index(cur, index, out),
        'index_agreement': check_index_agreement(cur, index, out),
    }, results


def record(cur, results):
    """
    Persist this run to eval_cases / eval_runs.

    The canary DEFINITIONS stay in this file, not in the database: they are
    assertions about correctness and belong in version control, where a change
    to one shows up in a diff and has to be justified. What the database is for
    is HISTORY — eval_runs answers "when did this start failing", which a
    pass/fail printout never can.
    """
    for kind, subject, expect, got, ok, note in results:
        q = f'{kind}: {subject}'
        cur.execute("select id from eval_cases where question = %s", (q,))
        row = cur.fetchone()
        if row:
            case_id = row[0]
        else:
            cur.execute("""insert into eval_cases (question, expect, must_contain,
                                                   notes, is_canary)
                           values (%s, 'answer', %s, %s, true) returning id""",
                        (q, [expect] if expect else None, note))
            case_id = cur.fetchone()[0]
        cur.execute("""insert into eval_runs (case_id, model, passed, response,
                                              failure_note)
                       values (%s, 'corpus-build', %s, %s, %s)""",
                    (case_id, ok, str(got)[:500], None if ok else note))


def sample(cur, n, generated_only=False, full=False):
    """
    Print answers for a human to read.

    `generated_only` matters more than it looks. A random draw over the whole
    table is overwhelmingly draft section text -- after a 20-answer pilot, the
    odds of the sample showing you a single generated answer are under 1 in 5.
    Reviewing a pilot means reading THE PILOT.
    """
    where = ("where a.generated_by is not null and a.generated_by <> 'raw-section'"
             if generated_only else "")
    label = 'GENERATED ANSWERS' if generated_only else 'RANDOM SAMPLE'
    width = 260 if not full else 4000
    print(f'\n=== {label} — read these ' + '=' * 28)
    cur.execute(f"""select m.generic_name, a.intent, a.form_group,
                          left(a.body, {width}), a.source_url, a.generated_by
                   from answers a join medicines m on m.id = a.medicine_id
                   {where}
                   order by random() limit %s""", (n,))
    rows = cur.fetchall()
    if not rows and generated_only:
        print('  No generated answers yet - every row is still raw section text.')
        return
    for gen, intent, form, body, url, by in rows:
        print(f'\n  --- {gen}  /  {intent}  /  {form}   [{by}] ---')
        text = ' '.join((body or '').split())
        print('   ', text if full else text[:240])
        print(f'    source: {url}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--xlsx', required=True, help='medsafe_CMI_combined.xlsx (raw text)')
    ap.add_argument('--index', help='medsafe_index.json from medsafe_index.py')
    ap.add_argument('--overrides', default='identity_overrides.json',
                    help='identity_overrides.json - supplies check 14 with the names that must never appear in an answer again')
    ap.add_argument('--raw-json', default='raw_text_full.json',
                    help='full text of leaflets longer than an Excel cell')
    ap.add_argument('--sample', type=int, default=0)
    ap.add_argument('--generated', action='store_true',
                    help='sample only real generated answers, not the raw-section '
                         'drafts. Use this to review a pilot.')
    ap.add_argument('--full', action='store_true',
                    help='print whole answers, not the first 240 characters')
    ap.add_argument('--record', action='store_true',
                    help='write this run to eval_cases / eval_runs, so a canary '
                         'that starts failing can be dated')
    args = ap.parse_args()

    df = pd.read_excel(args.xlsx)
    raw = dict(zip(df.Filename, df.Content))
    # An Excel cell holds at most 32,767 characters, so the longest leaflets
    # are cut short in the workbook and every text check would miss their
    # tail. raw_text_full.json (filename -> full extracted text) overrides
    # those rows when present.
    if args.raw_json and os.path.exists(args.raw_json):
        full = json.load(open(args.raw_json, encoding='utf-8'))
        raw.update(full)
        print(f'  full text for {len(full)} long leaflet(s) from {args.raw_json}')
    index = json.load(open(args.index, encoding='utf-8')) if args.index else None

    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()
        checks, results = run_checks(cur, raw, index, overrides=args.overrides)
        if args.record:
            record(cur, results)
            conn.commit()
            print(f'\n  recorded {len(results)} canary results to eval_runs')
        if args.sample:
            sample(cur, args.sample, args.generated, args.full)

    print('\n' + '=' * 62)
    for name, items in checks.items():
        label = 'canary failures' if name == 'canary' else name
        print(f'  {label:<22} {len(items)}')
    if checks['canary']:
        print('\n  CANARY FAILURE — do not ship this build.')
        sys.exit(1)
    print('\n  Canaries pass. The other counts are review queues, not gates.')


if __name__ == '__main__':
    main()
