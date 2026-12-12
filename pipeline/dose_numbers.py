#!/usr/bin/env python3
"""
dose_numbers.py — every figure in an answer must come from its source.

THE FAILURE THIS CATCHES

A pharmacist review of the corpus flagged 19 answers where "one or more dose
numbers or units were not located in the relevant CMI section". A wrong number
is the worst output this system can produce: an answer can be fluent, correctly
identified, correctly formed, pass all seventeen other checks, and tell someone
to take four times the dose.

Nothing else in the suite looks at arithmetic. Check 5b compares an answer to
its section by word overlap, which a changed digit does not disturb at all.

WHAT COUNTS AS A CLAIM

A number welded to a unit: `500 mg`, `10 mg/kg`, `0.5 mL`, `every 6 hours`,
`2 to 10 minutes`. Bare numbers are ignored — "one or two tablets" is a
paraphrase decision, not a quantity, and "children over 16 years" is not a dose.

WHAT IS DELIBERATELY NOT CHECKED

- Unit CONVERSION. If the source says 1 g and the answer says 1000 mg, this
  flags it. That is intended: the conversion may be right, but a generator
  doing arithmetic on a dose is exactly what we want a human to see.
- Frequency PARAPHRASE. "twice a day" and "every 12 hours" mean the same thing
  and neither is a numeric claim about the other, so a source saying one and an
  answer saying the other is reported as a soft finding, not a hard one.

TWO SEVERITIES

    missing_from_document   the figure is nowhere in the source leaflet at all
                            -> the generator invented it. A hard finding.
    missing_from_section    the figure is in the leaflet but not in the section
                            the answer was built from -> a grounding leak.
"""

import re
import unicodedata

# Longest alternatives first, or `mg` eats the `g` of `mg/kg`.
UNIT = (
    r'mg/kg|mcg/kg|microgram(?:s)?/kg|g/kg|ml/kg|'
    r'mg/ml|mcg/ml|units?/ml|'
    r'micrograms?|milligrams?|millilitres?|milliliters?|kilograms?|kilos?|'
    # PLURALISED ABBREVIATIONS. A leaflet writes "approximately 250mls of warm
    # water" and "60 kilograms"; requiring a bare `ml` or `kg` missed both, so
    # the answers saying "250 mL" and "60 kg" were reported as invented.
    r'mgs?|mcgs?|\u00b5g|\u03bcg|ugs?|mls?|litres?|liters?|'
    r'international units?|iu|units?|'
    r'hours?|hrs?|days?|weeks?|months?|minutes?|mins?|'
    r'%|kgs?|g'
)

# 4-8 mg, 4 to 8 mg, 2-10 minutes, BETWEEN 3 AND 6 mg: a range is two claims.
#
# "between X and Y" is how a CMI most often writes a range, and leaving it out
# was the single biggest source of false alarms on the first real run: the
# leaflet said "between 3 and 6 mg daily", the answer said "3 to 6 mg each day",
# and clonazepam -- a tier 1 medicine -- was reported as having an invented
# figure when the two texts agree exactly.
RANGE = re.compile(
    rf'(?:\bbetween\s+)?(\d+(?:[.,]\d+)?)\s*'
    rf'(?:-|–|—|\s+to\s+|\s+or\s+|\s+and\s+)\s*'
    rf'(\d+(?:[.,]\d+)?)[\s\-‑]*({UNIT})(?!\w)', re.I)

SINGLE = re.compile(rf'(\d+(?:[.,]\d+)?)[\s\-‑]*({UNIT})(?!\w)', re.I)

# Units that mean the same thing. The answer may spell out what the leaflet
# abbreviates; that is a rewrite doing its job, not a changed number.
SYNONYM = {
    'milligram': 'mg', 'milligrams': 'mg',
    'microgram': 'mcg', 'micrograms': 'mcg', 'ug': 'mcg',
    '\u00b5g': 'mcg', '\u03bcg': 'mcg',   # micro sign and Greek mu, identical on the page
    'millilitre': 'ml', 'millilitres': 'ml', 'milliliter': 'ml',
    'milliliters': 'ml', 'litre': 'l', 'litres': 'l', 'liter': 'l', 'liters': 'l',
    'mgs': 'mg', 'mcgs': 'mcg', 'ugs': 'mcg', 'mls': 'ml', 'kgs': 'kg',
    'kilogram': 'kg', 'kilograms': 'kg', 'kilo': 'kg', 'kilos': 'kg',
    'hr': 'hour', 'hrs': 'hour', 'hours': 'hour',
    'days': 'day', 'weeks': 'week', 'months': 'month',
    'minutes': 'minute', 'mins': 'minute', 'min': 'minute',
    'units': 'unit', 'international unit': 'unit', 'international units': 'unit',
    'iu': 'unit',
    'microgram/kg': 'mcg/kg', 'micrograms/kg': 'mcg/kg',
}

# Time units are reported separately: "twice a day" and "every 12 hours" are the
# same instruction, so a mismatch here is usually a paraphrase, not an error.
TIME_UNITS = {'hour', 'day', 'week', 'month', 'minute'}


# A rewrite spells out what a leaflet abbreviates, and per-kilogram dosing is
# where it happens most: the source says "0.09 mg/kg of your body weight" and
# the answer says "0.09 mg for each kg of body weight". Identical instruction,
# and the first version of this check called it an invented figure. Normalise
# BOTH sides before comparing.
# The words BETWEEN the unit and "per kg" matter: a leaflet writes
# "20-30 mg of hydroxycarbamide per kg of your bodyweight" while the answer
# writes "20-30 mg per kg of body weight". Same dose. Allow a short run of
# non-numeric words in between -- but no digits and no sentence end, so the
# match can never leap from one quantity to another.
# Longest alternatives first, `g` last, or it eats the g of `mg`.
#
# The mu spellings are here because of Bendroflumethiazide, whose leaflet says
# "50μg to 100μg per kilogram of body weight daily". Without them the
# per-kilogram phrase went unrecognised, the answer's `100 mcg/kg` matched
# nothing, and a correct answer was reported to a pharmacist as an invented
# figure.
UNIT_SHORT = (r'micrograms?|milligrams?|millilitres?|mcg|mg|ml|'
              r'µg|μg|ugs?|international units?|units?|g')

# A RANGE, with the per-kilogram phrase once at the end: "2.5 mg to 5 mg per
# kilogram", "50μg to 100μg per kilogram", "2 mg to 5 mg for each kg". Both
# endpoints are per-kilogram doses, and matching only the second one reported
# the first as invented -- three of the eight findings that went into the
# review pack, all of them correct answers.
RANGE_PER_KG = re.compile(
    rf'(\d+(?:[.,]\d+)?)\s*(?:{UNIT_SHORT})?\s*'
    rf'(?:-|–|—|\s+to\s+|\s+and\s+|\s+or\s+)\s*'
    rf'(\d+(?:[.,]\d+)?)\s*({UNIT_SHORT})\b'
    rf'(?:[^.\d]{{0,40}}?)'
    rf'(?:/|per|for each|for every|each)\s*(?:kg|kilogram|kilo)\b', re.I)

PER_KG = re.compile(
    rf'(\d+(?:[.,]\d+)?)\s*({UNIT_SHORT})\b'
    rf'(?:[^.\d]{{0,30}}?)'
    rf'(?:/|per|for each|for every|each)\s*(?:kg|kilogram|kilo)\b', re.I)


def canon(text):
    """
    Fold per-kilogram phrasings to a single form before extraction.

    The unit is normalised HERE rather than left as the leaflet spelled it.
    Emitting `μg/kg` would produce a token the extractor's own UNIT list does
    not contain -- the same silent miss, one step further along.
    """
    t = unicodedata.normalize('NFKC', text or '')
    # Collapse the PDF's line wrapping before anything tries to read a unit.
    #
    # Remsima SC's dose section wraps as "3 mg for \nevery kg of body weight".
    # Without this, the per-kg patterns stop at the newline: the leaflet yields
    # `3 mg` while the answer -- one unwrapped line -- yields `3 mg/kg`, and
    # check 18 reports a TIER 1 dose figure as NOT ANYWHERE IN THE LEAFLET when
    # the answer is quoting the leaflet word for word. Every source here is
    # wrapped PDF text, so this inflated the invented-figure count across the
    # corpus, on exactly the phrasings that matter most.
    t = re.sub(r'\s+', ' ', t)
    t = RANGE_PER_KG.sub(
        lambda m: (f'{m.group(1)} {norm_unit(m.group(3))}/kg to '
                   f'{m.group(2)} {norm_unit(m.group(3))}/kg'), t)
    return PER_KG.sub(lambda m: f'{m.group(1)} {norm_unit(m.group(2))}/kg', t)


def norm_unit(u):
    u = unicodedata.normalize('NFKC', (u or '').strip().lower())
    return SYNONYM.get(u, u)


def norm_num(n):
    """'1,000' -> 1000.0 ; '0,5' -> 0.5 ; '.5' -> 0.5"""
    n = (n or '').strip()
    # A comma is a thousands separator in this corpus, never a decimal point --
    # but "0,5" appears in a few translated leaflets, so treat a comma with
    # exactly one or two digits after it as a decimal.
    if re.fullmatch(r'\d+,\d{1,2}', n):
        n = n.replace(',', '.')
    else:
        n = n.replace(',', '')
    try:
        return float(n)
    except ValueError:
        return None


def claims(text):
    """
    Every (number, unit) quantity in `text`, normalised and de-duplicated.

    Ranges expand: "4-8 mg" yields 4 mg and 8 mg, because an answer that
    narrowed a range to a single wrong endpoint is exactly the error worth
    catching.
    """
    t = canon(text)
    # "neck 2 units; back 7" in a steroid-cream leaflet counts FINGERTIP units,
    # a way of measuring an amount to smear on. It is not a dose unit and the
    # numbers are body parts, not quantities.
    if re.search(r'fingertip unit', t, re.I):
        t = re.sub(r'\bunits?\b', 'fingertipmeasure', t, flags=re.I)
    out, spans = set(), []
    for m in RANGE.finditer(t):
        u = norm_unit(m.group(3))
        for g in (1, 2):
            v = norm_num(m.group(g))
            if v is not None:
                out.add((v, u))
        spans.append((m.start(), m.end()))
    for m in SINGLE.finditer(t):
        # skip anything already consumed by a range
        if any(s <= m.start() < e for s, e in spans):
            continue
        v, u = norm_num(m.group(1)), norm_unit(m.group(2))
        if v is not None:
            out.add((v, u))
    return out


def compare(answer, section_text, document_text):
    """
    Returns (hard, soft):
      hard  quantities absent from the whole leaflet   -> invented
      soft  present in the leaflet, absent from the section, or a time unit
    """
    a = claims(answer)
    in_sec, in_doc = claims(section_text), claims(document_text)
    hard, soft = [], []
    for c in sorted(a):
        if c in in_sec:
            continue
        if c[1] in TIME_UNITS:
            soft.append((c, 'time unit, may be a paraphrase'))
        elif c in in_doc:
            soft.append((c, 'elsewhere in the leaflet, not in this section'))
        else:
            hard.append((c, 'NOT ANYWHERE IN THE LEAFLET'))
    return hard, soft


def fmt(c):
    v, u = c
    n = int(v) if float(v).is_integer() else v
    return f'{n} {u}'.strip()
