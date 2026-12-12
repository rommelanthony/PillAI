#!/usr/bin/env python3
"""
claim_terms.py — the clinical content of an answer must come from its source.

THE FAILURE THIS CATCHES

A pharmacist review flagged 86 answers where "at least one material claim was
not sufficiently supported by the relevant CMI text". Check 18 does this for
figures. This does it for WORDS: a side-effect answer that lists seizures when
the leaflet never mentions seizures, an indication the leaflet does not claim,
a warning sign invented wholesale.

Check 18 found the generator answering Emicizumab's dose from its own knowledge
rather than the leaflet. So this check starts from the assumption that the model
sometimes reaches outside its source, instead of treating that as impossible.

WHY TWO FREQUENCIES, NOT ONE

Comparing an answer to its section word by word drowns in paraphrase: the whole
point of the rewrite is to say "trouble breathing" where the leaflet said
"difficulty in breathing". Rarity across the CORPUS separates content from
boilerplate:

    seizure        in ~6% of leaflets    -> specific, must be traceable
    swelling       in ~88% of leaflets   -> furniture, ignore it

But corpus rarity alone flags our own house style, and badly. The first probe
of this idea returned `unsure`, `worried`, `unclear`, `adverse`, `trouble`,
`nearly`, `prompt` as its top findings — every one of them a word WE write and
the leaflets do not ("if you are unsure, ask your pharmacist"). They are rare in
the corpus for the same reason they are unremarkable: leaflets phrase it
differently.

So a second frequency, measured over our own 2,268 answers, tells house style
from clinical claim — and the gap between the two populations is wide enough to
read off:

    stomach 22%   unsure 22%   heartbeat 15%   trouble 14%   worried 12%
    unclear 11%   adverse 9%   nearly 5%       prompt 4%     schedule 3%
    ---- 2% ----
    thrush 1.9%   nosebleed 1.6%   twitch 1.3%   seizure 0.7%   jaundice 0.5%

A word we use in one answer in twelve is our voice. A word we use in one answer
in a hundred is that medicine's clinical content, and it has to be in that
medicine's leaflet.

WHY THAT WAS NOT ENOUGH

The first run over the real corpus reported 1,169 answers, and the top of its
histogram was `timing`, `rarely`, `explain`, `because`, `later`, `says`,
`higher`, `everyone`, `choose`, `care`. Every one of them cleared both filters
honestly: a CMI is formulaic, so `timing` is in 1% of leaflets and `settle` in
1%, and our answers use each rarely enough to pass the house-style cut too.

Rarity in both populations does not mean clinical content. The difference
between `settle` and `myoclonus` is semantic, and no measurement over these two
corpora can find it — concentration within a document was tried and does not
separate them either. So the third filter comes from outside both: general
English word frequency, in everyday_english.py. A word an ordinary speaker uses
in ordinary conversation is not a clinical claim about a medicine.

WHAT IS NOT CHECKED

- Anything we deliberately ADD. NZ localisation (CARM, the Poisons Centre) and
  the safety furniture are ours, and the answer-frequency filter removes them on
  its own; OURS is belt and braces for the few that are rare enough to slip.
- Numbers. Check 18 owns those.
- The medicine's own names and brands.
- Words no leaflet in the corpus uses at all. If the whole corpus has never
  written the word, it is plain English we chose, not a claim we can hold any
  leaflet responsible for.
"""

import re

# Plain-English rewrites a CMI generator is TOLD to make. Each group is one
# meaning; any member matches any other. Without this the check would flag the
# rewrite for doing its job.
SYNONYM_GROUPS = [
    {'nausea', 'nauseous', 'feeling sick', 'sick in the stomach', 'queasy'},
    {'vomiting', 'vomit', 'being sick', 'throwing up'},
    {'diarrhoea', 'diarrhea', 'loose stools', 'runny stools'},
    {'constipation', 'constipated', 'trouble passing stools'},
    {'pruritus', 'itching', 'itchy', 'itch'},
    {'urticaria', 'hives', 'nettle rash'},
    {'dyspnoea', 'dyspnea', 'shortness of breath', 'short of breath',
     'trouble breathing', 'difficulty breathing', 'breathlessness'},
    {'oedema', 'edema', 'swelling', 'swollen'},
    {'somnolence', 'drowsiness', 'drowsy', 'sleepiness', 'sleepy'},
    {'insomnia', 'trouble sleeping', 'difficulty sleeping', 'sleeplessness'},
    {'dizziness', 'dizzy', 'light-headed', 'lightheaded', 'light headed'},
    {'fatigue', 'tiredness', 'tired', 'weariness'},
    {'pyrexia', 'fever', 'feverish', 'high temperature'},
    {'myalgia', 'muscle pain', 'muscle aches', 'aching muscles'},
    {'arthralgia', 'joint pain', 'aching joints'},
    {'palpitations', 'pounding heart', 'racing heart', 'fluttering heartbeat'},
    {'hypotension', 'low blood pressure'},
    {'hypertension', 'high blood pressure'},
    {'tachycardia', 'fast heartbeat', 'fast heart rate', 'rapid heartbeat'},
    {'bradycardia', 'slow heartbeat', 'slow heart rate'},
    {'jaundice', 'yellowing of the skin', 'yellow skin', 'yellowing of the eyes'},
    {'anaphylaxis', 'severe allergic reaction', 'anaphylactic'},
    {'menstruation', 'periods', 'period', 'monthly bleeding'},
    # `abdomen` and `abdominal` share five letters and neither is a prefix of
    # the other, so nothing but this line folds them together.
    {'abdominal', 'abdomen', 'tummy', 'stomach', 'belly'},
    {'haemorrhage', 'hemorrhage', 'bleeding', 'bleed'},
    {'thrush', 'candidiasis', 'candida'},
    {'seizure', 'seizures', 'fit', 'fits', 'convulsion', 'convulsions'},
    {'syncope', 'fainting', 'faint', 'passing out', 'blackout'},
    {'alopecia', 'hair loss', 'losing hair'},
    {'anorexia', 'loss of appetite', 'poor appetite'},
    {'photosensitivity', 'sensitivity to sunlight', 'sensitive to sunlight'},
    {'tinnitus', 'ringing in the ears'},
    {'vertigo', 'spinning sensation'},
    {'reuse', 'reusing', 'use again'},
    # ── the third run's residue. Each is a rewrite we ask the generator to
    # make, or a word the leaflet writes another way. `leukaemia` / `leukemia`
    # is not here: spelling variants are folded in stem() instead.
    {'hypothyroidism', 'underactive thyroid', 'thyroid is underactive'},
    {'hyperthyroidism', 'overactive thyroid', 'thyroid is overactive'},
    {'uncontrolled', 'uncontrollable', 'involuntary'},
    {'absorb', 'absorbed', 'absorption'},
    {'halve', 'halved', 'half'},
    {'mania', 'manic'},
    {'ocd', 'obsessive compulsive disorder'},
    {'widening', 'widen', 'dilation', 'dilated', 'vasodilation'},
    {'restart', 'restarted', 'start again', 'start taking it again'},
    # ── verified against the leaflets, one at a time. Seven of the fourth
    # run's findings were read against their sources: these four are the
    # leaflet's own word for the thing the answer named. The other three --
    # Abacavir's "blood fats", Dabigatran's "blockage", Atracurium's
    # "windpipe" -- are not in their leaflets in any wording, and are left to
    # be reviewed rather than tuned away.
    {'lump', 'lumps', 'nodule', 'nodules'},              # Sublocade: nodule
    {'airway', 'airways', 'respiratory', 'breathing passages'},  # Klacid
    {'bile', 'bile duct', 'biliary', 'duct'},            # Pethidine: biliary
    {'ovary', 'ovaries', 'ovarian'},                     # Hydroxycarbamide
    # `mucus` and `mucous` differ by one letter in the middle of the stem, and
    # no suffix rule reaches that without shortening `mucus` to three letters.
    {'mucus', 'mucous', 'phlegm'},
    {'epistaxis', 'nosebleed', 'nosebleeds', 'nose bleed', 'bleeding from the nose'},
    # AZAMUN's leaflet says "feeling of ants in or under the skin"; our answer
    # says "crawling". The same sensation, sharing no word with ours, which is
    # exactly what a synonym group is for.
    {'crawling', 'formication', 'ants in or under the skin',
     'ants under the skin'},
    {'dyspepsia', 'indigestion'},
    # "unusual muscle movements" is how our answers render both myoclonus and
    # muscle twitches; without this the plainest rewrite in the corpus reads as
    # an invented neurological claim.
    {'myoclonus', 'muscle twitching', 'muscle twitches', 'twitching',
     'muscle movements', 'abnormal movements', 'tremor', 'tremors'},
    {'encephalopathy', 'confusion', 'memory loss', 'trouble thinking clearly'},
]

# Things WE add that no leaflet contains. The answer-frequency filter catches
# most of them; this is for the handful that appear in few enough answers to
# survive it.
OURS = {
    'carm', 'poison', 'poisons', 'centre', 'zealand', 'pharmacist', 'doctor',
    'nurse', 'emergency', 'hospital', 'ambulance', 'prescription', 'prescribed',
    'label', 'pharmacy', 'unsure', 'unclear', 'urgent', 'urgently', 'advice',
    'monitor', 'medsafe', 'reaction', 'react',
    # our own hedging, just under the everyday-English cut
    'preferably', 'preferab', 'promptly', 'ideally',
}

try:
    from everyday_english import WORDS as EVERYDAY
except ImportError:      # the check refuses to run without it; see specific_terms
    EVERYDAY = None

# Three letters, not four. The leaflet's short words are what the answer's long
# ones have to match against: "dry mouth" is how a CMI says dryness, "rub it in"
# how it says rubbing, "fat" how it says fats. With a four-letter floor those
# words are invisible and every rewrite of them reads as invented.
_WORD = re.compile(r'[a-z]{3,}')

# Longest first. A stem must keep at least four characters, so `this` does not
# become `thi` and `hives` does not become `hiv`.
#
# The second run is why this list is long. With `ly` missing, `unusually` did
# not reduce to `unusual` and was reported against leaflets that say "unusual"
# seven times over; `promptly` did not reduce to `prompt` and so escaped the
# list of our own words. The rest -- ment, able, ance, ity, ive -- were the same
# failure waiting to happen: `enlarged` against "enlargement", `noticeable`
# against "notice".
_SUFFIXES = ('ations', 'ation', 'ions', 'ion', 'ings', 'ing', 'ness',
             'ments', 'ment', 'ables', 'able', 'ible', 'ances', 'ance',
             'ences', 'ence', 'ities', 'ity', 'ive', 'ies', 'ly',
             'es', 'ed', 's')
# `er` is deliberately NOT here. It would fold `darker` onto `darken`, worth two
# findings, and `cancer` onto `canc` -- which is a prefix of `cancel`, so an
# answer claiming a medicine treats cancer would be supported by a leaflet that
# merely says an appointment was cancelled. Two review items is the cheaper
# side of that trade.

# Units belong to check 18, which knows that `micrograms` and `mcg` are the
# same quantity. Here they are only a spelling difference between an answer and
# a leaflet, and reporting them as invented clinical claims is a category error.
UNITS = {
    'microgram', 'milligram', 'kilogram', 'millilitr', 'milliliter', 'litre',
    'liter', 'centimetr', 'centimeter', 'millimetr', 'millimeter', 'gram',
    'millimol', 'mmol', 'kilo', 'teaspoon', 'tablespoon',
}

# How rare a word must be in the CORPUS to count as content rather than leaflet
# furniture, and how rare in OUR ANSWERS to count as the medicine's content
# rather than our house voice. The answer-frequency cut is the load-bearing one
# and is read straight off the two populations in the docstring; the corpus cut
# only has to remove the words every leaflet uses (`kidney` 68%, `wheeze` 59%,
# `blister` 39%), so it sits above those, not at the 20% a first pass suggested
# -- `seizure` is in 34% of leaflets and an answer claiming it about a leaflet
# that does not is exactly what this check is for. With everyday English removed
# first, this cut only has to drop the words nearly every leaflet carries.
MAX_DF = 0.60
MAX_AF = 0.02


def stem(w):
    """
    Crude, deliberately. A real stemmer would collapse words this check needs
    to keep apart (`hepatic`/`hepatitis`).

    The trailing `e` matters more than it looks: without it `seizure` stems to
    `seizure` and `seizures` to `seizur`, so an answer saying "seizures" would
    not match a leaflet saying "seizure" and every one of them would be
    reported as invented.
    """
    # British and American spellings are the same word. The corpus is a mix --
    # `leukaemia` in one leaflet, `leukemia` in the next, and our answers pick
    # one -- so four answers were reported for a claim their own leaflet makes
    # with a different vowel.
    w = w.lower().replace('ae', 'e').replace('oe', 'e')
    for suf in _SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            w = w[:-len(suf)]
            break
    # A final y after a consonant is the same letter as the i the longer forms
    # use: `shaky` and `shakiness`, `dizzy` and `dizziness`. Only after a
    # consonant, so `day` stays `day`.
    if len(w) > 3 and w.endswith('y') and w[-2] not in 'aeiou':
        w = w[:-1] + 'i'
    return w[:-1] if len(w) > 4 and w.endswith('e') else w


# Words carried along by a synonym phrase that mean nothing on their own.
_STOP = {'the', 'of', 'in', 'to', 'from', 'and', 'or', 'is', 'it', 'a', 'an',
         'your', 'you', 'on', 'at', 'be', 'been', 'has', 'have'}

# How far apart the words of a multi-word synonym may sit and still be that
# synonym. Four, measured off the case that made this necessary: the Parecoxib
# leaflet says "blistering and bleeding in the lips, eyes, mouth, nose and
# genitals" -- five content words between `bleeding` and `nose` -- and that is
# a mucocutaneous reaction, not a nosebleed. "Bleeding from the nose" is three.
PHRASE_WINDOW = 4


def token_stems(text):
    """
    The stems of `text`, IN ORDER, so distance between words is measurable.

    A hyphenated word contributes its joined form and then its parts, next to
    each other: a CMI writes "co-ordination", which splits into `co` and
    `ordination` and matches nothing an answer says, while the joined form is
    the word the answer used. Keeping both, adjacent, means "light-headed"
    still matches `headed` and neither form distorts a phrase window.
    """
    out = []
    for raw in re.split(r'\s+', (text or '').lower()):
        letters = re.findall(r'[a-z]+', raw)
        if len(letters) > 1 and '-' in raw:
            joined = ''.join(letters)
            if len(joined) >= 3:
                out.append(joined)
        out.extend(w for w in letters if len(w) >= 3)
    return [stem(w) for w in out]


def stems(text, join_hyphens=False):
    """The set of stems in `text`. Order-free; for callers that only ask
    membership, such as the nearest-word hint in the report."""
    return set(token_stems(text))


class Haystack:
    """A leaflet or section, indexed for the three questions asked of it:
    is this stem present, where is it, and is that near another stem."""

    def __init__(self, text):
        self.seq = token_stems(text)
        self.set = set(self.seq)
        self.pos = {}
        for i, s in enumerate(self.seq):
            self.pos.setdefault(s, []).append(i)

    def has_all_near(self, required, window=PHRASE_WINDOW):
        """Every stem in `required` present, and all within `window` of one
        anchor occurrence."""
        if not required <= self.set:
            return False
        anchor = min(required, key=lambda s: len(self.pos[s]))
        rest = required - {anchor}
        for p in self.pos[anchor]:
            if all(any(abs(q - p) <= window for q in self.pos[s]) for s in rest):
                return True
        return False



def build_synonyms():
    """
    Two indexes.

    TERM2GROUPS  stem -> the meaning groups it takes part in
    GROUP_FORMS  group -> the ways it can be written, each a set of stems

    The second one is the fix for a real over-suppression. Decomposing
    `bleeding from the nose` into loose words meant a leaflet containing
    `bleeding` anywhere and `nose` anywhere counted as saying epistaxis. A
    multi-word synonym is now satisfied only when ALL of its content words are
    present AND close together.
    """
    term2groups, group_forms = {}, {}
    for i, group in enumerate(SYNONYM_GROUPS):
        forms = []
        for phrase in group:
            ws = [stem(w) for w in re.findall(r"[a-z]+", phrase.lower())]
            ws = [w for w in ws if w not in _STOP]
            if not ws:
                continue
            forms.append(frozenset(ws))
            for w in ws:
                term2groups.setdefault(w, set()).add(i)
        group_forms[i] = forms
    return term2groups, group_forms


SYN, GROUP_FORMS = build_synonyms()


def _frequency(texts):
    """Fraction of the given texts each stem appears in."""
    texts = list(texts)
    n = max(1, len(texts))
    seen = {}
    for t in texts:
        for s in stems(t):
            seen[s] = seen.get(s, 0) + 1
    return {s: c / n for s, c in seen.items()}


_DF_MEMO = {}


def doc_frequency(raw):
    """
    Fraction of leaflets each stem appears in. `raw` is {filename: text}.

    Memoised on the corpus object, because mutate_test.py runs the whole suite
    once per trial and the corpus never changes between them. Tokenising 1,404
    leaflets a few hundred times over is the difference between an overnight
    run and a coffee break.
    """
    key = (id(raw), len(raw))
    if key not in _DF_MEMO:
        _DF_MEMO.clear()
        _DF_MEMO[key] = _frequency(str(t) for t in raw.values())
    return _DF_MEMO[key]


def answer_frequency(bodies):
    """Fraction of OUR answers each stem appears in. `bodies` is an iterable
    of answer texts — the house-style discriminator."""
    return _frequency(bodies)


def specific_terms(text, df, af, exclude=(), max_df=MAX_DF, max_af=MAX_AF):
    """
    The words in `text` that carry this medicine's clinical content.

    Not everyday English (not a claim at all), rare across the corpus (not
    leaflet furniture), rare across our answers (not our house voice), not ours
    by name, and not the medicine's own name. Everything else is paraphrase or
    plain writing, and is ignored.
    """
    if EVERYDAY is None:
        raise RuntimeError(
            'everyday_english.py is missing. Without it this check reports '
            'ordinary English as invented clinical claims - 1,169 of them on '
            'the first run. It must not degrade quietly to that.')
    ex = {stem(w) for e in exclude for w in re.findall(r"[a-z]+", (e or '').lower())}
    out = set()
    for w in _WORD.findall((text or '').lower()):
        s = stem(w)
        if s in ex or s in OURS or w in OURS:
            continue
        # Everyday English is not a clinical claim, whatever the leaflets say.
        if s in EVERYDAY or s in UNITS:
            continue
        # A stem absent from the corpus entirely is not evidence of invention --
        # it is plain English the leaflets never use. Only judge words the
        # corpus actually knows.
        if s not in df:
            continue
        if df[s] > max_df:
            continue
        if af.get(s, 0.0) > max_af:
            continue
        out.add(s)
    return out


def near(a, b):
    """
    Two stems near enough to be the same word wearing different clothes.

    No stemmer short enough to read will fold `bacterial` onto `bacteria`,
    `urination` onto `urine`, `dryness` onto `dry`, `enlarged` onto
    `enlargement` or `tolerated` onto `tolerance` -- and those five families
    were most of what the second run reported. Rather than keep growing the
    suffix list until it swallows real distinctions, ask a weaker question: does
    the leaflet contain a word that begins the same way?

    Either one is a prefix of the other, or they share six leading characters.
    Six, not five: `hypotension` and `hypothyroidism` share five, and they are
    different conditions.
    """
    if len(a) > len(b):
        a, b = b, a
    if len(a) >= 3 and b.startswith(a):
        return True
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n >= 6


def supported(term, hay):
    """Is `term` in this haystack, directly, by synonym, or by shape?"""
    if term in hay.set:
        return True
    for g in SYN.get(term, ()):
        for form in GROUP_FORMS[g]:
            if len(form) == 1:
                if form <= hay.set:
                    return True
            elif hay.has_all_near(form):
                return True
    return any(near(term, h) for h in hay.set)


def compare(answer, section_text, document_text, df, af, exclude=(),
            max_df=MAX_DF, max_af=MAX_AF):
    """
    Returns (hard, soft):
      hard  terms absent from the whole leaflet  -> claimed from outside the source
      soft  in the leaflet, but not in the section the answer cites
    """
    a = specific_terms(answer, df, af, exclude, max_df, max_af)
    sec, doc = Haystack(section_text), Haystack(document_text)
    hard, soft = [], []
    for t in sorted(a):
        if supported(t, sec):
            continue
        (soft if supported(t, doc) else hard).append(t)
    return hard, soft
