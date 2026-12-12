#!/usr/bin/env python3
"""
load_corpus.py — load the parsed CMI corpus and the medicine list into Postgres.

    python3 load_corpus.py --dsn postgresql://... \
        --sections cmi_sections.jsonl --medlist medlist.json

`medlist.json` is {"meds": [[display, key, generic], ...], "pairs": [[a,b], ...]}
extracted from src/utils/med-intent.js. Replace this source with NZULM once you
have access — it is authoritative, monthly-updated, CC BY, and covers far more
than 187 hand-maintained names.

Idempotent: safe to re-run.
"""

import argparse
import hashlib
import json
import re
import sys

try:
    import psycopg
except ImportError:
    sys.exit("pip install 'psycopg[binary]'")


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')


def norm(s):
    """Normalise a filename or title for matching against medicine names."""
    s = re.sub(r'\.pdf$', '', s, flags=re.I)
    s = re.sub(r'([a-z])([A-Z])', r'\1 \2', s)          # AbilifyTab -> Abilify Tab
    s = re.sub(r'[^A-Za-z0-9]+', ' ', s)
    return ' '.join(s.lower().split())


# Dose forms and packaging words that appear in filenames and must not be
# mistaken for part of a medicine name.
NOISE = {'tab', 'tabs', 'tablet', 'tablets', 'cap', 'caps', 'capsule', 'capsules',
         'inj', 'injection', 'sol', 'solution', 'oral', 'susp', 'suspension',
         'cream', 'crm', 'gel', 'ointment', 'drops', 'spray', 'inhaler', 'patch',
         'sachet', 'syrup', 'film', 'coated', 'mg', 'ml', 'new', 'presentation'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--sections', required=True)
    ap.add_argument('--medlist', required=True)
    ap.add_argument('--index', help='medsafe_index.json — tags each document with '
                                    'its dose form, so draft answers are seeded per '
                                    'FORM and an inhaler leaflet can never supply the '
                                    'dose answer for a syrup')
    ap.add_argument('--reset', action='store_true',
                    help='truncate the corpus tables first (re-running the identity '
                         'extractor changes which medicine a document belongs to, and '
                         'ON CONFLICT DO NOTHING will not update an existing row)')
    ap.add_argument('--seed-draft-answers', action='store_true',
                    help="populate `answers` with the verbatim longest section per "
                         "(medicine, intent), generated_by='raw-section'. These are NOT "
                         "answers — they are what the generator will be grounded on, so "
                         "seeding them lets validate_corpus.py test identity before any "
                         "model spend. reviewed_at stays NULL, so RLS never serves them.")
    args = ap.parse_args()

    meta = json.load(open(args.medlist, encoding='utf-8'))
    form_of = {}
    if args.index:
        for fn, v in json.load(open(args.index, encoding='utf-8')).items():
            groups = [g for g in v.get('form_groups', []) if g != 'other'] \
                     or v.get('form_groups', [])
            form_of[fn.lower()] = groups[0] if len(groups) == 1 else \
                ('multiple' if groups else 'unknown')
    rows = [json.loads(l) for l in open(args.sections, encoding='utf-8')]

    generics = sorted({g for _, _, g in meta['meds']})
    print(f'{len(rows)} parsed documents | {len(generics)} distinct generics')

    # Refuse to go further on an empty or truncated parse. --reset truncates the
    # corpus tables, so loading nothing would quietly leave an EMPTY database
    # that every downstream check then reports as fine. A short read here is
    # always a broken input file, never a real corpus.
    if len(rows) < 100:
        sys.exit(f'Only {len(rows)} documents in {args.sections} - that is a '
                 f'truncated or empty parse, not a corpus. Nothing was changed.\n'
                 f'Re-run the parser with --out (not "> file") and try again.')

    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()

        if args.index:
            # One definition of the schema change, in formulation.py.
            from formulation import DDL as FORM_DDL
            cur.execute(FORM_DDL)

        if args.reset:
            cur.execute("truncate cmi_sections, cmi_documents, answers, "
                        "medicine_names, confusable_pairs, medicines restart identity cascade")

        # ── medicines ────────────────────────────────────────────────────────
        cur.executemany(
            "insert into medicines (key, generic_name) values (%s, %s) "
            "on conflict (key) do nothing",
            [(slug(g), g.title()) for g in generics])

        cur.execute("select key, id from medicines")
        by_key = dict(cur.fetchall())

        # ── medicine_names: every brand, alias and the generic itself ────────
        names = []
        for display, key, generic in meta['meds']:
            mid = by_key.get(slug(generic))
            if not mid:
                continue
            kind = 'generic' if slug(display) == slug(generic) else 'brand'
            names.append((mid, display, kind))
        for g in generics:
            names.append((by_key[slug(g)], g.title(), 'generic'))
        cur.executemany(
            "insert into medicine_names (medicine_id, name, kind) values (%s,%s,%s) "
            "on conflict (medicine_id, name) do nothing", names)

        # ── confusable pairs ─────────────────────────────────────────────────
        pairs = []
        for a, b in meta['pairs']:
            ia, ib = by_key.get(slug(a)), by_key.get(slug(b))
            if ia and ib and ia != ib:
                pairs.append((min(ia, ib), max(ia, ib)))
        cur.executemany(
            "insert into confusable_pairs (a_id, b_id) values (%s,%s) "
            "on conflict do nothing", sorted(set(pairs)))

        # ── match each CMI document to a medicine ────────────────────────────
        # Longest name first, so "hydrochlorothiazide" wins over "thiazide".
        cur.execute("select lower(n.name), n.medicine_id from medicine_names n")
        name_map = sorted(cur.fetchall(), key=lambda r: -len(r[0]))

        # Document -> medicine comes from extract_identity.py's per-document
        # determination (`doc_generics`), NOT from re-running a fuzzy match here.
        #
        # Re-matching was actively dangerous. It scanned the opening of the
        # used_for section for any known medicine name and took the first hit,
        # so galvustab.pdf ("Galvus can be taken with metformin") was filed as
        # METFORMIN, and its 50 mg / 100 mg vildagliptin doses would have been
        # served as metformin dosing. Beriplex was filed as warfarin the same
        # way. A confidently wrong answer is far worse than a missing one.
        doc_generics = meta.get('doc_generics') or {}

        docs, matched = [], 0
        for r in rows:
            gens = doc_generics.get(r['file']) or []
            mid = next((by_key[slug(g)] for g in gens if slug(g) in by_key), None)
            matched += mid is not None
            url = ('https://www.medsafe.govt.nz/Consumers/CMI/'
                   f"{r['file'][0].lower()}/{r['file']}")
            docs.append((mid, url, r['file'],
                         hashlib.sha256(r['file'].encode()).hexdigest(),
                         r.get('chars', 0), r.get('has_placeholder', False)))

        if args.index:
            cur.executemany(
                "insert into cmi_documents "
                "(medicine_id, source_url, source_filename, source_hash, raw_text, "
                " is_stale, form_group) "
                "values (%s,%s,%s,%s,null,%s,%s) on conflict (source_url) do nothing",
                [(d[0], d[1], d[2], d[3], d[5], form_of.get(d[2].lower(), 'unknown'))
                 for d in docs])
        else:
            cur.executemany(
                "insert into cmi_documents "
                "(medicine_id, source_url, source_filename, source_hash, raw_text, is_stale) "
                "values (%s,%s,%s,%s,null,%s) on conflict (source_url) do nothing",
                [(d[0], d[1], d[2], d[3], d[5]) for d in docs])

        cur.execute("select source_filename, id from cmi_documents")
        doc_ids = dict(cur.fetchall())

        # ── sections ─────────────────────────────────────────────────────────
        secs = []
        for r in rows:
            did = doc_ids.get(r['file'])
            if not did:
                continue
            for i, (key, s) in enumerate(r.get('sections', {}).items()):
                secs.append((did, i, s['heading'][:400], key, s['body']))
        cur.executemany(
            "insert into cmi_sections (document_id, ordinal, heading, section_key, body) "
            "values (%s,%s,%s,%s,%s)", secs)

        drafts = 0
        if args.seed_draft_answers:
            cur.execute("""
                insert into answers (medicine_id, intent, lang, body, source_url,
                                     generated_by, reviewed_at, form_group)
                select distinct on (d.medicine_id, s.section_key,
                                    coalesce(d.form_group,'unknown'))
                       d.medicine_id, s.section_key, 'en', s.body, d.source_url,
                       'raw-section', null, coalesce(d.form_group,'unknown')
                from cmi_sections s
                join cmi_documents d on d.id = s.document_id
                where d.medicine_id is not null
                  and s.section_key in ('used_for','dose','side_effects')
                order by d.medicine_id, s.section_key,
                         coalesce(d.form_group,'unknown'), length(s.body) desc
                on conflict do nothing
            """)
            drafts = cur.rowcount

        conn.commit()

        print(f'  medicines        {len(generics)}')
        print(f'  medicine_names   {len(names)}')
        print(f'  confusable_pairs {len(set(pairs))}')
        print(f'  cmi_documents    {len(docs)}  ({matched} matched to a medicine, '
              f'{matched/len(docs):.0%})')
        print(f'  cmi_sections     {len(secs)}')
        if args.seed_draft_answers:
            print(f'  answers (draft)  {drafts}  <- raw section text, reviewed_at NULL')


if __name__ == '__main__':
    main()
