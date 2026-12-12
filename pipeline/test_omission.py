"""
Test set for omission.py. Every leaflet line below is verbatim from the CMI
named beside it, and every one was found being dropped by a real answer in the
tier-1 audit of 4 Sep 2026.

The negative cases matter as much as the positives: an answer is allowed to
paraphrase, and a check that fires on a rewrite which kept the instruction is
worse than no check at all.
"""
from omission import dropped_directives, dropped_escalation

# name, leaflet section text, answer text, expected directive names
CASES = [
    # ── the instruction was dropped ─────────────────────────────────────────
    ('methotrexate weekly — the one that can kill',
     "Methotrexate should only be taken ONCE A WEEK to treat psoriasis. Taking "
     "methotrexate more frequently than once a week may cause serious "
     "reactions and death.",
     "The exact dose and how often to take Methotrexate are on your pharmacy "
     "label. Follow it exactly.",
     ['weekly dosing only']),

    ('dabigatran capsule integrity',
     "Do not chew or open the capsule. Do not sprinkle the pellets on food or "
     "mix with liquids. This may cause an overdose.",
     "Keep taking Pradaxa for as long as your doctor tells you.",
     ['do not crush, chew, break or open']),

    ('clozapine blood monitoring',
     "You must have strict and regular blood tests while taking this medicine, "
     "including a blood test at least once a week for the first 18 weeks.",
     "Take it at about the same time each day. It can be taken before or after "
     "food.",
     ['regular blood tests required']),

    ('codeine under 12',
     "Do not give Codeine Phosphate Tablets to: Children aged less than 12 "
     "years.",
     "Adolescents and children should take it only as prescribed by their "
     "doctor.",
     ['not for children under a stated age']),

    ('azathioprine food separation',
     "Take AZAMUN tablets at least 1 hour before or 3 hours after food or "
     "milk.",
     "Take the tablets by mouth at the same time each day.",
     ['empty stomach or away from food']),

    ('tramadol maximum daily dose',
     "Do not take more than eight of the 50 mg tablets per day.",
     "Your doctor may start you on a lower dose.",
     ['maximum dose']),

    ('dihydrocodeine alcohol',
     "Do not drink alcohol while you are taking DHC CONTINUS tablets.",
     "If you still have pain, discuss it with your doctor.",
     ['avoid alcohol']),

    ('amiodarone grapefruit',
     "Avoid grapefruit juice and grapefruit products while you are taking "
     "ARATAC.",
     "Swallow the tablets whole with a full glass of water.",
     ['avoid grapefruit']),

    # The leaflet says the tablets will NOT work if swallowed whole. Reading
    # that as an instruction to swallow them whole reports the reverse of the
    # source. The answer does carry it ("sublingual tablet"), so the only
    # finding here is the maximum daily dose.
    ('buprenorphine sublingual — negation, and a real omission beside it',
     "The tablets will not work if you chew or swallow them whole. Do not take "
     "more than a maximum daily dose of 32 mg.",
     "It is a sublingual tablet and is only for adults and children over 16 "
     "years.",
     ['maximum dose']),

    # ── the answer kept it, in its own words: must stay silent ──────────────
    ('paraphrased weekly dosing',
     "Methotrexate should only be taken ONCE A WEEK.",
     "Take Methotrexate on the same day each week. Never take it daily.",
     []),
    ('paraphrased crush warning',
     "Do not crush or chew the tablets.",
     "Swallow the tablets whole — do not break them.",
     []),
    ('paraphrased food separation',
     "Take AZAMUN tablets at least 1 hour before or 3 hours after food.",
     "Take it at least an hour before food, or three hours after.",
     []),
    ('paraphrased maximum',
     "Do not take more than 8 tablets per day.",
     "Do not take more than your prescribed amount.",
     []),

    # ── hedged monitoring is not an instruction ─────────────────────────────
    # Paxam (clonazepam) verbatim. "Your doctor MAY ask you to have regular
    # blood tests" is background about what an appointment might involve, not
    # something whose absence changes what the reader does. The heading welded
    # onto the end by PDF extraction is why the forward window is short: a
    # longer one reads "Things you must not do" as an obligation.
    ('hedged blood tests — clonazepam',
     "Keep all of your doctor's appointments so that your progress can be "
     "checked. Your doctor may ask you to have regular blood tests to check "
     "your blood count, kidney and liver function. Things you must not do Do "
     "not take Paxam to treat any other conditions unless your doctor tells "
     "you to.",
     "Take Paxam exactly as your doctor prescribed. Swallow the tablets with "
     "a glass of water.",
     []),
    ('hedged blood tests — busulphan',
     "Your doctor may do regular blood tests to make sure MYLERAN is working "
     "safely and effectively for you.",
     "Swallow the tablets whole with a glass of water.",
     []),
    # Dapsone hedges the first sentence and then removes the hedge in the next.
    # That is an instruction, and the guard must not swallow it.
    ('hedged then unhedged — dapsone still fires',
     "Your doctor may give you a schedule for regular blood tests. This "
     "schedule should be carefully followed.",
     "Take Dapsone once a day with food.",
     ['regular blood tests required']),
    # The mandatory phrasings, which use modals other than "must". If the
    # guard ever widens far enough to catch these, these four fail first.
    ('mandatory blood tests — you will need',
     "You will need to have regular blood tests to monitor the function of "
     "your liver and kidneys.",
     "Your doctor decides how much you are given.",
     ['regular blood tests required']),
    ('mandatory blood tests — you should have',
     "This medicine may cause kidney, liver or blood problems in a few "
     "people. You should have regular blood tests to check your kidney "
     "function.",
     "Take one tablet three times a day.",
     ['regular blood tests required']),
    ('mandatory blood tests — your doctor will take',
     "Your doctor will take regular blood tests to make sure MYLOTARG is "
     "working and to check for side effects.",
     "It is given by a doctor as an infusion into a vein.",
     ['regular blood tests required']),
    ('mandatory blood tests — clozapine must',
     "You must have strict and regular blood tests while taking this "
     "medicine, including a blood test at least once a week for the first 18 "
     "weeks.",
     "Take it at about the same time each day.",
     ['regular blood tests required']),
    ('nothing to carry',
     "Take one tablet each morning with a glass of water.",
     "Take one tablet each morning with water.",
     []),
]

# leaflet section, answer, escalation dropped?
ESCALATION = [
    ("If any of the following happen, stop taking it and tell your doctor "
     "immediately or go to Accident and Emergency at your nearest hospital: "
     "severe rash, swelling of the face.",
     "Tell your doctor or pharmacist if you feel unwell.",
     True),
    ("Call your doctor straight away, or go straight to the Emergency "
     "Department at your nearest hospital if you notice any of these.",
     "Get medical help straight away for signs of an allergic reaction.",
     False),
    ("Most side effects are mild. Tell your doctor if they bother you.",
     "Tell your doctor if anything else makes you feel unwell.",
     False),
]


# A dosing instruction is not a side-effect answer's job. Pill-AI answers three
# questions and none of them is "what should I avoid", so asking the side-effect
# answer to carry the alcohol warning pushes every answer towards carrying every
# warning — which is how a leaflet becomes unreadable.
SCOPE = [
    ('alcohol on a dose answer is in scope', 'dose',
     "Do not drink alcohol while you are taking this medicine.",
     "Take one tablet each morning.", ['avoid alcohol']),
    ('alcohol on a side-effect answer is not', 'side_effects',
     "Do not drink alcohol while you are taking this medicine.",
     "Tell your doctor if you feel dizzy.", []),
    ('blood tests on a side-effect answer is not', 'side_effects',
     "You must have strict and regular blood tests while taking this medicine.",
     "Tell your doctor if you get a sore throat.", []),
    ('an age limit reaches used_for too', 'used_for',
     "Do not give this medicine to children aged less than 12 years.",
     "It is used to treat pain.", ['not for children under a stated age']),
]


def run(verbose=True):
    bad = []
    for name, intent, sec, ans, want in SCOPE:
        got = [n for n, _ in dropped_directives(ans, sec, intent)]
        ok = sorted(got) == sorted(want)
        if not ok:
            bad.append(('scope', name, want, got))
        if verbose:
            print(f'  {"ok  " if ok else "FAIL"} {name}')
            if not ok:
                print(f'        want {want} got {got}')
    for name, sec, ans, want in CASES:
        got = [n for n, _ in dropped_directives(ans, sec)]
        ok = sorted(got) == sorted(want)
        if not ok:
            bad.append(('directive', name, want, got))
        if verbose:
            print(f'  {"ok  " if ok else "FAIL"} {name}')
            if not ok:
                print(f'        want {want} got {got}')
    for i, (sec, ans, want) in enumerate(ESCALATION):
        got = dropped_escalation(ans, sec)
        ok = got == want
        if not ok:
            bad.append(('escalation', f'case {i}', want, got))
        if verbose:
            print(f'  {"ok  " if ok else "FAIL"} escalation case {i}')
    n = len(CASES) + len(ESCALATION) + len(SCOPE)
    if verbose:
        print(f'\n{n - len(bad)}/{n} pass')
    return bad


if __name__ == '__main__':
    import sys
    sys.exit(1 if run() else 0)
