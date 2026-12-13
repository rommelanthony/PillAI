#!/usr/bin/env python3
"""
parse_datasheet.py - read a Medsafe Data Sheet (the prescriber document) into
the same five section keys the consumer-leaflet parser produces (13 Dec 2026).

Used only for medicines that have no consumer leaflet (CMI). The CMI stays the
source of truth wherever one exists; generate_answers.py never reads a data
sheet for a medicine that has a live CMI.

New Zealand data sheets use one numbered layout (since 2017):

    4.1 Therapeutic indications            -> used_for
    4.2 Dose and method of administration  -> dose   (+ 4.9 Overdose appended)
    4.3 Contraindications                  -> warnings
    4.4 Special warnings and precautions   -> warnings
    4.6 Fertility, pregnancy and lactation -> warnings
    4.7 Effects on ability to drive        -> warnings
    4.8 Undesirable effects                -> side_effects
    6.4 Special precautions for storage    -> storage

Older data sheets use unnumbered capitals (INDICATIONS, DOSAGE AND
ADMINISTRATION, ADVERSE EFFECTS, ...); those are read too.

A heading is only taken when the WHOLE line (or the number line plus the next
line) is a known heading. "see section 4.4" inside a paragraph is never a
heading, and neither is a table row that starts with a number.

Running headers and footers (product name, "Page 3 of 12") are removed: any
short line that appears on at least half the pages.

    python parse_datasheet.py file.pdf [...]        # print what it finds
"""
import re, sys
from collections import Counter
from pathlib import Path

# number -> (title pattern, role). role is the section key, 'stop' (ends the
# previous section, kept nowhere) or 'overdose'.
NUMBERED = {
    '1':   (r'product name|name of the medicine', 'stop'),
    '2':   (r'qualitative and quantitative composition', 'stop'),
    '3':   (r'pharmaceutical form', 'stop'),
    '4':   (r'clinical particulars', 'stop'),
    '4.1': (r'therapeutic indications?|indications?', 'used_for'),
    '4.2': (r'dose and method of administration|posology and method of administration|dosage and (?:method of )?administration|dose', 'dose'),
    '4.3': (r'contraindications?', 'warnings'),
    '4.4': (r'special warnings and (?:special )?precautions(?: for use)?|warnings and precautions', 'warnings'),
    '4.5': (r'interactions? with other medicines.*|interactions?.*', 'stop'),
    '4.6': (r'fertility,? pregnancy and lactation|pregnancy and lactation|use in pregnancy.*', 'warnings'),
    '4.7': (r'effects? on (?:the )?ability to drive.*', 'warnings'),
    '4.8': (r'undesirable effects|adverse effects|adverse reactions|side effects', 'side_effects'),
    '4.9': (r'overdose|overdosage', 'overdose'),
    '5':   (r'pharmacological properties', 'stop'),
    '5.1': (r'pharmacodynamic properties', 'stop'),
    '5.2': (r'pharmacokinetic properties', 'stop'),
    '5.3': (r'preclinical safety data', 'stop'),
    '6':   (r'pharmaceutical particulars', 'stop'),
    '6.1': (r'list of excipients', 'stop'),
    '6.2': (r'incompatibilities', 'stop'),
    '6.3': (r'shelf life', 'stop'),
    '6.4': (r'special precautions for storage', 'storage'),
    '6.5': (r'nature and contents of (?:the )?container', 'stop'),
    '6.6': (r'special precautions for disposal.*', 'stop'),
    '6.7': (r'physicochemical properties', 'stop'),
    '7':   (r'medicine schedule', 'stop'),
    '8':   (r'sponsor(?: details)?', 'stop'),
    '9':   (r'date of first approval', 'stop'),
    '10':  (r'date of revision(?: of the text)?', 'revision'),
}
# Old (pre-2017) layout: an upper-case line that is exactly one of these.
OLD = [
    (r'indications?(?: and usage)?|therapeutic indications', 'used_for'),
    (r'dosage and administration|dose and method of administration|dosage', 'dose'),
    (r'contraindications?', 'warnings'),
    (r'warnings and precautions|precautions|warnings', 'warnings'),
    (r'use in pregnancy|pregnancy and lactation', 'warnings'),
    (r'effects on ability to drive.*', 'warnings'),
    (r'adverse effects|adverse reactions|undesirable effects|side effects', 'side_effects'),
    (r'overdosage|overdose', 'overdose'),
    (r'storage(?: conditions)?|special precautions for storage', 'storage'),
    (r'interactions?(?: with other medicines)?|drug interactions', 'stop'),
    (r'name of the medicine|description|pharmacology|clinical trials|presentation|'
     r'medicine classification|name and address of the sponsor|sponsor|date of preparation|'
     r'pharmacokinetics|pharmacodynamics|chemical structure|excipients|package quantities', 'stop'),
]
NUM_RX = re.compile(r'^\s*(\d{1,2}(?:\.\d{1,2})?)\.?\s*(.*?)\s*$')
PAGE_RX = re.compile(r'^\s*(?:page\s*)?\d+\s*(?:of|/)\s*\d+\s*$', re.I)
KEYS = ('used_for', 'dose', 'side_effects', 'warnings', 'storage')
CANON = {'used_for': 'What it is used for (data sheet 4.1)',
         'dose': 'Dose and method of administration (data sheet 4.2)',
         'side_effects': 'Undesirable effects (data sheet 4.8)',
         'warnings': 'Contraindications, warnings, pregnancy, driving (data sheet 4.3-4.7)',
         'storage': 'Storage (data sheet 6.4)'}
MONTHS = {m: i for i, m in enumerate(
    'january february march april may june july august september october november december'.split(), 1)}


def _clean_title(t):
    return re.sub(r'\s+', ' ', t.replace('–', '-')).strip(' .:').lower()


def strip_running(pages):
    """Drop short lines that repeat on at least half the pages (headers, footers)."""
    if len(pages) < 3:
        rep = set()
    else:
        c = Counter()
        for p in pages:
            c.update({l.strip() for l in p.splitlines() if 0 < len(l.strip()) <= 90})
        rep = {l for l, n in c.items() if n >= max(3, len(pages) / 2)}
    out = []
    for p in pages:
        for l in p.splitlines():
            s = l.strip()
            if s in rep or PAGE_RX.match(s):
                continue
            out.append(l.rstrip())
    return out


def find_headings(lines):
    """[(line index, end index of heading, role, number-or-title)] in order."""
    hits, i, n = [], 0, len(lines)
    numbered_seen = 0
    while i < n:
        s = lines[i].strip()
        m = NUM_RX.match(s) if s else None
        if m and m.group(1) in NUMBERED:
            num, title = m.group(1), m.group(2)
            pat, role = NUMBERED[num]
            end = i
            if not title and i + 1 < n:          # "4.1" alone, title on the next line
                end = i + 1
                title = lines[i + 1].strip()
            if title and len(title) <= 90 and re.fullmatch(pat, _clean_title(title)):
                hits.append((i, end, role, num))
                numbered_seen += 1
                i = end + 1
                continue
        i += 1
    if numbered_seen >= 3:
        return hits
    # old layout
    hits = []
    for i, l in enumerate(lines):
        s = l.strip()
        if not s or len(s) > 70 or s != s.upper() or not re.search('[A-Z]', s):
            continue
        t = _clean_title(s)
        for pat, role in OLD:
            if re.fullmatch(pat, t):
                hits.append((i, i, role, t))
                break
    return hits


def revision_date(text):
    m = re.search(r'date of (?:revision|preparation)[^\n]*\n?\s*(.{0,80})', text, re.I)
    if not m:
        return None
    s = m.group(0)
    d = re.search(r'(\d{1,2})\s+(' + '|'.join(MONTHS) + r')\s+(\d{4})', s, re.I)
    if d:
        return f'{d.group(3)}-{MONTHS[d.group(2).lower()]:02d}-{min(int(d.group(1)), 28):02d}'
    d = re.search(r'(\d{1,2})[/.](\d{1,2})[/.](\d{4})', s)
    if d:
        return f'{d.group(3)}-{int(d.group(2)):02d}-{min(int(d.group(1)), 28):02d}'
    d = re.search(r'(' + '|'.join(MONTHS) + r')\s+(\d{4})', s, re.I)
    if d:
        return f'{d.group(2)}-{MONTHS[d.group(1).lower()]:02d}-01'
    return None


def parse_pages(pages):
    """pages: list of page texts. Returns {'sections': {key: {heading, body}}, ...}."""
    lines = strip_running(pages)
    hits = find_headings(lines)
    parts = {}
    for j, (start, end, role, label) in enumerate(hits):
        stop = hits[j + 1][0] if j + 1 < len(hits) else len(lines)
        body = '\n'.join(lines[end + 1:stop]).strip()
        body = re.sub(r'\n{3,}', '\n\n', body)
        if role in ('stop', 'revision') or not body:
            continue
        parts.setdefault(role, []).append((label, body))
    secs = {}
    for k in KEYS:
        chunks = parts.get(k, [])
        if k == 'dose' and parts.get('overdose'):
            chunks = chunks + [('Overdose', b) for _, b in parts['overdose']]
        if not chunks:
            continue
        if k == 'warnings' or (k == 'dose' and len(chunks) > 1):
            body = '\n\n'.join(f'{_label(l)}:\n{b}' for l, b in chunks)
        else:
            body = '\n\n'.join(b for _, b in chunks)
        secs[k] = {'heading': CANON[k], 'body': body}
    text = '\n'.join(pages)
    return {'sections': secs, 'layout': 'numbered' if any(re.match(r'\d', str(h[3])) for h in hits) else 'old',
            'revised': revision_date(text), 'headings_found': [h[3] for h in hits],
            'missing': [k for k in ('used_for', 'dose', 'side_effects') if k not in secs]}


def _label(l):
    names = {'4.2': 'Dose', '4.3': 'Do not use if (contraindications)', '4.4': 'Warnings and precautions',
             '4.6': 'Pregnancy and breastfeeding', '4.7': 'Driving and using machines'}
    return names.get(l, l[:1].upper() + l[1:] if l else l)


def extract_pages(pdf_path):
    import pymupdf
    with pymupdf.open(pdf_path) as doc:
        return [page.get_text() for page in doc]


def parse(pdf_path):
    pages = extract_pages(pdf_path)
    if not ''.join(pages).strip():
        return {'file': Path(pdf_path).name, 'error': 'no text extracted (scanned?)', 'sections': {}}
    out = parse_pages(pages)
    out['file'] = Path(pdf_path).name
    out['text'] = '\n'.join(pages)
    return out


if __name__ == '__main__':
    for f in sys.argv[1:]:
        r = parse(f)
        print(f'== {r["file"]}: layout {r.get("layout")}, revised {r.get("revised")}, '
              f'missing {r.get("missing")}, headings {r.get("headings_found")}')
        for k, s in r['sections'].items():
            print(f'  [{k}] {len(s["body"])} chars: {s["body"][:160]!r}')
