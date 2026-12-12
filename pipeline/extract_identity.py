#!/usr/bin/env python3
"""
extract_identity.py — derive a brand -> generic map from the CMI corpus itself.

The app ships a hand-maintained list of 187 names covering 130 generics — an
average of 1.4 names per medicine, which is why typing "Zyrtec" finds nothing.
NZULM is the right long-term source, but the CMI corpus already states its own
medicine identity, so most of the map can be recovered from the text.

Three passes, highest confidence first:

  1. Explicit statements — "Loniten contains the active ingredient minoxidil",
     "The active ingredient in X is Y". Unambiguous.
  2. Header block — CMI leaflets open with the brand, then the active
     ingredient: "KEYTRUDA®" / "pembrolizumab". Accepted only when the
     candidate is already a known generic (from pass 1 or the seed list), or
     it carries an unmistakable drug-name suffix.
  3. Seed list — the app's existing 187 names.

    python3 extract_identity.py --xlsx medsafe_CMI_combined.xlsx \
        --seed medlist.json --out medlist_enriched.json

Output is the same shape as medlist.json, so load_corpus.py takes it directly.
"""

import argparse
import json
import re
import sys
from collections import defaultdict

try:
    import pandas as pd
except ImportError:
    sys.exit("pip install pandas openpyxl")

# Two tiers, because one tier cannot be both safe and useful.
#
# STRONG stems are WHO INN class stems. Nothing in ordinary English ends in
# "-sartan" or "-tinib", so a strong stem is accepted on its own.
STRONG_INN = re.compile(
    r'(cillin|mycin|micin|oxacin|cycline|azole|conazole|prazole|sartan|pril|'
    r'olol|statin|tidine|triptan|dipine|parin|gliptin|gliflozin|glitazone|'
    r'setron|vastatin|mab|zumab|ximab|umab|nib|tinib|ciclib|parib|cept|'
    r'vir|navir|ciclovir|tide|glutide|relix|golix|lix|afil|dronate|prost|'
    # Stems whose absence let a WRONG name win. linezolid is "-zolid"
    # (oxazolidinone); it failed every test, so ZyvoxInj.pdf fell through to the
    # interaction list further down the page and was filed under a fabricated
    # medicine called "Amitriptyline Clomipramine".
    r'zolid|bactam|penem|platin|taxel|tecan|rubicin|mustine|ostat|parin|'
    r'caine|barbital|azepam|azolam|peridol|pramine|triptyline|oxetine|'
    r'thiazide|semide|sulfate|sulphate|tartrate|maleate|besylate|mesylate|'
    r'hydrochloride|hydrobromide|sodium|potassium|calcium)$', re.I)

# BROAD endings are shared with ordinary English — "again" ends in "-in",
# "control" in "-ol". A candidate that only has one of these is accepted ONLY
# if something independent corroborates it (see accept_generic below).
BROAD_INN = re.compile(r'(ine|ol|one|ide|ate|in|am|an|il|ib|ax|ir|pam|done|fen)$', re.I)

INN_SUFFIX = STRONG_INN                       # back-compat for looks_generic


# Words that begin or end a captured phrase when the regex ran past the name
# into the surrounding sentence. Kept separate from STOPWORDS because these are
# only ever *trimmed*, never used to reject outright.
EDGE_WORDS = set(
    'called known also each in on at to from its it name names generic brand '
    'contains containing content active ingredient ingredients is are the a an '
    'and or of for with this that disease condition'.split())


def trim_name(s):
    """
    Strip leading/trailing sentence debris from a captured name.

      "Each Contains Ambrisentan" -> "ambrisentan"
      "G Testosterone"            -> "testosterone"   (list-marker letter)
      "In Paget S Disease"        -> "paget"          (then rejected downstream)

    A single letter at either edge is always debris: no NZ medicine name is one
    letter, and bullet markers ("g)", "S.") survive PDF extraction as one.
    """
    words = [w for w in (s or '').lower().split() if w]
    while words and (words[0] in EDGE_WORDS or len(words[0]) == 1):
        words.pop(0)
    while words and (words[-1] in EDGE_WORDS or len(words[-1]) == 1):
        words.pop()
    return ' '.join(words)


# Words that legitimately END a medicine name: salts, hydrates, and the
# biologic qualifiers. Anything else trailing a captured name is debris.
NAME_TAIL_OK = {
    'acid', 'oxide', 'chloride', 'carbonate', 'acetate', 'citrate', 'phosphate',
    'succinate', 'fumarate', 'maleate', 'tartrate', 'besylate', 'besilate',
    'mesylate', 'sulfate', 'sulphate', 'hydrochloride', 'hydrobromide',
    'sodium', 'potassium', 'calcium', 'magnesium', 'monohydrate', 'dihydrate',
    'alfa', 'beta', 'gamma', 'pegol', 'rch', 'anhydrous',
}


def trim_generic_tail(s, known):
    """
    Drop trailing words that cannot end a medicine name.

    Many CMI PDFs are two-column, and PyMuPDF reads a visual line straight
    across both columns. So "Phentermine Lupin contains the active ingredient
    phentermine hydrochloride" comes out with the right column's text welded on
    the end, and the captured generic was "phentermine hydrochloride wheezing".
    The debris is always at the tail, and a real name ends in an INN stem, a
    salt, or a biologic qualifier.
    """
    words = (s or '').split()
    while len(words) > 1:
        w = words[-1]
        if w in NAME_TAIL_OK or w in known or STRONG_INN.search(w):
            break
        words.pop()
    return ' '.join(words)


# Trailing tokens that describe the PACK, not the product: strengths, units,
# dose forms. Safe to strip, because "Alphamox 125" and "Alphamox" are the same
# medicine.
PACK_TOKEN = re.compile(
    r'^(\d+([.,]\d+)?|mg|mcg|g|ml|l|iu|%|w/v|w/w|tablets?|capsules?|caplets?|'
    r'injections?|inhalers?|aerosol|solution|suspension|syrup|cream|ointment|'
    r'gel|drops?|spray|patch|sachets?|powder|lozenges?|pessar\w*|suppositor\w*|'
    r'oral|topical|eye|ear|nasal|film|coated|modified|controlled|extended|'
    r'release|sterile|concentrate|for|and|&|with|in|the)$', re.I)


def strip_pack_words(b):
    """
    "Alphamox 125 Tablets"  -> "Alphamox"
    "Nurofen Plus"          -> "Nurofen Plus"   (NOT "Nurofen")

    The distinction matters and is a real safety issue: Nurofen is ibuprofen,
    Nurofen Plus is ibuprofen AND codeine. Trimming to the first word made
    "Nurofen" resolve to codeine. Only pack and strength words are removed;
    a product differentiator ("Plus", "Forte", "Night") is part of the name.
    """
    words = b.split()
    while len(words) > 1 and PACK_TOKEN.match(words[-1]):
        words.pop()
    return ' '.join(words)


def official_brands(idx, filename, parsed_brand, title):
    """
    The brand names for a document.

    Medsafe's index is authoritative: if it lists this file, those ARE the
    brands and nothing read out of the PDF text is admitted. Only when Medsafe
    does not list the file (a leaflet withdrawn since, or renamed) do we fall
    back on the parsed brand, and then only if the filename or title
    corroborates it.
    """
    listed = idx.get((filename or '').lower())
    if listed:
        out = []
        for b in listed:
            b = re.sub(r'[®™]', '', b or '').strip()
            b = re.sub(r'\(.*?\)', ' ', b)
            b = ' '.join(b.split())
            for cand in (b, strip_pack_words(b)):
                cand = cand.strip(' -,')
                if len(cand) >= 3 and is_valid_name(cand) and cand not in out:
                    out.append(cand)
        return out
    b = parsed_brand
    if b and len(b) >= 3 and is_valid_name(b) and corroborated(b, filename, title):
        return [b]
    return []


def corroborated(name, filename, header):
    """
    A BRAND must appear somewhere independent of the sentence it was read from
    — the filename or the leaflet's own header block. This is the same
    assertion validate_corpus.py makes after the fact, moved to write time.

    It is what stops "Infection" being filed as a brand of fluorometholone,
    and "The Small Intestine" as a medicine at all. Generics are deliberately
    exempt: Cabometyx.pdf never spells "cabozantinib" in its filename, and
    that match is correct.
    """
    n = re.sub(r'[^a-z0-9]', '', (name or '').lower())
    if len(n) < 3:
        return False
    return n in re.sub(r'[^a-z0-9]', '', (filename or '').lower()) \
        or n in re.sub(r'[^a-z0-9]', '', (header or '').lower())


# Document frequency of every word in the corpus, filled in by main(). A
# medicine name is RARE: "cabozantinib" appears in 2 of 1,404 leaflets, while
# "wheezing", "certain", "available", "human" and "brain" appear in hundreds.
# This is the signal that separates a drug name from prose without needing a
# dictionary — and unlike a dictionary it does not reject "aspirin".
DOC_FREQ = {}
PROSE_DF = 0.15


def is_prose_word(w):
    return DOC_FREQ.get(w, 0) > PROSE_DF


def looks_like_drug_name(name, known, filename='', header=''):
    """
    A generic is accepted when it is already known, carries a STRONG INN stem,
    or carries a broad ending AND is corroborated by the filename or title.

    That last clause is the one that matters. "Again" (from dulcolax.pdf) and
    "Paget" (from aclasta.pdf) both end in a broad INN ending and were filed as
    medicines; neither appears in its own filename or title, so neither
    survives. "Sofosbuvir" from HarvoniTab.pdf does not appear there either,
    but "-vir" is a strong stem, so it does.
    """
    n = (name or '').lower().strip()
    if not n:
        return False
    if n in known:
        return True
    words = n.split()
    if any(w in ('acid', 'oxide', 'chloride', 'carbonate') for w in words):
        return True                       # folic acid, zinc oxide, ...
    if any(STRONG_INN.search(w) for w in words):
        return True
    if any(BROAD_INN.search(w) for w in words):
        # Corroborate word by word, not as a whole phrase: the source says
        # "abiraterone acetate" while the file is AbirateroneDevatis.pdf, and
        # requiring the salt to match too would reject a correct identity.
        if all(is_prose_word(w) for w in words):
            return False              # every word is common prose: not a name
        return corroborated(n, filename, header) or \
            any(corroborated(w, filename, header) for w in words if len(w) >= 5)
    return False

EXPLICIT = [
    # "X contains the active ingredient(s) Y"
    re.compile(r'([A-Z][A-Za-z0-9®™\'\-/\. ]{2,60}?)\s+contains?\s+(?:the\s+)?'
               r'active\s+ingredients?\s*[:\-]?\s*([^\n.;]{3,120})', re.I),
    # "The active ingredient in X is Y"
    re.compile(r'active\s+ingredients?\s+in\s+([A-Za-z0-9®™\'\-/\. ]{2,60}?)\s+'
               r'(?:is|are)\s+([^\n.;]{3,120})', re.I),
    # "Active ingredient(s): Y" on its own line
    re.compile(r'^\s*active\s+ingredients?\s*[:\-]\s*([^\n.;]{3,120})$', re.I | re.M),
]

NOISE_WORDS = re.compile(
    r'\b(tell your doctor|this leaflet|consumer medicine|information|tablets?|'
    r'capsules?|injection|solution|suspension|cream|ointment|inhaler|read this)\b', re.I)

# Ordinary English that should never appear in a medicine name. A regex that
# grabs too much produces entries like "Questions About Why Setrona Has Been"
# — and in a medicines app a bogus name can route a query to the wrong drug,
# so both sides of every pair are validated before it is kept.
STOPWORDS = set(
    'the a an and or of for with your you it is are was were be been being has have had '
    'this that these those about why what when how do does did if not no tell ask read '
    'leaflet medicine medicines information question questions doctor pharmacist nurse '
    'take taking taken use used using contains contain containing active ingredient '
    'ingredients new zealand consumer please carefully start starting before after while '
    'other others any all more most some such which belongs class similar hormone '
    'important understand risks person severe disease only should caution may can'.split())


def is_valid_name(name):
    """True if `name` could plausibly be a medicine or brand name."""
    words = [w for w in re.split(r'[^A-Za-z0-9]+', (name or '').lower()) if w]
    if not words or len(words) > 4:
        return False
    if len(''.join(words)) < 3:
        return False
    stops = sum(1 for w in words if w in STOPWORDS)
    # Any two stopwords, or a stopword in a one/two-word name, means the regex
    # captured running prose rather than a name.
    if stops >= 2 or (stops and len(words) <= 2):
        return False
    return True


def clean_name(s):
    s = re.sub(r'[®™]', '', s or '')
    s = re.sub(r'\((.*?)\)', ' ', s)                    # drop parentheticals
    s = re.sub(r'\b\d+([.,]\d+)?\s*(mg|mcg|g|ml|iu|%)\b', ' ', s, flags=re.I)
    s = re.sub(r'\b(tablets?|capsules?|injection|inj|oral|solution|suspension|'
               r'cream|gel|ointment|drops|spray|inhaler|patch|sachets?|syrup|'
               r'film[- ]coated|modified[- ]release|controlled[- ]release|'
               r'extended[- ]release|xr|sr|cd|ec)\b', ' ', s, flags=re.I)
    s = re.sub(r'[^A-Za-z0-9\'\-/ ]', ' ', s)
    return ' '.join(s.split()).strip(' -/')


SALT_ONLY = {'hydrochloride','sodium','potassium','calcium','sulfate','sulphate',
             'tartrate','maleate','besylate','mesylate','citrate','acetate','phosphate',
             'succinate','fumarate','monohydrate','dihydrate','hydrobromide','nitrate'}


def split_generics(s, known=()):
    """'levodopa/carbidopa' or 'A and B' -> ['levodopa', 'carbidopa']"""
    parts = re.split(r'\s*(?:/|\+|,| and | with | or )\s*', s, flags=re.I)
    out = []
    for x in parts:
        p = trim_generic_tail(trim_name(clean_name(x)), known)
        if not (2 < len(p) < 45) or not is_valid_name(p):
            continue
        # "Hydrochloride" alone is a salt, not a medicine. Seen matching
        # AdiramedicaPromethazine.pdf and AgrylinShire.pdf to a generic called
        # "Hydrochloride".
        if p in SALT_ONLY:
            continue
        out.append(p)
    return out


def looks_generic(name, known, filename='', header=''):
    n = name.lower().strip()
    if n in known:
        return True
    if len(n.split()) > 3 or len(n) < 5:
        return False
    return looks_like_drug_name(n, known, filename, header)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--xlsx', required=True)
    ap.add_argument('--seed')
    ap.add_argument('--pdfmeta', help='pdf_meta.json from pdf_metadata.py — used '
                                      'ONLY to corroborate an identity read from '
                                      'the text, never as a source of one (a PDF '
                                      'can inherit another product\'s title from '
                                      'its authoring template)')
    ap.add_argument('--index', help='medsafe_index.json — Medsafe\'s own brand list, '
                                    'which is authoritative and overrides any brand '
                                    'guessed from the leaflet text')
    ap.add_argument('--overrides', help='identity_overrides.json - hand-corrected '
                                        'identities, applied LAST so they win over '
                                        'everything the extractor decided. The only '
                                        'place a human judgement about document '
                                        'identity is allowed to live, so that it '
                                        'survives a rebuild.')
    ap.add_argument('--out', required=True)
    args = ap.parse_args()

    df = pd.read_excel(args.xlsx)
    seed = json.load(open(args.seed, encoding='utf-8')) if args.seed else {'meds': [], 'pairs': []}
    # Medsafe publishes the brand for every CMI it hosts. Where that exists it
    # replaces the brand we would otherwise read off line 1 of the PDF — which
    # is how "Infection" became a brand of fluorometholone.
    pmeta = {}
    if args.pdfmeta:
        for fn, rec in json.load(open(args.pdfmeta, encoding='utf-8')).items():
            pmeta[fn.lower()] = ' '.join(rec.values())

    idx = {}
    if args.index:
        raw_idx = json.load(open(args.index, encoding='utf-8'))
        for fn, v in raw_idx.items():
            idx[fn.lower()] = v.get('brands', [])
    known = {g.lower() for _, _, g in seed['meds']}

    # Document frequency, computed once over the whole corpus (see DOC_FREQ).
    df_counts = defaultdict(int)
    for _, r in df.iterrows():
        for w in set(re.findall(r"[a-z]{3,}", str(r.Content).lower())):
            df_counts[w] += 1
    DOC_FREQ.update({w: c / len(df) for w, c in df_counts.items()})

    brand_to_gen = defaultdict(set)
    doc_gen = {}
    stats = dict(explicit=0, header=0, seed=0, none=0, override=0)

    # ── pass 1: explicit statements ─────────────────────────────────────────
    for _, r in df.iterrows():
        text = str(r.Content)[:8000]
        hlines = [l for l in text.split('\n') if l.strip()]
        header = '\n'.join(hlines[:12] + idx.get(r.Filename.lower(), [])
                            + [pmeta.get(r.Filename.lower(), '')])
        title = '\n'.join(hlines[:3])         # brand corroboration: strict
        found = None
        for i, rx in enumerate(EXPLICIT):
            m = rx.search(text)
            if not m:
                continue
            if i == 2:                                   # "Active ingredient: Y"
                brand, gen_raw = '', m.group(1)
            else:
                brand, gen_raw = m.group(1), m.group(2)
            if NOISE_WORDS.search(gen_raw):
                continue
            gens = split_generics(gen_raw, known)
            if not gens:
                continue
            found = (trim_name(clean_name(brand)), gens)
            break
        if found:
            b, gens = found
            gens = [g for g in gens if looks_like_drug_name(g, known, r.Filename, header)]
            if not gens:
                found = None
        if found:
            b, gens = found
            doc_gen[r.Filename] = gens
            for b2 in official_brands(idx, r.Filename, b, title):
                for g in gens:
                    brand_to_gen[b2.lower()].add(g)
            # Only HIGH-confidence names join the trusted vocabulary. A name
            # accepted because it appeared in a title is good enough for that
            # one document, but promoting it to `known` makes it self-
            # justifying everywhere else: that is how "wheezing", read out of a
            # two-column leaflet, became a medicine in its own right.
            known.update(g for g in gens
                         if any(STRONG_INN.search(w) for w in g.split())
                         or corroborated(g, r.Filename, ''))
            stats['explicit'] += 1

    # ── pass 2: header block, validated against the vocabulary from pass 1 ──
    for _, r in df.iterrows():
        if r.Filename in doc_gen:
            continue
        lines = [l.strip() for l in str(r.Content).split('\n')[:12] if l.strip()]
        lines = [l for l in lines
                 if not re.match(r'^(new zealand )?consumer medicine', l, re.I)
                 and not re.match(r'^what is in this leaflet', l, re.I)
                 and len(l) < 70]
        header = '\n'.join(lines + idx.get(r.Filename.lower(), [])
                            + [pmeta.get(r.Filename.lower(), '')])
        title = '\n'.join(lines[:3])
        brand = trim_name(clean_name(lines[0])) if lines else ''
        gen = None
        for l in lines[1:6]:
            # Skip enumerations. "(e.g. amitriptyline, clomipramine," is how
            # ZyvoxInj.pdf came to be filed under a fabricated medicine called
            # "Amitriptyline Clomipramine" -- that line is the leaflet's
            # tricyclic-antidepressant INTERACTION list, not its identity.
            #
            # Breaking at the first prose line was the obvious fix and it was
            # wrong: Abilify's line 1 is "5mg, 10mg, 15mg, 20mg & 30mg tablet"
            # and its generic sits on line 2, so stopping at prose cost 245
            # correct identities to save one wrong one.
            if re.search(r'\be\.?\s?g\.?\b|^\s*\(|^\s*(such as|including)\b',
                         l, re.I):
                continue
            cand = clean_name(l)
            for piece in split_generics(cand, known):
                if looks_generic(piece, known, r.Filename, header):
                    gen = piece
                    break
            if gen:
                break
        if gen:
            doc_gen[r.Filename] = [gen]
            for b2 in official_brands(idx, r.Filename, brand, title):
                if b2.lower() != gen:
                    brand_to_gen[b2.lower()].add(gen)
            stats['header'] += 1
        else:
            stats['none'] += 1

    # ── pass 3: hand-corrected identities ───────────────────────────────────
    # Applied LAST, so an override beats both passes above. Two kinds:
    #
    #   documents  this leaflet is about this generic, whatever the text says.
    #              Kemadrin.pdf read as "Available"; oncotice.pdf as "Investigate".
    #   aliases    this spelling should not exist. Applied globally, so the
    #              British "Oestradiol" and the OCR artefact "Riamcinolone" fold
    #              into one medicine everywhere they appear rather than being
    #              re-merged in the database after every rebuild.
    #
    # Overrides deliberately SKIP looks_like_drug_name(). A human has already
    # made the call; re-validating it would just reject the ones that needed
    # correcting most ("BCG" is three letters and no INN stem).
    ov_docs, ov_alias, ov_drop = {}, {}, set()
    if args.overrides:
        _ov = json.load(open(args.overrides, encoding='utf-8'))
        ov_docs = {k.lower(): v['generic'] for k, v in _ov.get('documents', {}).items()}
        ov_alias = {k.lower(): v['canonical'] for k, v in _ov.get('aliases', {}).items()}
        ov_drop = {k.lower() for k in _ov.get('drop_medicines', {}) if not k.startswith('_')}

    n_doc = 0
    for fn in list(df.Filename):
        g = ov_docs.get(str(fn).lower())
        if g and doc_gen.get(fn) != [g.lower()]:
            doc_gen[fn] = [g.lower()]
            n_doc += 1
            # Carry the leaflet's OFFICIAL brands across with it. Correcting the
            # generic without this makes the product unfindable -- after the
            # first repair pass, "Boostrix", "Havrix", "Engerix-B", "OncoTICE",
            # "Cosmegen" and "Kenacort-A" matched nothing at all, because the
            # brand was still attached to the junk medicine that just went away.
            for b in idx.get(str(fn).lower(), []):
                if b.strip():
                    brand_to_gen[b.strip().lower()].add(g.lower())

    def _canon(g):
        return ov_alias.get(g.lower(), g).lower()

    n_alias = 0
    for fn, gens in doc_gen.items():
        c = [_canon(g) for g in gens]
        n_alias += c != [g.lower() for g in gens]
        doc_gen[fn] = c
    for b in list(brand_to_gen):
        brand_to_gen[b] = {_canon(g) for g in brand_to_gen[b]}
    # The wrong spelling stays a NAME on the right medicine, so a reader who
    # types "ciclosporin" still finds it. Merging must not create a dead search.
    for wrong, right in ov_alias.items():
        brand_to_gen[wrong].add(right.lower())
    # search_names: an ingredient name that must find EVERY medicine containing
    # it, e.g. Ethinylestradiol -> the four combined pills, once no medicine of
    # that name exists on its own. An alias can only point at one medicine.
    if args.overrides:
        for name, gens in (_ov.get('search_names') or {}).items():
            if name.startswith('_'):
                continue
            brand_to_gen[name.lower()].update(_canon(g) for g in gens)

    stats['override'] = n_doc

    # ── merge with the seed list ────────────────────────────────────────────
    for display, _key, generic in seed['meds']:
        # canonical spelling, or an aliased shell (Codeine, Metformin...) is
        # re-created by the seed list on every rebuild
        brand_to_gen[display.lower()].add(_canon(generic))
        stats['seed'] += 1

    # Medicines that must not exist at all. `Passes` and `Kemadrin` were both
    # generics in their own right, and `Passes` held the Kemadrin BRAND, so a
    # search for Kemadrin returned a medicine called Passes.
    for d in ov_drop:
        brand_to_gen.pop(d, None)
        for b in list(brand_to_gen):
            brand_to_gen[b] = {g for g in brand_to_gen[b] if g.lower() != d}
            if not brand_to_gen[b]:
                del brand_to_gen[b]

    # search_names again: a name that is also a dropped medicine (Metoprolol,
    # Tenofovir) was just popped by the drop above.
    if args.overrides:
        for name, gens in (_ov.get('search_names') or {}).items():
            if not name.startswith('_'):
                brand_to_gen[name.lower()].update(_canon(g) for g in gens)
        # brand_moves: a brand the seed list files under the wrong medicine
        for name, m in (_ov.get('brand_moves') or {}).items():
            if name.startswith('_'):
                continue
            k = name.lower()
            for f in (m['from'] if isinstance(m['from'], list) else [m['from']]):
                brand_to_gen[k].discard(_canon(f))
            brand_to_gen[k].add(_canon(m['to']))

    meds = []
    for brand, gens in sorted(brand_to_gen.items()):
        for g in sorted(gens):
            meds.append([brand.title(), re.sub(r'[^a-z0-9]+', '-', brand.lower()).strip('-'), g])
    for g in sorted({g for gens in brand_to_gen.values() for g in gens}):
        meds.append([g.title(), re.sub(r'[^a-z0-9]+', '-', g).strip('-'), g])

    out = {'meds': meds, 'pairs': seed.get('pairs', []),
           'doc_generics': doc_gen}
    json.dump(out, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False)

    generics = {m[2] for m in meds}
    print(f"documents:            {len(df)}")
    print(f"  identity by explicit statement  {stats['explicit']:>5}  ({stats['explicit']/len(df):.0%})")
    print(f"  identity by header block        {stats['header']:>5}  ({stats['header']/len(df):.0%})")
    print(f"  no identity found               {stats['none']:>5}  ({stats['none']/len(df):.0%})")
    if args.overrides:
        print(f"  identity overridden by hand     {stats['override']:>5}"
              f"  <- {args.overrides}")
        print(f"  spellings folded by alias       {n_alias:>5}")
    print(f"\ndistinct generics:    {len(generics)}   (seed list had {len({g.lower() for _,_,g in seed['meds']})})")
    print(f"name entries:         {len(meds)}   (seed list had {len(seed['meds'])})")
    print(f"documents with a generic: {len(doc_gen)} ({len(doc_gen)/len(df):.0%})")
    print(f"\nwrote {args.out}")


if __name__ == '__main__':
    main()
