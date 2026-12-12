#!/usr/bin/env python3
"""
combination.py — a combination product must name every active ingredient.

THE FAILURE THIS CATCHES

    trinomia.pdf   we file it as  Aspirin       it is aspirin + atorvastatin + ramipril
    paxlovid.pdf                  Nirmatrelvir  nirmatrelvir + ritonavir
    entresto.pdf                  Sacubitril    sacubitril + valsartan
    duac.pdf                      Clindamycin   clindamycin + benzoyl peroxide
    tobradex.pdf                  Tobramycin    tobramycin + dexamethasone
    jardiamet.pdf                 Empagliflozin empagliflozin + metformin
    HarvoniTab.pdf                Sofosbuvir    sofosbuvir + ledipasvir
    vosevi.pdf                    Sofosbuvir    sofosbuvir + velpatasvir + voxilaprevir

Two distinct harms, and the second is worse than it looks.

A reader who searches `aspirin` is shown Trinomia's answers — the dose, the
warnings and the side effects of a three-drug cardiovascular combination — with
nothing on the page telling them the other two drugs exist. Every check in the
suite passes: the identity is corroborated, the answers are grounded in the
leaflet, the figures are all present in the source. The answer is faithful to
Trinomia and filed under a name that is not Trinomia.

And two different products collapse onto one key. Harvoni and Vosevi are both
filed as Sofosbuvir, so they compete for a single (medicine, question, form)
slot and one of them wins. The loser is parked, correctly, by machinery built
for duplicate leaflets of the same medicine — but these are not the same
medicine.

The corpus already shows the convention that works: `Amoxicillin With
Clavulanic Acid` names both, and does not trip this check.

HOW IT DECIDES

A CMI declares its ingredients in a fixed place: "contains the active
ingredients sacubitril and valsartan". That sentence is the evidence, and this
check reads nothing else — the rest of a leaflet names other medicines
constantly (interactions, alternatives, what not to take it with) and counting
those would flag half the corpus.

Against that sentence it matches the generic names the database already knows.
A name found there but absent from what we filed the document under is an
ingredient the reader would never learn about.
"""

import re

# "Active ingredient(s): X", "contains the active ingredients X and Y".
# The window is short on purpose: this sentence is the declaration, and the
# next one is already talking about something else.
# The window is captured in a LOOKAHEAD so the match itself ends at the
# keyword. Consuming it meant a first, useless occurrence swallowed the real
# declaration 100 characters later and finditer never saw it — which is exactly
# how Trinomia hid.
DECLARE = re.compile(
    r'active\s+(?:ingredient|substance)[s]?\s*(?:\(s\))?\s*[:\-]?\s*'
    r'(?:is|are)?\s*(?=(.{0,140}))', re.I | re.S)

# What a leaflet lists beside its active ingredients, and what this check must
# not mistake for one. Nearly every injection and eye drop declares sodium
# chloride; it is the vehicle, not a second drug. The first real run reported
# 226 leaflets, and this list plus the junk-name filter below is most of the
# difference between that and a queue anyone would read.
EXCIPIENT = {
    'sodium chloride', 'potassium chloride', 'calcium chloride',
    'magnesium chloride', 'water for injection', 'sterile water',
    'sodium hydroxide', 'hydrochloric acid', 'phosphoric acid', 'citric acid',
    'benzalkonium chloride', 'benzyl alcohol', 'polysorbate', 'propylene glycol',
    'glycerol', 'mannitol', 'sorbitol', 'sucrose', 'lactose', 'glucose',
    'dextrose', 'povidone', 'macrogol', 'titanium dioxide', 'magnesium stearate',
    'microcrystalline cellulose', 'sodium metabisulfite', 'disodium edetate',
    'sodium citrate', 'sodium phosphate', 'potassium phosphate', 'trometamol',
    'sodium acetate', 'acetic acid', 'nitrogen', 'oxygen',
}

# Words that are in `medicine_names` as generics but are not medicines. The
# first run reported "Amiodarone also contains wheezing", "Apalutamide also
# contains feeling" and "Benralizumab also contains monoclonal" — the same junk
# that once made `Infection` a brand of fluorometholone, still sitting in the
# name table. Filtering here keeps this check honest; the table itself is a
# separate queue.
NOT_A_DRUG = {
    'monoclonal', 'antibody', 'antibodies', 'solution', 'suspension',
    'injection', 'infusion', 'tablets', 'capsules', 'ointment', 'vaccine',
    'protein', 'hormone', 'extract', 'placebo', 'diluent', 'excipient',
}

# Words that are part of a salt or a form, not a second ingredient.
SALT = re.compile(r'\b(hydrochloride|sodium|potassium|calcium|magnesium|sulfate|'
                  r'sulphate|tartrate|maleate|mesylate|besilate|succinate|'
                  r'fumarate|acetate|citrate|phosphate|nitrate|monohydrate|'
                  r'dihydrate|anhydrous|hydrate|hemihydrate|'
                  # esters, which is how `betamethasone valerate` came to be
                  # read as the antiepileptic `valproate` -- two edits apart,
                  # and not a second ingredient at all
                  r'valerate|propionate|dipropionate|furoate|decanoate|'
                  r'enanthate|palmitate|stearate|gluconate|embonate|pamoate|'
                  r'xinafoate|trihydrate|bromide|iodide|dipivefrine)\b', re.I)


# Where a declaration stops being a declaration. Two-column extraction welds
# unrelated prose onto the end of one, and a 140-character window then reads
# straight into an interactions list:
#
#   Catapres  "...is used with methylphenidate in children with ADHD. Therefore,
#              Catapres contains the active ingredient clonidine..."
#   Neoral    "...passes into breast milk and may imatinib, a medicine used to..."
#
# Neither product contains the drug that was reported. Cutting at the first of
# these phrases ends the window before the prose starts.
# A COMPARISON is not an ingredient list, and this one reached a pharmacist's
# review pack as "Methadone Hydrochloride also contains morphine":
#
#   Biodone  "The active ingredient in Biodone, is a synthetic opiate similar
#             to morphine because it acts on the central nervous system"
#
# Methadone contains no morphine. `is a`, `similar to` and `belongs to` end the
# window before the description starts. The declarations this check exists to
# read — "contains the active ingredients sacubitril and valsartan" — name the
# drugs immediately and are unaffected.
BOUNDARY = re.compile(
    r'\b(?:is used|are used|used to treat|used for|used with|do not|don\'t|'
    r'tell your|talk to|ask your|passes into|risk of|may be at risk|'
    r'consumer medicine|storage|see section|for more information|www\.|'
    r'is a |is an |are a |similar to|belongs to|belong to|acts on|act on|'
    r'works by|work by|such as|the same as|like other)',
    re.I)

# How far into a declaration a real ingredient list reaches. "sacubitril and
# valsartan" is 24 characters; "acetylsalicylic acid, atorvastatin and
# ramipril" is 47. Nothing legitimate needs 140.
WINDOW = 90


def declaration(text):
    """
    Every ingredient sentence in the leaflet, joined.

    Not the first one. Trinomia's leaflet says "active Ingredients)" inside an
    allergy warning before it ever declares anything, and reading only the
    first match found no ingredients at all for the very product that motivated
    this check. The real declaration — "The active substances are
    acetylsalicylic acid, atorvastatin and ramipril" — is the second.
    """
    out = []
    for m in DECLARE.finditer(text or ''):
        # Stop at the sentence end, so "…valsartan. Entresto is used to treat…"
        # does not drag the indication in with it.
        w = re.split(r'(?<=[a-z])\.\s', m.group(1))[0]
        b = BOUNDARY.search(w)
        if b:
            w = w[:b.start()]
        out.append(w[:WINDOW])
    return ' | '.join(out)


def ingredients(window, vocab):
    """
    Generic names from `vocab` that appear in the declaration.

    `vocab` must be sorted longest-first: `clavulanic acid` has to be found
    before `acid`, and a shorter name contained inside one already found is
    the same ingredient said less precisely.
    """
    low = ' ' + re.sub(r'[^a-z ]', ' ', (window or '').lower()) + ' '
    low = re.sub(r'\s+', ' ', low)
    found = []
    for name in vocab:
        if f' {name} ' in low:
            if not any(name in bigger for bigger in found):
                found.append(name)

    # Leaflets misspell their own ingredients. Harvoni's says "sofosbuvir and
    # ledipsavir"; the drug is ledipAsvir. Exact matching found one ingredient
    # of two and reported the product as correctly named. So: any long word in
    # the declaration that is one or two letters away from a name we know is
    # that name.
    known = set(found)
    for word in set(low.split()):
        if len(word) < 8 or word in known or SALT.fullmatch(word):
            continue
        for name in vocab:
            if ' ' in name or abs(len(name) - len(word)) > 2:
                continue
            if name not in known and _near_spelling(word, name):
                found.append(name)
                known.add(name)
                break
    return found


def _near_spelling(a, b, allowed=2):
    """Within `allowed` single-character edits, and the same first three
    letters — so `ledipsavir` reaches `ledipasvir` but `valsartan` never
    reaches `losartan`."""
    if a[:3] != b[:3]:
        return False
    if abs(len(a) - len(b)) > allowed:
        return False
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1,
                           prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1] <= allowed


# One drug, two international names. Without this, Trinomia filed as Aspirin
# reports `acetylsalicylic acid` as an unnamed ingredient — which is the same
# drug, and would send a reviewer looking for a fourth component that is not
# there. The two genuinely missing ones, atorvastatin and ramipril, still show.
SAME = {
    'acetylsalicylic acid': 'aspirin',
    'salicylic acid, acetyl': 'aspirin',
    'paracetamol': 'acetaminophen',
    'adrenaline': 'epinephrine',
    'noradrenaline': 'norepinephrine',
    'salbutamol': 'albuterol',
    'frusemide': 'furosemide',
    'cyclosporin': 'ciclosporin',
    'oestradiol': 'estradiol',
}
SAME.update({v: k for k, v in SAME.items()})


try:
    from claim_terms import stem as _stem
except ImportError:
    def _stem(w):
        return w


def usable_vocabulary(names, everyday=frozenset(), df=None, max_df=0.15):
    """
    The names worth matching, longest first.

    `everyday` is claim_terms' general-English list. A "generic name" that is
    an ordinary English word — `wheezing`, `feeling` — is junk in the name
    table, not a drug, and matching it produces nonsense like "Amiodarone also
    contains wheezing".
    """
    out = []
    for n in {(x or '').strip().lower() for x in names}:
        if len(n) < 7 or n in EXCIPIENT or n in NOT_A_DRUG:
            continue
        # everyday_english holds STEMS, not words: `wheezing` is stored as
        # `wheez`. Comparing the raw word against it silently matched nothing
        # and let both junk names straight back through.
        if len(n.split()) == 1 and _stem(n) in everyday:
            continue
        # `wheezing` is not everyday English by word frequency, and it is still
        # not a drug: it is in three quarters of the leaflets in this corpus.
        # A real drug name is rare across CMIs, which is the same discriminator
        # that separates clinical content from furniture in check 19.
        if df is not None and len(n.split()) == 1:
            if df.get(_stem(n), 0.0) > max_df:
                continue
        out.append(n)
    return sorted(out, key=len, reverse=True)


def missing_from(name_we_filed, found):
    """Ingredients the declaration names that our medicine name does not."""
    ours = SALT.sub(' ', (name_we_filed or '').lower())
    ours = re.sub(r'\s+', ' ', ours)
    out, seen = [], set()
    for ing in found:
        if ing in EXCIPIENT:
            continue
        head = SALT.sub(' ', ing).strip()
        head = re.sub(r'\s+', ' ', head)
        if not head:
            continue
        # A first word is enough to say "we named this one": we file
        # `Amoxicillin With Clavulanic Acid` and the leaflet says
        # `amoxicillin trihydrate`.
        if head.split()[0] in ours.split():
            continue
        other = SAME.get(head) or SAME.get(ing.lower())
        if other and other.split()[0] in ours.split():
            continue
        # `brimonidine` and `brimonidine tartrate` are one ingredient reported
        # twice. Dedupe on the salt-stripped head, not the raw name.
        if head in seen:
            continue
        seen.add(head)
        out.append(ing)
    return out
