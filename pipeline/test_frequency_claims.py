"""
Test set for frequency_claims.py. The leaflet lines are verbatim.
"""
from frequency_claims import ungraded_source

CASES = [
    # The case that motivated the check. Aratac's only uses of "common" are its
    # own boilerplate; the answer grades anyway.
    ('amiodarone — leaflet grades nothing, answer says Common',
     "Common effects include nausea, vomiting, constipation, loss of appetite, "
     "headache, dizziness, tiredness and hair loss.",
     "This leaflet answers some common questions about ARATAC. Tell your doctor "
     "if you notice nausea, vomiting, constipation, loss of appetite or "
     "headache.",
     ['common']),

    ('answer says rare, leaflet grades nothing',
     "Rare side effects include liver problems.",
     "Tell your doctor if you notice yellowing of the skin.",
     ['rare']),

    # The leaflet grades, so the answer may too — whether it graded the right
    # effect is a pharmacist's call, not this check's.
    ('leaflet grades, answer grades',
     "Common effects include headache. Rare effects include seizures.",
     "The more common side effects include headache. Very rare side effects "
     "include fits.",
     []),

    ('leaflet grades only once, answer grades',
     "Common effects include headache.",
     "Uncommon side effects include a rash.",
     []),

    # Hedging is not grading.
    ('answer hedges without grading',
     "This medicine may cause headache. Some people notice a rash.",
     "Tell your doctor if you notice a headache or rash.",
     []),

    ('neither grades',
     "Tell your doctor about nausea or a rash.",
     "You may notice nausea or a rash.",
     []),

    # "commonly asked" is boilerplate on both sides.
    ('boilerplate on both sides is not grading',
     "This answers commonly asked questions. Tell your doctor about nausea.",
     "This leaflet answers some common questions about the medicine.",
     []),
]


def run(verbose=True):
    bad = []
    for name, answer, section, want in CASES:
        got = ungraded_source(answer, section)
        ok = got == want
        if not ok:
            bad.append(('frequency', name, want, got))
        if verbose:
            print(f'  {"ok  " if ok else "FAIL"} {name}')
            if not ok:
                print(f'        want {want} got {got}')
    if verbose:
        print(f'\n{len(CASES)-len(bad)}/{len(CASES)} pass')
    return bad


if __name__ == '__main__':
    import sys
    sys.exit(1 if run() else 0)
