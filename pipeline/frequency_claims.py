#!/usr/bin/env python3
"""
frequency_claims.py — how often a side effect happens is a claim like any other.

THE FAILURE THIS CATCHES

    Amiodarone (Aratac), our answer:
        "Common effects include nausea, vomiting, constipation, loss of
         appetite, headache, dizziness, tiredness, sleep problems..."

    The Aratac leaflet uses the word "common" exactly twice: once in "answers
    some common questions about ARATAC", and once in a sentence welded across
    two columns. It never grades a single side effect.

So the word "Common" in that answer is ours. It tells a reader something about
likelihood — that they should expect these, and by implication not worry — that
no approved source says. Every other check passes it: the side effects
themselves are all in the leaflet, in the right medicine, under the right
heading, with no invented figure.

A third-pass review flagged 76 answers in this class. A sample was checked
against the leaflets by hand and the class held up, which is why this exists.

WHAT COUNTS

Only a frequency GRADING, not a hedge. "May cause" and "some people" are the
generator being careful and are not claims about incidence. "Common",
"uncommon", "rare", "often" and "most people" are the vocabulary CMIs use when
they grade, so using one when the leaflet did not grade is putting a number on
something the source left unquantified.

The leaflet's own boilerplate is excluded: nearly every CMI says it "answers
some common questions", and reading that as a frequency grading would let every
answer in the corpus claim whatever it liked.
"""

import re

# What the ANSWER said about how often.
GRADED = re.compile(
    r'\b(?:very\s+common|common|uncommon|rare(?:ly)?|often|frequently|'
    r'most\s+people|many\s+people|in\s+most\s+cases)\b', re.I)

# The same vocabulary in the LEAFLET means it graded, and the answer may too.
# `common questions` is the CMI's own furniture, not a grading.
BOILERPLATE = re.compile(r'\bcommon\s+questions\b|\bcommonly\s+asked\b', re.I)


def _graded_terms(text):
    t = BOILERPLATE.sub(' ', re.sub(r'\s+', ' ', text or ''))
    return sorted({m.group(0).lower() for m in GRADED.finditer(t)})


def ungraded_source(answer, section_text):
    """
    The frequency words the answer uses when its section grades nothing.

    Returns [] when the leaflet grades at all — deciding whether the answer
    graded the RIGHT effect is a judgement about which symptom sits in which
    band, and that belongs to a pharmacist reading both. This check only
    catches the clear case: the source quantified nothing and the answer did.
    """
    if _graded_terms(section_text):
        return []
    return _graded_terms(answer)
