"""
Test set for combination.py. Every declaration below is verbatim from the
leaflet named beside it, whitespace collapsed.

The three single-ingredient cases at the end are not padding. A check that
reports a combination for every leaflet is as useless as one that reports none,
and those three are the ones that say which it is.
"""
from combination import declaration, ingredients, missing_from

VOCAB = sorted([
    'aspirin', 'acetylsalicylic acid', 'atorvastatin', 'ramipril',
    'nirmatrelvir', 'ritonavir', 'sacubitril', 'valsartan', 'losartan',
    'clindamycin', 'benzoyl peroxide', 'tobramycin', 'dexamethasone',
    'empagliflozin', 'metformin', 'sofosbuvir', 'ledipasvir', 'velpatasvir',
    'voxilaprevir', 'atovaquone', 'proguanil', 'amoxicillin',
    'clavulanic acid', 'cefalexin', 'pembrolizumab', 'vildagliptin',
], key=len, reverse=True)

# leaflet, what we filed it under, the declaration text, what must be reported
CASES = [
    ('paxlovid.pdf', 'Nirmatrelvir',
     'one containing the active ingredient, nirmatrelvir and the other '
     'containing the active ingredient, ritonavir.',
     ['ritonavir']),

    ('entresto.pdf', 'Sacubitril',
     'Entresto contains the active ingredients sacubitril and valsartan. '
     'Entresto is used to treat heart failure.',
     ['valsartan']),

    ('duac.pdf', 'Clindamycin',
     'DUAC ONCE DAILY GEL contains the active ingredients clindamycin and '
     'benzoyl peroxide. DUAC ONCE DAILY GEL is used to treat acne.',
     ['benzoyl peroxide']),

    ('jardiamet.pdf', 'Empagliflozin',
     'Jardiamet contains empagliflozin and metformin. Active ingredients: '
     'empagliflozin and metformin.',
     ['metformin']),

    ('Malarone.pdf', 'Atovaquone',
     'MALARONE contains the active ingredients atovaquone and proguanil '
     'hydrochloride. MALARONE is used to prevent or treat malaria.',
     ['proguanil']),

    # The leaflet misspells its own second ingredient: ledipsavir for
    # ledipasvir. Exact matching found one of two and called the product
    # correctly named.
    ('HarvoniTab.pdf', 'Sofosbuvir',
     'Harvoni contains the active ingredients sofosbuvir and ledipsavir. '
     'Harvoni is used to treat hepatitis C virus (HCV) infection.',
     ['ledipasvir']),

    # Three ingredients, and a second product already filed under the same
    # name as Harvoni — so these two compete for one answer slot.
    ('vosevi.pdf', 'Sofosbuvir',
     'Vosevi contains the active ingredients sofosbuvir, velpatasvir and '
     'voxilaprevir. Vosevi is used to treat hepatitis C virus (HCV) infection.',
     ['velpatasvir', 'voxilaprevir']),

    # The first "active Ingredients" in this leaflet is inside an allergy
    # warning and declares nothing. Reading only the first match found no
    # ingredients at all, for the product that motivated the whole check.
    ('trinomia.pdf', 'Aspirin',
     'active Ingredients). if you are allergic to soya or peanut. if you have '
     'had asthma attacks or other hypersensitive reactions. '
     'Active Ingredient The active substances are acetylsalicylic acid, '
     'atorvastatin and ramipril.',
     ['atorvastatin', 'ramipril']),

    # ── correctly named, and must stay silent ────────────────────────────────
    # The convention that already works in this corpus.
    ('AugmentinTab.pdf', 'Amoxicillin With Clavulanic Acid',
     'Augmentin contains the active ingredients amoxicillin trihydrate and '
     'potassium clavulanate, equivalent to clavulanic acid.',
     []),
    ('Keytruda.pdf', 'Pembrolizumab',
     'KEYTRUDA contains the active ingredient pembrolizumab.', []),
    ('galvus.pdf', 'Vildagliptin',
     'Galvus contains the active ingredient vildagliptin.', []),
]


def run(verbose=True):
    bad = []
    for leaflet, filed, text, want in CASES:
        got = missing_from(filed, ingredients(declaration(text), VOCAB))
        ok = sorted(got) == sorted(want)
        if not ok:
            bad.append(('combination', leaflet, want, got))
        if verbose:
            print(f'  {"ok  " if ok else "FAIL"} {leaflet:<20} filed as '
                  f'{filed:<32} -> {got or "(complete)"}')
            if not ok:
                print(f'        want {want}')
    if verbose:
        print(f'\n{len(CASES)-len(bad)}/{len(CASES)} pass')
    return bad


if __name__ == '__main__':
    import sys
    sys.exit(1 if run() else 0)
