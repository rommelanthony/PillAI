#!/usr/bin/env python3
"""
omission.py — what the leaflet insists on and the answer left out.

THE HALF OF GROUNDING NOTHING WAS CHECKING

Checks 18, 19 and 20 all ask the same question in different vocabularies: does
the answer contain anything its leaflet does not? None of them asks the
reverse. An answer can score perfectly on every one of them by saying less.

A full audit of all 242 tier-1 answers against their own leaflets found exactly
that. Not one invented dose figure. Not one invented side effect. What it found
instead, in 66 of them, was omission:

    Methotrexate   the leaflet's boxed warning is "Methotrexate should only be
                   taken ONCE A WEEK ... taking methotrexate more frequently
                   than once a week may cause serious reactions and death."
                   The answer gives no frequency at all.
    Dabigatran     "Do not chew or open the capsule ... This may cause an
                   overdose." Absent.
    Clozapine      "You must have strict and regular blood tests while taking
                   this medicine." Absent.
    Codeine        "Do not give ... to children aged less than 12 years."
                   Absent, and the answer implies children may take it.
    Insulin        the entire severe-hypoglycaemia emergency row, including
                   seizures and loss of consciousness. Absent.

Every one of those answers passes checks 18, 19 and 20. Nothing in the suite
could see them, because they are all true.

TWO KINDS OF OMISSION

    DIRECTIVE  a specific instruction in the dose section that changes how the
               medicine is taken, and whose absence changes what the reader
               does. Matched by explicit rules, below.
    ESCALATION the leaflet tells the reader to stop the medicine, get urgent
               help, or go to hospital, and the answer carries no equivalent.

WHY RULES AND NOT A MODEL

A rule that fires on "ONCE A WEEK" for methotrexate is inspectable, testable
against the leaflet that motivated it, and cannot quietly change its mind. The
list is short and deliberately incomplete: it holds the instruction classes
that a real audit found being dropped, and it grows the same way — one verified
leaflet at a time.
"""

import re

# (name, what the leaflet says, what an answer must say to have carried it)
#
# Each rule is here because a real answer dropped it. The leaflet pattern is
# written against the wording that leaflet actually uses; the answer pattern is
# deliberately generous, because the answer is allowed to paraphrase and this
# check must not fire on a rewrite that kept the instruction.
DIRECTIVES = [
    # The weekly phrase must be about DOSING. Clozapine's leaflet says "a blood
    # test at least once a week", which is a monitoring requirement, and reading
    # it as a dosing frequency put a methotrexate-shaped warning on the wrong
    # medicine.
    ('weekly dosing only',
     r'\b(?:taken?|taking|given|giving|use[ds]?|dose[sd]?|inject(?:ed|ion)?|'
     r'tablets?|capsules?)\b[^.]{0,40}?\bonce\s+a\s+week\b'
     r'|\bonce\s+a\s+week\b[^.]{0,30}?\b(?:dose|tablet|capsule|injection)\b'
     r'|\bonce\s+weekly\b|\bweekly\s+dose\b',
     r'\bonce\s+a\s+week\b|\bonce\s+weekly\b|\bweekly\b|\beach\s+week\b|'
     r'\bevery\s+week\b|\bsame\s+day\s+each\s+week\b'),

    # Sublingual tablets are the opposite case: swallowing them is the error.
    ('sublingual — must not be swallowed',
     r'\bwill\s+not\s+work\s+if\s+you\b[^.]{0,30}\bswallow\b'
     r'|\bdo\s+not\s+swallow\b',
     r'\bsublingual|under\s+(?:your|the)\s+tongue|dissolve|'
     r'do\s+not\s+swallow\b'),

    ('do not crush, chew, break or open',
     r'\b(?:do\s+not|don\'t|never)\s+(?:crush|chew|break|split|open|halve|'
     r'divide)\b',
     r'\b(?:crush|chew|break|split|open|halve|divide|whole)\b'),

    ('swallow whole',
     r'\bswallow\s+(?:it|them|the\s+\w+|your\s+\w+)?\s*whole\b',
     r'\bwhole\b'),

    ('empty stomach or away from food',
     r'\b(?:on\s+an\s+empty\s+stomach|\d+\s*hours?\s+(?:before|after)\s+'
     r'(?:food|milk|meals?|dairy|eating))\b',
     r'\b(?:empty\s+stomach|before\s+(?:food|meals?|breakfast|eating)|'
     r'after\s+(?:food|meals?|eating)|with(?:out)?\s+food|hours?\s+'
     r'(?:before|after))\b'),

    ('do not stop suddenly',
     r'\b(?:do\s+not|don\'t|never)\s+stop\b[^.]{0,60}\b(?:suddenly|abruptly)\b'
     r'|\bstopping\s+(?:it\s+)?suddenly\b',
     r'\b(?:suddenly|abruptly|without\s+(?:first\s+)?(?:talking|checking|'
     r'asking|speaking))\b'),

    ('maximum dose',
     r'\b(?:do\s+not\s+take\s+more\s+than|maximum\s+(?:daily\s+)?dose|'
     r'should\s+never\s+exceed|no\s+more\s+than)\b[^.]{0,60}\d',
     r'\b(?:do\s+not\s+take\s+more\s+than|maximum|no\s+more\s+than|'
     r'never\s+exceed|more\s+than\s+(?:your\s+)?prescribed)\b'),

    ('avoid alcohol',
     r'\b(?:do\s+not|don\'t|avoid)\s+(?:drink(?:ing)?\s+)?alcohol\b',
     r'\balcohol\b'),

    ('avoid grapefruit',
     r'\bgrapefruit\b',
     r'\bgrapefruit\b'),

    ('regular blood tests required',
     r'\b(?:regular|strict)\s+blood\s+tests?\b|\bblood\s+tests?\s+'
     r'(?:at\s+least\s+)?(?:once\s+a\s+week|every\s+week|weekly)\b',
     r'\bblood\s+tests?\b|\bmonitor'),

    ('not for children under a stated age',
     r'\b(?:do\s+not\s+(?:give|use)|not\s+(?:be\s+)?(?:given|used|suitable|'
     r'recommended))\b[^.]{0,70}\bchildren\b[^.]{0,40}\b(?:under|less\s+than|'
     r'younger\s+than|below)\s+\d+',
     r'\b(?:under|less\s+than|younger\s+than|below|over|aged)\s+\d+|'
     r'\bnot\s+for\s+children\b|\badults\s+only\b'),
]

# The leaflet is sending the reader for help NOW.
ESCALATION_SOURCE = re.compile(
    r'\b(?:emergency\s+department|accident\s+and\s+emergency|'
    r'go\s+straight\s+to\s+the\s+|call\s+an\s+ambulance|dial\s+111|'
    r'stop\s+(?:taking|using)\b[^.]{0,50}\b(?:immediately|straight\s+away|'
    r'at\s+once)|seek\s+(?:immediate|urgent)\s+medical|'
    r'immediate\s+medical\s+attention|urgent\s+medical\s+attention)', re.I)

# The answer is doing the same.
ESCALATION_ANSWER = re.compile(
    r'\b(?:emergency|ambulance|111|hospital|straight\s+away|immediately|'
    r'urgent(?:ly)?|at\s+once|right\s+away|as\s+soon\s+as\s+possible)\b', re.I)


def _norm(t):
    return re.sub(r'\s+', ' ', (t or '')).strip()


# "The tablets will not work if you chew or swallow them whole" is not an
# instruction to swallow them whole. A rule that reads a phrase without its
# negation reports the reverse of what the leaflet says, which is how check 17
# once counted "Do not swallow the tablets" as evidence for swallowing.
_NEGATED = re.compile(r'\b(?:will\s+not\s+work|do\s+not|don\'t|never)\b'
                      r'[^.]{0,30}$', re.I)

# Only rules whose pattern is a POSITIVE instruction can be inverted by a
# preceding negation. Applying the guard to every rule silently killed the
# grapefruit rule, whose leaflet wording is "Avoid grapefruit juice" — the
# negation there is the instruction, not a reversal of it.
NEEDS_NEGATION_GUARD = {'swallow whole'}


# A HEDGED instruction is not the instruction.
#
# Clozapine's leaflet says "You MUST have strict and regular blood tests ...
# at least once a week for the first 18 weeks". Paxam's (clonazepam) says
# "Your doctor MAY ask you to have regular blood tests to check your blood
# count, kidney and liver function." The first changes what the reader does;
# the second is background about what an appointment might involve. This file
# exists for the first kind only — "an instruction ... whose absence changes
# what the reader does" — and reporting the second pushes every dose answer
# towards carrying every monitoring sentence in the leaflet.
#
# Measured over the whole corpus, this guard silences exactly three leaflets:
# Clonazepam (tier 1), Busulphan and Hydroxocobalamin, all three "your doctor
# MAY do/ask ... regular blood tests". It leaves the fourteen mandatory
# phrasings alone, including the ones that use a modal other than "must":
# "you WILL need", "you SHOULD have", "you WILL have", "your doctor WILL take".
#
# Dapsone is the reason for the second pattern. It hedges the first sentence
# and then removes the hedge in the next one — "Your doctor may give you a
# schedule for regular blood tests. This schedule should be carefully
# followed." That is an instruction, so a following obligation cancels the
# guard. The window is deliberately short: PDF extraction welds headings onto
# the end of sentences, and Paxam's next words are the heading "Things you
# must not do", which a longer window would read as an obligation.
_HEDGED_MONITORING = re.compile(
    r'\bmay\b[^.]{0,40}\b(?:ask|do|give|arrange|order|want|suggest|recommend|'
    r'carry)\b[^.]{0,60}?(?:regular|strict)\s+blood\s+tests?', re.I)
_FOLLOW_OBLIGATION = re.compile(
    r'\b(?:should|must)\s+be\s+(?:carefully\s+)?followed|\bis\s+important\b',
    re.I)

# rule name -> (hedge pattern read backwards from the match, cancelling
# pattern read forwards from it)
HEDGE_GUARD = {
    'regular blood tests required': (_HEDGED_MONITORING, _FOLLOW_OBLIGATION),
}
_HEDGE_LOOKBACK, _HEDGE_LOOKAHEAD = 160, 110


# Which question each rule belongs to.
#
# The first full run reported 191 dropped instructions, and the top of the
# histogram was "avoid alcohol x71" — mostly against SIDE-EFFECT answers. That
# is the check over-reaching, not the corpus failing: alcohol, grapefruit and
# blood tests are things to know when TAKING a medicine, and Pill-AI answers
# three questions, none of which is "what should I avoid". Asking a side-effect
# answer to carry a dosing instruction would push us to pad every answer with
# every warning, which is how a leaflet becomes unreadable in the first place.
#
# A dropped escalation instruction is still checked on side-effect answers,
# because that is exactly where it belongs.
INTENT_SCOPE = {
    'weekly dosing only':                 {'dose'},
    'sublingual — must not be swallowed': {'dose'},
    'do not crush, chew, break or open':  {'dose'},
    'swallow whole':                      {'dose'},
    'empty stomach or away from food':    {'dose'},
    'do not stop suddenly':               {'dose'},
    'maximum dose':                       {'dose'},
    'avoid alcohol':                      {'dose'},
    'avoid grapefruit':                   {'dose'},
    'regular blood tests required':       {'dose'},
    'not for children under a stated age': {'dose', 'used_for'},
}


def dropped_directives(answer, section_text, intent=None):
    """
    Instructions the section gives and the answer does not carry.

    `intent` limits the rules to the question being answered. Pass None to
    check every rule, which is what the unit tests do.
    """
    sec, ans = _norm(section_text), _norm(answer)
    out = []
    for name, in_leaflet, in_answer in DIRECTIVES:
        if intent is not None and intent not in INTENT_SCOPE.get(name, {intent}):
            continue
        for m in re.finditer(in_leaflet, sec, re.I):
            if (name in NEEDS_NEGATION_GUARD
                    and _NEGATED.search(sec[max(0, m.start() - 40):m.start()])):
                continue
            if name in HEDGE_GUARD:
                hedge, cancels = HEDGE_GUARD[name]
                back = sec[max(0, m.start() - _HEDGE_LOOKBACK):m.end()]
                fwd = sec[m.end():m.end() + _HEDGE_LOOKAHEAD]
                if hedge.search(back) and not cancels.search(fwd):
                    continue
            if re.search(in_answer, ans, re.I):
                break
            quote = sec[max(0, m.start() - 20):m.end() + 60]
            out.append((name, ' '.join(quote.split())))
            break
    return out


def dropped_escalation(answer, section_text):
    """
    True when the leaflet sends the reader for urgent help and the answer does
    not. Deliberately crude: it asks whether the answer escalates AT ALL, not
    whether it escalates for the same symptoms. Symptom-level comparison is
    check 19's machinery pointed the other way, and is the next thing to build.
    """
    return (ESCALATION_SOURCE.search(_norm(section_text)) is not None
            and ESCALATION_ANSWER.search(_norm(answer)) is None)
