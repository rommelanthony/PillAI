#!/usr/bin/env python3
"""
glyphs.py — private-use characters sitting next to a dose figure.

WHY THIS EXISTS

FORTEO's dose section read "The usual dose is 20 g given once a day". The
leaflet says 20 micrograms. The microgram symbol had been extracted from the
PDF as U+F06D — a Private Use Area codepoint, which is what a PDF extractor
emits when a document uses the Symbol font and the extractor maps Symbol's
letter "m" (rendered as the glyph mu) straight through instead of translating
it. It displays as nothing, so the text reads "20 g": a million-fold error
sitting in the corpus, in a dose section, invisible.

The generator did not repeat it. It wrote "20 micrograms", which is right, and
which it got from its own knowledge of teriparatide rather than from the
leaflet. That is the part worth being alarmed about: the corpus was wrong, the
answer was right, and nothing in the pipeline knew either fact. A different
model, or the same model on a drug it knows less well, copies "20 g".

So the check belongs on the CORPUS, not on the answer. An answer check can only
ever ask whether the answer matches the source; it cannot tell you the source is
broken.

WHAT IT FLAGS

A private-use codepoint within two characters of a digit, in a section an
answer is written from (dose, used_for, side_effects), EXCLUDING the list
glyphs already known to be harmless.

Those exclusions carry the check. Measured over this corpus, 200 private-use
characters sit within two characters of a digit. 179 of them are U+F0B7, the
Symbol-font bullet, in list items like "\u25cf 2 tablets daily"; another 21 are
other list markers. Counting those would produce 33 findings in dose sections
alone, every one of them noise, and a check nobody reads is a check that is not
running.

What is left is the interesting set: a meaning-bearing symbol (mu, degree,
plus-minus, the comparison signs) or a codepoint nobody has classified yet,
sitting against a figure. On the corpus as it stands that is ZERO, because the
one real instance -- FORTEO -- has been repaired. The check is a tripwire for
the next leaflet that arrives with a unit missing, not a queue to work through.

If it ever reports something, do not fix the answer. Fix the section, then
regenerate that answer.
"""

import re
import unicodedata

# Unicode Private Use Area, Basic Multilingual Plane.
PUA_LO, PUA_HI = 0xE000, 0xF8FF

# How close to a digit a private-use character has to sit before it is
# suspected of being part of the figure. "20 <F06D>g" is a gap of one space.
NEAR_DIGIT = 2

# The Symbol-font mappings seen in Medsafe CMI PDFs. Only the ones that can
# change the MEANING of a dose are listed; the bullet glyphs are deliberately
# absent, because renaming a bullet fixes nothing and rewrites 310 documents.
SYMBOL_FONT = {
    0xF06D: ('μ', 'mu (micro)'),
    0xF06E: ('ν', 'nu'),
    0xF0B1: ('±', 'plus-minus'),
    0xF0B0: ('°', 'degree'),
    0xF0B3: ('≥', 'greater than or equal'),
    0xF0A3: ('≤', 'less than or equal'),
    0xF0B4: ('×', 'multiplication sign'),
}


# Private-use codepoints observed in this corpus that are list markers --
# bullets, tick boxes, arrows, dashes. They are ugly, they are everywhere
# (13,122 occurrences of U+F0B7 alone across 310 documents), and they cannot
# change what a dose means. Silenced by codepoint rather than by shape, so a
# NEW private-use character never inherits the exemption.
LIST_GLYPHS = {
    0xF0B7, 0xF0A7, 0xF0D2, 0xF6DA, 0xF6DB, 0xF071, 0xF0DA, 0xF04F,
    0xF02D, 0xF020, 0xF0E0, 0xF0E2, 0xF0D8, 0xF0D4, 0xF0BE, 0xF0F1,
}

# The sections an answer is written from. A private-use character in a storage
# or warnings section cannot corrupt a dose figure in an answer.
GRADED_SECTIONS = ('dose', 'used_for', 'side_effects')


def _is_pua(ch):
    return PUA_LO <= ord(ch) <= PUA_HI


def suspects(text):
    """
    Every private-use character sitting within NEAR_DIGIT of a digit.

    Returns a list of (index, char, codepoint, suggested_replacement, quote).
    suggested_replacement is None when the codepoint is not a known Symbol-font
    mapping — those still need a human, they just cannot be auto-repaired.
    """
    t = text or ''
    out = []
    for i, ch in enumerate(t):
        if not _is_pua(ch):
            continue
        lo = max(0, i - NEAR_DIGIT - 1)
        window = t[lo:i] + t[i + 1:i + NEAR_DIGIT + 2]
        if not any(c.isdigit() for c in window):
            continue
        if ord(ch) in LIST_GLYPHS:
            continue
        fix, name = SYMBOL_FONT.get(ord(ch), (None, None))
        quote = ' '.join(t[max(0, i - 30):i + 30].split())
        out.append((i, ch, ord(ch), fix, name, quote))
    return out


def repair(text):
    """
    Apply the known Symbol-font mappings. Leaves unknown private-use
    characters alone rather than guessing: an unknown glyph next to a dose
    figure is a thing to look at, not a thing to silently rewrite.
    """
    if not text:
        return text
    return ''.join(SYMBOL_FONT.get(ord(c), (c, None))[0] if _is_pua(c) else c
                   for c in text)


# ── self-test ────────────────────────────────────────────────────────────────
# The positive cases are the real FORTEO string and variants of it. The
# negative cases are the shapes this corpus is full of: private-use bullets in
# running prose, which must stay silent.
# Built with chr() on purpose. These codepoints are invisible in an editor and
# do not survive a copy-paste, a diff view, or a careless encoding change. A
# test whose fixtures can silently become empty strings is not a test.
MU   = chr(0xF06D)   # Symbol-font "m" -> mu. The FORTEO bug.
DEG  = chr(0xF0B0)   # Symbol-font degree sign.
BULL = chr(0xF0B7)   # Symbol-font bullet. 13,122 of these in the corpus.

CASES = [
    # text, how many suspects
    (f'The usual dose is 20 {MU}g given once a day.', 1),   # the real one
    (f'Give 5 {MU}g/kg over 20 minutes.', 1),
    (f'Store below 25{DEG}C. Protect from light.', 1),
    ('The dose is 20 \u03bcg once a day.', 0),   # already a proper mu
    ('The usual dose is 20 mg once a day.', 0),   # nothing odd
    (f'{BULL} muscle aches {BULL} muscle spasms', 0),
    (f'{BULL} rash {BULL} diarrhoea {BULL} headache', 0),
    # A bullet in prose sits eleven characters from the digit, so it stays
    # silent. This case pins that distance: it is the whole reason 13,000
    # private-use characters in this corpus produce no findings.
    (f'Take 2 tablets. {BULL} Swallow them whole.', 0),
    # A bullet sitting directly against a figure stays silent too -- it is in
    # LIST_GLYPHS. This is the case that decides whether the check is readable
    # or is 33 findings of noise in the dose sections alone.
    (f'{BULL} 2 tablets daily', 0),
    # An UNCLASSIFIED private-use character against a figure fires, even though
    # nothing is known about it. That is the point: the exemption is by
    # codepoint, so a new glyph never inherits it.
    (f'The dose is 20 {chr(0xE123)}g daily', 1),
    ('', 0),
]

REPAIRS = [
    (f'The usual dose is 20 {MU}g given once a day.',
     'The usual dose is 20 \u03bcg given once a day.'),
    (f'Store below 25{DEG}C.', 'Store below 25\u00b0C.'),
    (f'{BULL} muscle aches', f'{BULL} muscle aches'),   # unknown: left alone
    ('plain text, nothing to do', 'plain text, nothing to do'),
]


def run(verbose=True):
    bad = []
    for text, want in CASES:
        got = len(suspects(text))
        ok = got == want
        if not ok:
            bad.append(('suspects', repr(text[:40]), want, got))
        if verbose:
            print(f'  {"ok  " if ok else "FAIL"} suspects {text[:44]!r} -> {got}')
    for text, want in REPAIRS:
        got = repair(text)
        ok = got == want
        if not ok:
            bad.append(('repair', repr(text[:40]), want, got))
        if verbose:
            print(f'  {"ok  " if ok else "FAIL"} repair   {text[:44]!r}')
    n = len(CASES) + len(REPAIRS)
    if verbose:
        print(f'\n{n - len(bad)}/{n} pass')
    return bad


if __name__ == '__main__':
    import sys
    sys.exit(1 if run() else 0)
