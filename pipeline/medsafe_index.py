#!/usr/bin/env python3
"""
medsafe_index.py — the document -> medicine map, from Medsafe itself.

Everything else in this pipeline INFERS which medicine a leaflet is about, by
reading the leaflet. Medsafe already publishes the answer: its Consumer
Medicine Information index lists every CMI as

    <brand name>, <dose form>   ->   <pdf>

so the mapping we have been deriving from text exists as page structure. This
reads it and turns it into ground truth.

It also solves a second problem for free. The index carries the DOSE FORM, so
"Ventolin, Inhalation solution" and "Ventolin, Oral liquid" are distinguishable
— which is the open question about whether salbutamol's dose answer should
describe the inhaler or the syrup.

    python3 medsafe_index.py --html cmiindex.htm --out medsafe_index.json
    python3 medsafe_index.py --html cmiindex.htm --out medsafe_index.json \
        --corpus cmi_sections.jsonl        # also report coverage vs our corpus

The HTML is saved from https://www.medsafe.govt.nz/consumers/cmi/cmiindex.htm
(Ctrl+S, "HTML only"). No scraping loop, no rate limit, one file, and it can
be re-saved whenever Medsafe updates.
"""

import argparse
import json
import re
import sys
from collections import defaultdict
from html.parser import HTMLParser


class LinkParser(HTMLParser):
    """Minimal, dependency-free: collect (href, link text) for PDF links."""

    def __init__(self):
        super().__init__()
        self.links, self._href, self._buf = [], None, []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            href = dict(attrs).get('href', '')
            if '.pdf' in href.lower():
                self._href, self._buf = href, []

    def handle_data(self, data):
        if self._href is not None:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == 'a' and self._href is not None:
            text = ' '.join(''.join(self._buf).split())
            if text:
                self.links.append((self._href, text))
            self._href, self._buf = None, []


# Dose-form groups. The point is not a taxonomy — it is that a dose answer
# written from an inhaler leaflet must never be served for a syrup.
# Order matters: the first match wins, so the most specific patterns come
# first. Every pattern is \b-anchored -- without that, "Soft gelatin capsule"
# matched `gel` inside "gelatin" and Rydapt, an oral capsule, was tagged
# TOPICAL. A dose form is exactly the kind of field where a substring match is
# not good enough.
FORM_GROUPS = [
    ('eye_ear',   r'\beye\b|\bear\b|ophthalm|\botic\b|eye drops|ear drops'),
    # NASAL had no group at all, so "Nasal spray, suspension" matched
    # `suspension` and three nasal corticosteroids were filed as ORAL LIQUIDS.
    # "Take 5 mL" instead of "one spray into each nostril" is not a near miss.
    ('nasal',     r'\bnasal\b|nostril|\bnose\b|intranasal'),
    ('inhaled',   r'\binhal|nebulis|nebuliz|puffer|aerosol|dry powder|breezhaler|ellipta'),
    ('injection', r'\binject|infusion|\bvial\b|ampoule|pre-?filled|syringe|implant'),
    ('rectal_vaginal', r'suppositor|pessar|enema|\brectal\b|\bvaginal\b'),
    ('topical',   r'\bcream\b|\bointment\b|\bgel\b|\blotion\b|\bpatch\b|'
                  r'transdermal|\bfoam\b|shampoo|\bpaint\b|topical'),
    ('oral_liquid', r'oral liquid|oral solution|\bsyrup\b|suspension|elixir|'
                    r'\bmixture\b|oral drops'),
    # SUBLINGUAL before oral_solid: "Sublingual tablet" matches `\btablet`, and
    # a buprenorphine/naloxone film that is swallowed instead of held under the
    # tongue does not work at all.
    ('sublingual', r'sublingual|\bunder the tongue\b|oromucosal|\bbuccal\b'),
    ('oral_solid', r'\btablet|\bcapsule|\bcaplet|lozenge|granule|powder for oral|'
                   r'\bsachet|film[- ]coated'),
]


def form_group(text, brand=''):
    # Read the BRAND as well as the form. Medsafe lists Patanol as
    # "Patanol, Eye drops" / "solution" -- the form field alone says only
    # "solution", so eye drops were landing in `other`.
    t = ((text or '') + ' ' + (brand or '')).lower()
    for name, rx in FORM_GROUPS:
        if re.search(rx, t):
            return name
    return 'other'


def split_entry(text):
    """
    "Abilify, Tablet"                        -> ("Abilify", "Tablet")
    "2% Xylocaine DENTAL with Adrenaline (epinephrine) 1:80,000, Solution for injection"
                                             -> (brand, "Solution for injection")
    The dose form is the last comma-separated clause; a brand may itself
    contain commas, so split from the right, not the left.
    """
    i = text.rfind(',')
    if i <= 0:
        return text.strip(), ''
    return text[:i].strip(), text[i + 1:].strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--html', required=True, help='saved cmiindex.htm')
    ap.add_argument('--out', required=True)
    ap.add_argument('--corpus', help='cmi_sections.jsonl, to report coverage')
    args = ap.parse_args()

    p = LinkParser()
    p.feed(open(args.html, encoding='utf-8', errors='replace').read())

    docs = defaultdict(lambda: {'brands': [], 'forms': [], 'form_groups': set()})
    skipped = 0
    for href, text in p.links:
        fn = href.split('/')[-1].split('?')[0]
        if not fn.lower().endswith('.pdf'):
            skipped += 1
            continue
        brand, form = split_entry(text)
        # The index also links regulatory guidance PDFs; a real CMI entry names
        # a dose form. No dose form and no comma means it is not a medicine row.
        if not form and not re.search(r'\d|®|™', brand):
            skipped += 1
            continue
        d = docs[fn]
        if brand and brand not in d['brands']:
            d['brands'].append(brand)
        if form and form not in d['forms']:
            d['forms'].append(form)
        d['form_groups'].add(form_group(form, brand))

    out = {fn: {'brands': v['brands'], 'forms': v['forms'],
                'form_groups': sorted(v['form_groups'])}
           for fn, v in sorted(docs.items())}
    json.dump(out, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    multi = {fn: v for fn, v in out.items() if len(v['form_groups']) > 1}
    print(f'links with a .pdf href      {len(p.links)}')
    print(f'  skipped (not a CMI row)   {skipped}')
    print(f'distinct CMI documents      {len(out)}')
    print(f'distinct brand names        {len({b for v in out.values() for b in v["brands"]})}')
    print(f'documents covering >1 dose-form group  {len(multi)}'
          '   <- these need a formulation rule')
    for fn, v in list(multi.items())[:8]:
        print(f'    {fn:<34} {", ".join(v["form_groups"])}')

    if args.corpus:
        ours = {json.loads(l)['file'] for l in open(args.corpus, encoding='utf-8')}
        theirs = set(out)
        # Medsafe's filenames are case-inconsistent; compare case-insensitively.
        lo_t = {f.lower(): f for f in theirs}
        matched = {f for f in ours if f.lower() in lo_t}
        print(f'\nour corpus                  {len(ours)}')
        print(f'  named in the index        {len(matched)} ({len(matched)/len(ours):.0%})')
        print(f'  NOT in the index          {len(ours - matched)}')
        print(f'  in the index, not held    {len(theirs) - len(matched)}'
              '  <- CMIs published since the corpus was downloaded')

    print(f'\nwrote {args.out}')


if __name__ == '__main__':
    main()
