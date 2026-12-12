#!/usr/bin/env python3
"""
repair_identity.py - apply identity_overrides.json to the LIVE database.

Why this exists instead of just re-running the pipeline: run_pipeline.ps1 calls
load_corpus.py --reset, which truncates `answers`. There are 2,235 generated
answers in there that cost real money. So the fix comes in two halves, from one
file, so they can never disagree:

    extract_identity.py --overrides identity_overrides.json    permanent
    repair_identity.py  --overrides identity_overrides.json    right now

Run this one now; the extractor flag makes it stick through the next rebuild.

    python repair_identity.py --dsn "$dsn" --overrides identity_overrides.json
    python repair_identity.py --dsn "$dsn" --overrides identity_overrides.json --apply

WITHOUT --apply it changes nothing and prints the whole plan. That is the
default on purpose: this script re-points answers and deletes medicine rows,
and the last destructive step in this pipeline that ran before its own sanity
check left an empty database behind.

MERGES COLLIDE, AND THAT IS THE INTERESTING PART.
`answers` is UNIQUE on (medicine_id, intent, lang, form_group). Merging
Riamcinolone into Triamcinolone tries to put KenacortA10 (10 mg/mL) and
kenacorta40 (40 mg/mL) into the same injection/dose slot. Both are real, correct
answers for genuinely different products, and the key cannot hold both.

Nothing is deleted. The losing row is copied into `answers_superseded` with the
reason and the row that displaced it, so a pharmacist decides which survives
rather than an alphabetical accident. Who loses:

  - a `raw-section` DRAFT always loses to a generated answer (this UPGRADES
    three slots that generation had refused)
  - otherwise the row already on the canonical medicine stays, and the incoming
    row is parked

Idempotent: safe to re-run.
"""

import argparse
import json
import re
import sys

try:
    import psycopg
except ImportError:
    sys.exit("pip install 'psycopg[binary]'")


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



def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', (s or '').lower()).strip('-')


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
comment on table answers_superseded is
  'Answers that lost a uniqueness collision during an identity merge. Nothing '
  'here is served; it is kept so a pharmacist can compare the two candidates '
  'for a slot instead of trusting whichever one happened to win.';
"""


class Repair:
    def __init__(self, cur, apply_, index=None):
        self.cur, self.apply = cur, apply_
        # Medsafe publishes the BRAND for every CMI it hosts. Renaming a
        # document's medicine without carrying its brand across makes the
        # product unfindable: after the first pass, searching "Boostrix",
        # "Havrix", "Engerix-B", "OncoTICE", "Cosmegen" or "Kenacort-A"
        # returned nothing at all.
        self.index = {k.lower(): v.get('brands', []) for k, v in (index or {}).items()}
        self.brands_added = 0
        self.regen = 0
        self.log = []
        self.parked = 0
        self.parked_ids = set()
        self.created = []
        # A dry run must show the WHOLE plan, including the part that depends on
        # a medicine that does not exist yet. The first version returned None for
        # "would create", which silently skipped the answer moves underneath it
        # and hid the fate of twelve answers -- a dry run that under-reports is
        # worse than no dry run, because it is trusted.
        self._pseudo = 0
        self.pseudo_names = {}
        self.moved_answers = set()
        self.moved_docs = set()
        self.received = {}      # destination id -> answers it gained
        self.occupied = {}      # dry run: slot -> the row now sitting in it
        self.vacated = set()    # dry run: answers already moved out of a slot

    def register_brands(self, filename, mid):
        for b in self.index.get(filename.lower(), []):
            b = b.strip()
            if not b or mid is None:
                continue
            self.brands_added += 1
            if self.apply:
                self.cur.execute(
                    "insert into medicine_names (medicine_id, name, kind) "
                    "values (%s,%s,'brand') on conflict (medicine_id, name) do nothing",
                    (mid, b))
        if self.index.get(filename.lower()):
            self.say(f'    brands  {", ".join(self.index[filename.lower()])[:70]}')

    def say(self, s):
        self.log.append(s)
        print(s)

    # ── lookups ─────────────────────────────────────────────────────────────
    def medicine_by_name(self, name):
        self.cur.execute("select id, generic_name from medicines where key = %s",
                         (slug(name),))
        return self.cur.fetchone()

    def ensure_medicine(self, name):
        """Return the id of the medicine named `name`, creating it if absent."""
        row = self.medicine_by_name(name)
        if row:
            return row[0]
        if not self.apply:
            # Stand-in id, negative so it can never collide with a real one.
            # move_answer treats a negative destination as "brand new, therefore
            # empty, therefore nothing to collide with" -- which is exactly what
            # the real INSERT would produce.
            self._pseudo -= 1
            self.pseudo_names[self._pseudo] = name
            self.say(f'    would CREATE medicine {name!r}')
            return self._pseudo
        self.cur.execute(
            "insert into medicines (key, generic_name) values (%s, %s) returning id",
            (slug(name), name))
        mid = self.cur.fetchone()[0]
        self.cur.execute(
            "insert into medicine_names (medicine_id, name, kind) values (%s,%s,'generic') "
            "on conflict (medicine_id, name) do nothing", (mid, name))
        self.created.append(name)
        self.say(f'    CREATED medicine {name!r} (id {mid})')
        return mid

    def add_name(self, mid, name, kind='generic'):
        if not self.apply or mid is None:
            return
        self.cur.execute(
            "insert into medicine_names (medicine_id, name, kind) values (%s,%s,%s) "
            "on conflict (medicine_id, name) do nothing", (mid, name, kind))

    # ── the one operation everything else is built from ─────────────────────
    def move_answer(self, aid, to_mid, why):
        """
        Move one answer row to `to_mid`, resolving the uniqueness collision on
        (medicine_id, intent, lang, form_group) by parking the loser.
        Returns 'moved', 'parked', or 'replaced'.
        """
        self.cur.execute(
            "select intent, lang, form_group, generated_by, body, source_url, medicine_id "
            "from answers where id = %s", (aid,))
        r = self.cur.fetchone()
        if not r:
            return 'gone'
        intent, lang, form, gen_by, body, src, from_mid = r
        if from_mid == to_mid:
            return 'moved'
        if not self.apply and aid in self.vacated:
            # Already relocated earlier in this same dry run. A document fix and
            # a spelling merge can both name the same leaflet (KenacortA10 is
            # corrected by filename AND caught by the Riamcinolone alias), and
            # without this the row collides with itself and is reported parked.
            return 'moved'

        slot = (to_mid, intent, lang, form)
        if to_mid < 0:
            clash = None            # a medicine about to be created holds nothing
        else:
            self.cur.execute(
                "select id, generated_by, body, source_url from answers "
                "where medicine_id=%s and intent=%s and lang=%s and form_group=%s",
                (to_mid, intent, lang, form))
            clash = self.cur.fetchone()
            # In a dry run the database still shows the pre-move world, so a row
            # this run has already moved OUT of the slot must not be reported as
            # occupying it.
            if clash and not self.apply and clash[0] in self.vacated:
                clash = None
        # ... and a row this run has already moved INTO the slot must be, or the
        # second and third claimants on one slot look free.
        if clash is None and not self.apply and slot in self.occupied:
            clash = self.occupied[slot]

        key = f'{intent}/{form}'
        if not clash:
            if self.apply:
                self.cur.execute("update answers set medicine_id=%s where id=%s",
                                 (to_mid, aid))
            self.moved_answers.add(aid)
            self.received[to_mid] = self.received.get(to_mid, 0) + 1
            self.vacated.add(aid)
            self.occupied[slot] = (aid, gen_by, body, src)
            self.say(f'    move   {key:<26} {src.rsplit("/",1)[-1]}')
            return 'moved'

        c_id, c_gen, c_body, c_src = clash
        incoming_is_draft = (gen_by == 'raw-section') or gen_by is None
        clash_is_draft = (c_gen == 'raw-section') or c_gen is None

        if clash_is_draft and not incoming_is_draft:
            loser, l_name, winner_src = c_id, c_src, src
            verdict = 'REPLACE draft'
            keep_aid = aid
        else:
            loser, l_name, winner_src = aid, src, c_src
            verdict = 'park  '
            keep_aid = c_id

        if keep_aid == aid:
            self.received[to_mid] = self.received.get(to_mid, 0) + 1
            self.vacated.add(aid)
            self.occupied[slot] = (aid, gen_by, body, src)
            self.moved_answers.add(aid)
        self.parked_ids.add(loser)
        self.park(loser, why, winner_src, to_mid)
        if self.apply:
            self.cur.execute("delete from answers where id=%s", (loser,))
            if keep_aid == aid:
                self.cur.execute("update answers set medicine_id=%s where id=%s",
                                 (to_mid, aid))
        self.say(f'    {verdict} {key:<26} kept {winner_src.rsplit("/",1)[-1]}, '
                 f'parked {l_name.rsplit("/",1)[-1]}')
        return 'parked'

    def park(self, aid, reason, displaced_by, to_mid=None):
        self.parked += 1
        if not self.apply:
            return
        self.cur.execute("""
            -- File it under the medicine that WON the slot, not the one being
            -- dissolved. Parking `Ciclosporin` under "Ciclosporin" left 13 rows
            -- pointing at a medicine that no longer exists, so the review pack
            -- could not show what displaced them.
            insert into answers_superseded
              (answer_id, medicine_id, medicine_name, intent, lang, form_group,
               body, source_url, generated_by, reason, displaced_by)
            select a.id, coalesce(%s, a.medicine_id),
                   coalesce((select generic_name from medicines where id = %s),
                            m.generic_name),
                   a.intent, a.lang,
                   a.form_group, a.body, a.source_url, a.generated_by, %s, %s
            from answers a join medicines m on m.id = a.medicine_id
            where a.id = %s
        """, (to_mid, to_mid, reason, displaced_by, aid))

    # ── phase 1: per-document corrections ───────────────────────────────────
    def fix_document(self, filename, generic, why):
        self.cur.execute(
            "select d.id, d.medicine_id, d.source_url, m.generic_name "
            "from cmi_documents d left join medicines m on m.id = d.medicine_id "
            "where lower(d.source_filename) = lower(%s)", (filename,))
        doc = self.cur.fetchone()
        if not doc:
            self.say(f'  {filename}: NOT IN THE CORPUS - skipped')
            return
        did, old_mid, src_url, old_name = doc
        if slug(old_name or '') == slug(generic):
            self.say(f'  {filename}: already {generic} - nothing to do')
            return

        self.say(f'  {filename}: {old_name!r} -> {generic!r}')
        self.say(f'      why: {why}')
        new_mid = self.ensure_medicine(generic)

        # Move only the answers this DOCUMENT produced. A junk medicine can
        # hold answers from several unrelated leaflets (that was the whole
        # problem with `Vaccine`), and each must land on its own medicine.
        #
        # And re-pointing is NOT enough on its own. The generator was given the
        # wrong name, so it wrote it into the prose: procyclidine's answer began
        # "Available is used to treat ... Parkinson's disease". Correcting the
        # foreign key leaves that sentence sitting there. Any answer whose body
        # still says the old name is deleted so generate_answers.py rewrites it.
        if old_mid is not None:
            self.cur.execute(
                "select id, body from answers where medicine_id=%s and source_url=%s "
                "order by intent", (old_mid, src_url))
            for aid, body in self.cur.fetchall():
                if old_name and old_name.lower() in (body or '').lower() \
                        and old_name.lower() not in generic.lower():
                    self.regen += 1
                    self.say(f'    REWRITE  answer {aid} still says {old_name!r} '
                             f'- deleted for regeneration')
                    if self.apply:
                        self.cur.execute("delete from answers where id=%s", (aid,))
                    self.vacated.add(aid)
                    self.moved_answers.add(aid)
                    continue
                self.move_answer(aid, new_mid, f'{filename} re-identified as {generic}')
        self.register_brands(filename, new_mid)

        self.moved_docs.add(did)
        if self.apply:
            self.cur.execute("update cmi_documents set medicine_id=%s where id=%s",
                             (new_mid, did))

    # ── phase 2: global spelling merges ─────────────────────────────────────
    def merge(self, variant, canonical, why):
        v = self.medicine_by_name(variant)
        if not v:
            self.say(f'  {variant}: not present - nothing to merge')
            return
        v_id, v_name = v
        c_id = self.ensure_medicine(canonical)
        if c_id == v_id:
            return

        self.say(f'  {v_name!r} (id {v_id}) -> {canonical!r} (id {c_id})')
        self.say(f'      why: {why}')

        self.cur.execute("select id from answers where medicine_id=%s order by intent",
                         (v_id,))
        for (aid,) in self.cur.fetchall():
            self.move_answer(aid, c_id, f'{v_name} merged into {canonical}')

        if not self.apply:
            self.say(f'    would re-point documents and names, then drop id {v_id}')
            return

        self.cur.execute("update cmi_documents set medicine_id=%s where medicine_id=%s",
                         (c_id, v_id))
        # Keep the variant spelling SEARCHABLE. Merging the row must not make
        # "ciclosporin" stop finding anything - that would trade one bug for
        # another.
        self.cur.execute(
            "insert into medicine_names (medicine_id, name, kind) "
            "select %s, n.name, n.kind from medicine_names n where n.medicine_id=%s "
            "on conflict (medicine_id, name) do nothing", (c_id, v_id))
        self.add_name(c_id, v_name, 'generic')
        self.cur.execute("delete from medicine_names where medicine_id=%s", (v_id,))
        self.cur.execute("update confusable_pairs set a_id=%s where a_id=%s", (c_id, v_id))
        self.cur.execute("update confusable_pairs set b_id=%s where b_id=%s", (c_id, v_id))
        self.cur.execute("delete from confusable_pairs where a_id = b_id")
        self.cur.execute("delete from medicines where id=%s", (v_id,))
        self.say(f'    merged; {variant!r} kept as a searchable alias')

    def drop_named(self, spec):
        for name, why in spec.items():
            if name.startswith('_'):
                continue
            row = self.medicine_by_name(name)
            if not row:
                continue
            mid = row[0]
            self.cur.execute(
                "select (select count(*) from cmi_documents where medicine_id=%s), "
                "       (select count(*) from answers where medicine_id=%s)", (mid, mid))
            docs, ans = self.cur.fetchone()
            if docs or ans:
                self.say(f'  {name!r}: NOT empty ({docs} docs, {ans} answers) - refusing')
                continue
            self.say(f'  {"drop" if self.apply else "would drop"} {name!r} - {why}')
            if self.apply:
                self.cur.execute("delete from medicine_names where medicine_id=%s", (mid,))
                self.cur.execute("delete from confusable_pairs where a_id=%s or b_id=%s",
                                 (mid, mid))
                self.cur.execute("delete from medicines where id=%s", (mid,))

    def sweep_retired(self, names):
        """
        Delete every answer that still SPEAKS as a retired medicine.

        This has to be its own pass. The first version only checked answers
        belonging to a document being re-identified right now, so on the second
        run every already-corrected document reported 'nothing to do' and
        skipped the check -- leaving 'Available is used to treat ... Parkinson's
        disease' sitting under Procyclidine through two clean validation runs.
        A property of the TEXT cannot be checked as a side effect of moving a
        row.
        """
        self.cur.execute("""select a.id, a.body, m.generic_name, a.intent,
                                  (select string_agg(lower(n.name), ' | ') from medicine_names n
                                    where n.medicine_id = m.id)
                           from answers a join medicines m on m.id = a.medicine_id
                           where a.generated_by is not null
                             and a.generated_by <> 'raw-section'""")
        for aid, body, gname, intent, own in self.cur.fetchall():
            # A retired word inside the medicine's OWN brand ("DuoResp Spiromax
            # is inhaled...") is the product's name, not a junk identity.
            hits = [h for h in names_in_subject_position(body, names)
                    if h.lower() not in (gname or '').lower()
                    and h.lower() not in (own or '')]
            if not hits:
                continue
            self.regen += 1
            self.say(f'  {"delete" if self.apply else "would delete"} answer {aid} '
                     f'({gname} / {intent}) - speaks as {hits[0]!r}')
            if self.apply:
                self.cur.execute("delete from answers where id=%s", (aid,))

    # ── phase 3: sweep the emptied junk rows ────────────────────────────────
    def drop_if_empty(self, names):
        for n in names:
            row = self.medicine_by_name(n)
            if not row:
                continue
            mid = row[0]
            # A dry run has written nothing, so the database still shows every
            # document and answer attached. Discount the ones this run has
            # already planned to move, or the sweep reports eight medicines as
            # un-droppable when in fact all eight would be empty by now.
            gone_d = list(self.moved_docs) or [-1]
            gone_a = list(self.moved_answers | self.parked_ids) or [-1]
            self.cur.execute(
                "select (select count(*) from cmi_documents "
                "         where medicine_id=%s and id <> all(%s)), "
                "       (select count(*) from answers "
                "         where medicine_id=%s and id <> all(%s))",
                (mid, gone_d, mid, gone_a))
            docs, ans = self.cur.fetchone()
            if docs or ans:
                self.say(f'  {n!r}: still holds {docs} document(s) and {ans} answer(s) '
                         f'- KEPT, look at it by hand')
                continue
            if not self.apply:
                self.say(f'  would drop empty medicine {n!r}')
                continue
            if self.apply:
                self.cur.execute("delete from medicine_names where medicine_id=%s", (mid,))
                self.cur.execute("delete from confusable_pairs where a_id=%s or b_id=%s",
                                 (mid, mid))
                self.cur.execute("delete from medicines where id=%s", (mid,))
            self.say(f'  dropped empty medicine {n!r}')

    # ── phase 4: names that must find several medicines ─────────────────────
    def add_search_names(self, spec):
        """
        `search_names` in the overrides: an ingredient name that must keep
        finding every medicine containing it. Ethinylestradiol stopped finding
        anything once its single-ingredient row was emptied into the four
        combined pills; an alias can only point at one medicine.
        """
        for name, gens in spec.items():
            if name.startswith('_'):
                continue
            for g in gens:
                row = self.medicine_by_name(g)
                if not row:
                    self.say(f'  {name!r}: target {g!r} does not exist - skipped')
                    continue
                self.cur.execute("select 1 from medicine_names where medicine_id=%s "
                                 "and lower(name)=lower(%s)", (row[0], name))
                if self.cur.fetchone():
                    continue
                self.say(f'  {"add" if self.apply else "would add"} {name!r} -> {g!r}')
                self.add_name(row[0], name, 'alias')

    # ── brand_moves: a brand on the wrong medicine, moved by hand ───────────
    def move_brands(self, spec):
        for name, m in spec.items():
            if name.startswith('_'):
                continue
            dst = self.medicine_by_name(m['to'])
            if not dst:
                self.say(f'  {name!r}: target {m["to"]!r} does not exist - skipped')
                continue
            froms = m['from'] if isinstance(m['from'], list) else [m['from']]
            srcs = []
            for f in froms:
                src = self.medicine_by_name(f)
                if src:
                    self.cur.execute("select 1 from medicine_names where medicine_id=%s and name=%s",
                                     (src[0], name))
                    if self.cur.fetchone():
                        srcs.append((src[0], f))
            self.cur.execute("select 1 from medicine_names where medicine_id=%s and name=%s",
                             (dst[0], name))
            on_dst = self.cur.fetchone() is not None
            if not srcs and on_dst:
                continue
            self.say(f'  {"move" if self.apply else "would move"} brand {name!r}: '
                     f'{"off " + ", ".join(repr(f) for _, f in srcs) + " " if srcs else ""}-> {m["to"]!r}')
            if self.apply:
                self.cur.execute("insert into medicine_names (medicine_id, name, kind) values (%s,%s,'brand') "
                                 "on conflict (medicine_id, name) do nothing", (dst[0], name))
                for sid, _ in srcs:
                    self.cur.execute("delete from medicine_names where medicine_id=%s and name=%s",
                                     (sid, name))

    # ── phase 5: brands left behind on the medicine a leaflet moved away from ─
    def sweep_stale_brands(self):
        """
        register_brands() ADDS a leaflet's Medsafe brands to its new medicine
        but never took them off the old one. So Kivexa (abacavir + lamivudine)
        still found plain Abacavir after the leaflet moved to the combination.

        Medsafe's index says which leaflet each brand belongs to. A brand name
        sitting on a medicine that holds none of that brand's leaflets, while
        another medicine does, is stale: remove it there and make sure it is on
        the right one. Brands the index does not know (from the seed list) are
        left alone - there is no evidence to move them on.

        Reads the database as it stands, so on a dry run it shows the state
        BEFORE this run's document moves. Run it again after --apply.
        """
        from collections import defaultdict
        self.cur.execute("select source_filename, medicine_id from cmi_documents "
                         "where medicine_id is not null")
        owners = defaultdict(set)
        for fn, mid in self.cur.fetchall():
            for b in self.index.get((fn or '').lower(), []):
                if b.strip():
                    owners[b.strip().lower()].add(mid)
        self.cur.execute("""select n.id, n.medicine_id, n.name, m.generic_name
                            from medicine_names n join medicines m on m.id = n.medicine_id
                            where n.kind = 'brand' order by n.name""")
        moved = 0
        for nid, mid, name, gen in self.cur.fetchall():
            right = owners.get(name.strip().lower())
            if not right or mid in right:
                continue
            self.cur.execute("select generic_name from medicines where id = any(%s) order by 1",
                             (list(right),))
            targets = [r[0] for r in self.cur.fetchall()]
            self.say(f'  {"move" if self.apply else "would move"} brand {name!r}: '
                     f'off {gen!r} -> {", ".join(targets)}')
            moved += 1
            if self.apply:
                for t in right:
                    self.cur.execute(
                        "insert into medicine_names (medicine_id, name, kind) "
                        "values (%s,%s,'brand') on conflict (medicine_id, name) do nothing",
                        (t, name))
                self.cur.execute("delete from medicine_names where id=%s", (nid,))
        self.say(f'  stale brands: {moved}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--overrides', default='identity_overrides.json')
    ap.add_argument('--index', help='medsafe_index.json - carries each corrected '
                                    "document's official brand names across to its "
                                    'new medicine, so the product stays searchable')
    ap.add_argument('--apply', action='store_true',
                    help='actually write. Without it this is a dry run and the '
                         'transaction is rolled back.')
    args = ap.parse_args()

    ov = json.load(open(args.overrides, encoding='utf-8'))
    index = json.load(open(args.index, encoding='utf-8')) if args.index else {}
    docs = ov.get('documents', {})
    aliases = ov.get('aliases', {})

    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()
        if args.apply:
            cur.execute(PARK_DDL)

        r = Repair(cur, args.apply, index)
        mode = 'APPLYING' if args.apply else 'DRY RUN - nothing will be written'
        print(f'== {mode} ==\n')

        # Remember what each corrected document used to be called, so the now
        # empty junk medicines can be swept afterwards.
        before = {}
        for fn in docs:
            cur.execute("select m.generic_name from cmi_documents d "
                        "join medicines m on m.id=d.medicine_id "
                        "where lower(d.source_filename)=lower(%s)", (fn,))
            row = cur.fetchone()
            if row:
                before[row[0]] = True

        print('-- documents re-identified ------------------------------------')
        for fn, spec in docs.items():
            r.fix_document(fn, spec['generic'], spec['why'])

        if ov.get('brand_moves'):
            print('\n-- brands moved by hand ---------------------------------------')
            r.move_brands(ov['brand_moves'])

        print('\n-- spellings merged ------------------------------------------')
        for variant, spec in aliases.items():
            r.merge(variant, spec['canonical'], spec['why'])

        retired = (ov.get('retired_names') or {}).get('names') or []
        if retired:
            print('\n-- answers still speaking as a retired medicine ---------------')
            r.sweep_retired(retired)

        print('\n-- emptied medicines swept -----------------------------------')
        r.drop_if_empty(sorted(before))
        if ov.get('drop_medicines'):
            r.drop_named(ov['drop_medicines'])

        if ov.get('search_names'):
            print('\n-- search names (one name, several medicines) ----------------')
            r.add_search_names(ov['search_names'])

        print('\n-- brands left on a medicine their leaflet moved away from ---')
        r.sweep_stale_brands()

        print('\n-- result ----------------------------------------------------')
        cur.execute("select count(*) from medicines")
        print(f'  medicines            {cur.fetchone()[0]}')
        cur.execute("select count(*) from answers "
                    "where generated_by is not null and generated_by <> 'raw-section'")
        print(f'  generated answers    {cur.fetchone()[0]}')
        cur.execute("select count(*) from cmi_documents where medicine_id is not null")
        print(f'  documents matched    {cur.fetchone()[0]}')
        print(f'  answers parked       {r.parked}   <- read these before review')
        print(f'  answers to rewrite   {r.regen}   <- deleted; they named the wrong medicine')
        print(f'  brand names added    {r.brands_added}')

        # Anything now holding documents but no generated answer needs a
        # generation pass. Splitting `Vaccine` creates exactly this.
        cur.execute("""
            select m.generic_name, count(distinct d.id)
            from medicines m join cmi_documents d on d.medicine_id = m.id
            where not exists (select 1 from answers a where a.medicine_id = m.id
                              and a.generated_by is not null
                              and a.generated_by <> 'raw-section')
            group by 1 order by 1
        """)
        gaps = cur.fetchall()
        pending = [(n, 1) for pid, n in r.pseudo_names.items()
                   if not r.received.get(pid)]
        if pending:
            gaps = sorted(set(gaps) | set(pending))
        if gaps:
            print(f'\n  {len(gaps)} medicine(s) have documents but no generated answer:')
            for n, c in gaps[:15]:
                print(f'    {n:<44} {c} doc(s)')
            print('  -> re-run generate_answers.py; it reads sections, not drafts,')
            print('     so it will pick these up with no extra flags.')

        if args.apply:
            conn.commit()
            print('\nCOMMITTED.')
        else:
            conn.rollback()
            print('\nRolled back. Re-run with --apply to write.')


if __name__ == '__main__':
    main()
