"""Test set for dose_numbers.claims/compare. Real answer and leaflet text."""
from dose_numbers import claims, compare, fmt

EXTRACT = [
    # text, expected claims
    ("For adults, the usual dose is 500 mg every 6 hours.",
     {(500.0,'mg'), (6.0,'hour')}),
    ("On the first day, the usual starting amount is 4-8 mg, with an additional 4 mg.",
     {(4.0,'mg'), (8.0,'mg')}),
    ("Place each tablet under your tongue. This may take 2-10 minutes.",
     {(2.0,'minute'), (10.0,'minute')}),
    ("Babies and children up to 12 years: 10 mg/kg every 8 hours.",
     {(10.0,'mg/kg'), (8.0,'hour')}),
    ("one 600 mg tablet every 12 hours, or 30 mL (600 mg) oral suspension",
     {(600.0,'mg'), (12.0,'hour'), (30.0,'ml')}),
    # `%` is not a word character, so a \b after the unit never matched it.
    ("Use Clomazol 2% vaginal cream once each evening for 3 consecutive nights.",
     {(2.0,'%')}),
    # per-kilogram phrasing: the leaflet abbreviates, the answer spells it out
    ("Hairy cell leukaemia: 0.09 mg for each kg of body weight, daily for 7 days.",
     {(0.09,'mg/kg'), (7.0,'day')}),
    ("The usual dose is 0.09 mg/kg of your body weight daily for 7 days.",
     {(0.09,'mg/kg'), (7.0,'day')}),
    ("Babies and children: 10 mg for each kilogram of body weight, every 8 hours.",
     {(10.0,'mg/kg'), (8.0,'hour')}),
    # words between the unit and "per kg" -- the leaflet names the drug there
    ("The usual dose is 20-30 mg of hydroxycarbamide per kg of your bodyweight once a day.",
     {(20.0,'mg/kg'), (30.0,'mg/kg')}),
    ("Two infusion doses of 3 mg for every kg of body weight.", {(3.0,'mg/kg')}),
    # a leaflet writes "250mls" and "60 kilograms"; the answer writes "250 mL", "60 kg"
    ("Dissolve one sachet in one full glass (approximately 250mls) of warm water.",
     {(250.0,'ml')}),
    ("A single 100-microgram dose is recommended in women who weigh 60 kilograms or less.",
     {(100.0,'mcg'), (60.0,'kg')}),
    # a hyphenated unit is the same quantity
    ("A single 100-microgram dose is recommended in women who weigh 60 kg or less.",
     {(100.0,'mcg'), (60.0,'kg')}),
    # fingertip units measure a smear of cream; the numbers are body parts
    ("One fingertip unit is the cream from your fingertip to the first joint. "
     "Adults: neck 2 units; back 7; one arm 3; one hand 1.", set()),
    # The micro sign and the Greek letter mu look identical and both occur here.
    ("The usual dose is 20 \u03bcg given once a day.", {(20.0,'mcg')}),
    ("The usual dose is 20 \u00b5g given once a day.", {(20.0,'mcg')}),
    # "between X and Y" is how a CMI usually writes a range
    ("The usual adult dose is between 3 and 6 mg daily.", {(3.0,'mg'), (6.0,'mg')}),
    ("The usual adult dose is between 200 and 800 mg, taken 2 to 3 times a day.",
     {(200.0,'mg'), (800.0,'mg')}),
    # spelled-out units must normalise to the abbreviations
    ("The usual dose is 20 micrograms once a day.", {(20.0,'mcg')}),
    ("Give 1,000 mg by slow infusion.", {(1000.0,'mg')}),
    ("Each dose is 0.5 mL.", {(0.5,'mL'.lower())}),
    # A RANGE with the per-kilogram phrase once at the end. Both endpoints are
    # per-kilogram doses. Verbatim from three leaflets, and all three produced a
    # false "invented figure" against a correct answer -- one of them, the
    # bendroflumethiazide line, because the leaflet writes micrograms with a
    # Greek mu and the per-kg pattern did not know that spelling.
    ("For children up to 12 years of age, the usual dose is 50μg to 100μg "
     "per kilogram of body weight daily.", {(50.0,'mcg/kg'), (100.0,'mcg/kg')}),
    ("The usual dose in adults and children who have normal kidney function is "
     "2.5 mg to 5 mg per kilogram of body weight per day.",
     {(2.5,'mg/kg'), (5.0,'mg/kg')}),
    ("with BH4 deficiency is 2 mg to 5 mg for each kg of body weight.",
     {(2.0,'mg/kg'), (5.0,'mg/kg')}),
    # bare numbers are NOT claims -- "one or two tablets" is a paraphrase
    ("Take one or two tablets with water. Do not take more than 6 tablets.", set()),
    ("It is for adults and children over 16 years.", set()),
]

COMPARE = [
    # answer, section, document, expected hard count, expected soft count
    ("The usual dose is 500 mg every 6 hours.",
     "Adults: 500 mg every 6 hours.", "Adults: 500 mg every 6 hours.", 0, 0),
    # an INVENTED figure -- the hard case this exists for
    ("The usual dose is 750 mg every 6 hours.",
     "Adults: 500 mg every 6 hours.", "Adults: 500 mg every 6 hours.", 1, 0),
    # right number, wrong section -> soft
    ("The usual dose is 250 mg twice a day.",
     "Take it with food.", "Adults: 250 mg twice a day. Take it with food.", 0, 1),
    # a time unit the source expresses differently -> soft, not hard
    ("Take one tablet every 12 hours.",
     "Take one tablet twice a day.", "Take one tablet twice a day.", 0, 1),
    # the whole point: same dose, two phrasings, must NOT be flagged
    ("Hairy cell leukaemia: 0.09 mg for each kg of body weight, daily for 7 days.",
     "The usual dose for hairy cell leukaemia is 0.09 mg/kg of your body weight daily for 7 days.",
     "The usual dose for hairy cell leukaemia is 0.09 mg/kg of your body weight daily for 7 days.",
     0, 0),
    ("100 micrograms is recommended if you weigh 60 kg or less.",
     "A single 100-microgram dose is recommended in women who weigh 60 kg or less.",
     "A single 100-microgram dose is recommended in women who weigh 60 kg or less.",
     0, 0),
    # source writes the range one way, the answer the other -- same numbers
    ("The usual adult dose is 3 to 6 mg each day.",
     "The usual adult dose is between 3 and 6 mg daily.",
     "The usual adult dose is between 3 and 6 mg daily.", 0, 0),
    ("The usual adult dose is 200 to 800 mg, taken 2 to 3 times a day.",
     "The usual adult dose is between 200 and 800 mg, taken 2 to 3 times a day.",
     "The usual adult dose is between 200 and 800 mg, taken 2 to 3 times a day.", 0, 0),
    ("The recommended dose is 20-30 mg per kg of body weight once daily.",
     "The usual dose is 20-30 mg of hydroxycarbamide per kg of your bodyweight once a day.",
     "The usual dose is 20-30 mg of hydroxycarbamide per kg of your bodyweight once a day.",
     0, 0),
    # answer spells it out, leaflet uses the Greek mu
    ("The usual dose is 20 micrograms, injected under the skin once a day.",
     "The usual dose is 20 \u03bcg given once a day.",
     "The usual dose is 20 \u03bcg given once a day.", 0, 0),
    ("Dissolve one whole sachet in at least 250 mL of warm water.",
     "Dissolve the contents of one sachet in one full glass (approximately 250mls) of warm water.",
     "Dissolve the contents of one sachet in one full glass (approximately 250mls) of warm water.",
     0, 0),
    # a range narrowed to a value the leaflet never gives
    ("Start with 6 mg on the first day.",
     "The usual starting amount is 4-8 mg.", "The usual starting amount is 4-8 mg.", 1, 0),
    # a range endpoint IS supported
    ("Start with 8 mg on the first day.",
     "The usual starting amount is 4-8 mg.", "The usual starting amount is 4-8 mg.", 0, 0),
    # unit spelled out in the answer, abbreviated in the source
    ("The usual dose is 20 micrograms once a day.",
     "The usual dose is 20 mcg once a day.", "The usual dose is 20 mcg once a day.", 0, 0),
]


def run(verbose=True):
    bad = []
    for text, want in EXTRACT:
        got = claims(text)
        if got != want:
            bad.append(('extract', text[:44], want, got))
        if verbose:
            print(f"  {'ok  ' if got == want else 'FAIL'} extract  {text[:52]}")
            if got != want:
                print(f"        want {sorted(want)}\n        got  {sorted(got)}")
    for ans, sec, doc, wh, ws in COMPARE:
        h, s = compare(ans, sec, doc)
        ok = (len(h), len(s)) == (wh, ws)
        if not ok:
            bad.append(('compare', ans[:44], (wh, ws), (len(h), len(s))))
        if verbose:
            print(f"  {'ok  ' if ok else 'FAIL'} compare  hard={len(h)} soft={len(s)}"
                  f"  {ans[:44]}")
            if not ok:
                print(f"        want hard={wh} soft={ws}; "
                      f"hard={[fmt(c) for c, _ in h]} soft={[fmt(c) for c, _ in s]}")
    print(f'\n{len(EXTRACT)+len(COMPARE)-len(bad)}/{len(EXTRACT)+len(COMPARE)} pass')
    return bad


if __name__ == '__main__':
    import sys
    sys.exit(1 if run() else 0)
