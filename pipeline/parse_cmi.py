#!/usr/bin/env python3
"""
parse_cmi.py — split a Medsafe Consumer Medicine Information PDF into sections.

v2, rewritten after auditing 150 documents sampled across the full 1,404-file
corpus. See pill-ai-cmi-parsing-check.md.

Two findings from that audit drove this version:

  1. 150/150 documents contained all three sections the app needs. The corpus
     IS structured. Good news.

  2. Roughly a third of documents are two-column PDFs, and naive text
     extraction interleaves the columns — which scrambles the heading strings
     themselves. Real examples from the corpus:

         "What used for REKOVELLE is"          (rekovelle.pdf)
         "What for Frisium is used"            (frisium.pdf)
         "How INHALER to use QVAR"             (qvar.pdf)
         "Before HEPARIN you INJECTION are given"
         "While Pradaxa you are taking"

     Exact-string or ordered-regex matching fails on all of these even though
     the sections plainly exist. So v2 does two things differently:
       - extracts text block-by-block in reading order where possible
       - matches headings on an UNORDERED token set, not a regex

Usage:
    python3 parse_cmi.py path/to/cmi.pdf
    python3 parse_cmi.py --audit path/to/pdfs/*.pdf
    python3 parse_cmi.py --json  path/to/pdfs/*.pdf > sections.jsonl

Requires: pymupdf   (falls back to `pdftotext -layout`)
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

# ─────────────────────────────────────────────────────────────────────────────
# Template detection
# ─────────────────────────────────────────────────────────────────────────────
# Observed distribution over the 150-document sample:
#   A  99  (66%)   legacy AU/NZ CMI
#   B  48  (32%)   current AU CMI (2021 numbered format)
#   C   0  ( 0%)   EU Package Leaflet — rarer than an early 15-doc sample implied
#   OTHER 3 ( 2%)  older or bespoke layouts; sections still present
#
# Order matters: estrofem.pdf is structurally an EU leaflet but carries a
# "What is in this leaflet:" contents line, so a naive A-check would claim it.
# C is therefore tested before A.

TEMPLATE_MARKERS = [
    ('B', re.compile(
        r'Consumer Medicine Information \(CMI\) summary'
        r'|TGA Consumer Medicine Information Template'
        r'|^\s*\d*\.?\s*Why am I (using|taking|being given)\b'
        r'|^\s*\d*\.?\s*Why is my child being given\b', re.I | re.M)),
    ('C', re.compile(
        r'Package Leaflet'
        r'|^\s*\d\.\s*WHAT .{0,80}? IS AND WHAT IT IS USED FOR', re.I | re.M)),
    ('A', re.compile(
        r'^\s*(What is in this leaflet|About this leaflet)\??:?\s*$', re.I | re.M)),
]

# ─────────────────────────────────────────────────────────────────────────────
# Heading matching — unordered token sets
# ─────────────────────────────────────────────────────────────────────────────
# A heading matches if it contains ALL tokens of any REQUIRED group and none of
# the EXCLUDE tokens. Order is ignored, which is what survives column scrambling.
# Every variant below was observed in the corpus.

SECTION_RULES = {
    'used_for': {
        'any': [
            {'what', 'used', 'for'},          # What X is used for / What used for X is
            {'what', 'is', 'for'},            # What X is for
            {'what', 'taken', 'for'},         # What FERODAN is taken for
            {'why', 'using'},                 # Why am I using X?
            {'why', 'taking'},                # Why am I taking IBRANCE?
            {'why', 'given'},                 # Why am I being given / Why is my child being given
            {'why', 'receiving'},             # Why am I receiving SHINGRIX?
            {'why', 'prescribed'},
            {'why', 'need'},
        ],
        # 'section' excludes cross-references like "see Section 1. Why am I
        # receiving SHINGRIX? in the full CMI", which otherwise beat the heading.
        'exclude': {'leaflet', 'contains', 'looks', 'section'},
    },
    'dose': {
        'any': [
            {'how', 'take'}, {'how', 'taking'},
            {'how', 'use'},  {'how', 'using'},
            {'how', 'given'},                 # How X is given / How will I be given
            {'how', 'have'},                  # How to have NEUPOGEN
            {'how', 'much'},                  # How much to take
            {'using'},                        # "Using Zoladex", "Using STELARA"
        ],
        'exclude': {'leaflet', 'store', 'storage', 'looks', 'contains', 'while',
                    'before', 'stop', 'forget', 'miss', 'missed', 'overdose', 'too'},
    },
    'side_effects': {
        'any': [
            {'side', 'effects'},
            {'sideeffects'},                  # after hyphen stripping: "Side-Effects"
            {'unwanted', 'effects'},          # POSSIBLE UNWANTED EFFECTS
            {'adverse', 'effects'},
        ],
        'exclude': {'reporting', 'report'},
    },
    'warnings': {
        'any': [{'before', 'take'}, {'before', 'use'}, {'before', 'given'},
                {'before', 'treatment'}, {'know', 'before'}],
        'exclude': set(),
    },
    'storage': {
        'any': [{'storage'}, {'store'}, {'looking', 'after'}],
        'exclude': {'stored'},
    },
}

# Lines at or after these end the useful content.
TAIL = re.compile(
    r'^\s*(product (details|description)|sponsor|who distributes|who supplies|'
    r'supplier|date of preparation|further information|document approval)\b', re.I)

# Unreplaced template placeholders. These appear in REAL production leaflets —
# observed in oxycodone, panadolOsteo, cequa, opsumit. They must never reach a
# user, so flag the document rather than serve it.
PLACEHOLDER = re.compile(r'\[(trade name|medicine name|list the|insert|product name)[^\]]*\]', re.I)

# NZ-hosted but Australian-oriented content: AUST R numbers, TGA-only adverse
# event reporting. Not a parse failure, but a content-quality flag for a NZ app.
AUSTRALIAN = re.compile(r'\bAUST\s?R\b|Therapeutic Goods Administration|www\.tga\.gov\.au', re.I)

REQUIRED = ('used_for', 'dose', 'side_effects')

_WORD = re.compile(r"[a-z0-9]+")


def tokens(line: str) -> set:
    """Lowercase word set. Hyphens are stripped so 'Side-Effects' -> {sideeffects}."""
    cleaned = re.sub(r'[®™©]', ' ', line.lower())
    cleaned = re.sub(r'(\w)-(\w)', r'\1\2', cleaned)      # side-effects -> sideeffects
    return set(_WORD.findall(cleaned))


def looks_like_heading(line: str) -> bool:
    """
    Cheap structural filters before token matching. Without these, ordinary
    prose gets classified as a heading — e.g. the sentence
        "are the most commonly reported side effects."
    contains {side, effects} and would otherwise outrank the real heading.
    """
    s = line.strip()
    if not s or len(s) > 120:
        return False
    if s.endswith(('.', ',', ';', ':')) and not s.endswith('...'):
        return False                          # sentences end in punctuation
    first = re.sub(r'^[\d\.\)\s•\-–]+', '', s)[:1]
    if first and first.islower():
        return False                          # headings don't start lowercase
    return True


def classify_tokens(line: str) -> str | None:
    """Token matching only — no structural filters."""
    t = tokens(line)
    if not t or len(t) > 14:                 # long lines are body text
        return None
    for key, rule in SECTION_RULES.items():
        if t & rule['exclude']:
            continue
        for group in rule['any']:
            if not group <= t:
                continue
            # The bare {'using'} rule exists for real headings like "Using
            # Zoladex". But two-column extraction also leaves the lone fragment
            # "using" -- the tail of "While you are using X", whose body is the
            # driving/alcohol/pregnancy block, not dosing. The 'while' in this
            # rule's exclude list never fires, because "While you are" ended up
            # on a different line.
            #
            # 127 of 1,399 dose sections were this: a dose answer built from
            # "be careful when driving". Require a second word.
            if group == {'using'}:
                # This group exists for real headings like "Using Zoladex" or
                # "Using STELARA", where `using` LEADS the heading and a product
                # name follows.
                #
                # Two-column extraction also strands the tail of "Things to be
                # careful of while taking or using X" as its own line -- "or
                # using", "taking or using", or bare "using". Those classify as
                # dose on an unordered token match, and their body is the
                # driving/alcohol/pregnancy block. 127 of 1,399 dose sections
                # were this: a dose answer opening with "be careful when
                # driving".
                #
                # Word ORDER is the only thing that separates the two, so this
                # one rule looks at the line rather than the token set.
                w = re.findall(r"[a-z]+", line.lower())
                if len(w) < 2 or w[0] != 'using':
                    continue
            return key
    return None


def classify_heading(line: str) -> str | None:
    if not looks_like_heading(line):
        return None
    return classify_tokens(line)


def tidy_heading(line: str) -> str:
    """
    Column interleaving welds the tail of the previous paragraph onto the
    heading line:

        "You may need to read it again. What Abilify Maintena is used for"
        "More severe symptoms of low blood sugar levels, including: ... Storage"
        "Swelling of the hands, ankles How is Sodium Chloride Injection BP given"

    The body boundary is still right — the section starts on the NEXT line — so
    this only repairs the stored label. Return the SHORTEST trailing run of
    words that still classifies as the same section, which is the real heading.

    Two bugs the first version had, both of which left the prose in place:

      * it asked classify_tokens() about the whole line first, and a welded
        line usually blows the 14-token "this is body text" cap, so the answer
        was None and it gave up before trying any suffix;
      * when the anchor word was the LAST word ("... disorientation Storage"),
        every suffix matched, the loop never hit its exit branch, and it fell
        through to returning the line unchanged.

    Scanning every suffix and keeping the last one that matches fixes both:
    suffixes get shorter as `start` grows, so the final match IS the shortest.
    Token matching is monotone — dropping words can only remove tokens — so a
    suffix can never regain a match once it loses one.
    """
    s = line.strip()
    words = s.split()
    if len(words) < 2:
        return s
    key, best = None, None
    for start in range(len(words)):
        k = classify_tokens(' '.join(words[start:]))
        if not k:
            continue
        if key is None:
            key = k                      # the section this heading really is
        if k == key:
            best = start
    if best is None:
        return s
    out = ' '.join(words[best:])
    # One narrow right-hand repair: a heading that ends in a comma plus a word
    # or two is prose the anchor dragged along — "... may cause side effects,
    # such". Cutting at that comma is safe; trimming trailing words in general
    # is NOT, because it eats real headings ("How much to take" -> "How much").
    m = re.match(r'^(.*?),\s+\S+(?:\s+\S+)?$', out)
    if m and classify_tokens(m.group(1)) == key:
        out = m.group(1)
    return out.strip(' ,;:.-–')


def extract_text(pdf_path: Path) -> str:
    """
    Plain page.get_text() — the PDF's own text order.

    An earlier version sorted blocks into columns by page midpoint, to fix
    word-scrambled headings like "What used for REKOVELLE is". That scrambling
    turned out to be an artefact of a DIFFERENT extractor (Google Drive's), not
    of PyMuPDF: extract rekovelle.pdf or qvar.pdf with plain get_text() and the
    headings come out clean.

    Worse, the column sort actively corrupted bodies. Many CMI leaflets are
    THREE columns (ZyvoxTabs.pdf has block x-starts at 42/222/402), so a
    midpoint split interleaved unrelated columns — splicing a list of tricyclic
    antidepressants into Zyvox's "How Zyvox is given" section. In a medicines
    corpus that is far worse than a missing section: it is plausible-looking
    contaminated source text.

    get_text(sort=True) was tested too and is worse still on the same document.
    """
    try:
        import pymupdf
    except ImportError:
        try:
            return subprocess.run(['pdftotext', str(pdf_path), '-'],
                                  capture_output=True, timeout=60
                                  ).stdout.decode('utf-8', 'replace')
        except Exception:
            return ""
    try:
        with pymupdf.open(pdf_path) as doc:
            return "\n".join(page.get_text() for page in doc)
    except Exception as err:
        print(f"  {pdf_path.name}: {err}", file=sys.stderr)
        return ""


def detect_template(text: str) -> str | None:
    for name, rx in TEMPLATE_MARKERS:
        if rx.search(text):
            return name
    return None


def split_sections(text: str) -> dict:
    """Template-independent: heading classification is by token set, not template."""
    lines = text.splitlines()
    hits = []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if not s or len(s) > 120:
            i += 1
            continue

        key = classify_heading(s)
        end_line = i

        # Large-font headings are emitted as separate text blocks, one fragment
        # per line, sometimes with blank lines between. Real examples:
        #     "What" / "Capoten" / "" / "used for"          capoten.pdf
        #     "WHAT EMTRIVA CAPSULES" / "" / "ARE USED FOR" emtriva.pdf
        #     "What PHARMACOR" / "VARENICLINE" / "is used for"
        # No single fragment classifies, so accumulate up to 4 short fragments
        # (skipping blanks) and test each progressive join.
        if not key and len(s) < 40:
            frag, joined = [s], s
            j = i + 1
            while j < len(lines) and len(frag) < 4 and len(joined) < 90:
                nxt = lines[j].strip()
                if not nxt:
                    j += 1
                    continue                  # blank lines are layout, not content
                if len(nxt) > 40:
                    break                     # body text — stop accumulating
                frag.append(nxt)
                joined = ' '.join(frag)
                k = classify_heading(joined)
                if k:
                    key, s, end_line = k, joined, j
                    break
                j += 1

        if key:
            hits.append((end_line, key, s))
            i = end_line + 1
        else:
            i += 1
    if not hits:
        return {}

    # Build the candidate body for every hit first.
    candidates = {}
    for idx, (start, key, heading) in enumerate(hits):
        end = hits[idx + 1][0] if idx + 1 < len(hits) else len(lines)
        body_lines = lines[start + 1:end]
        for n, ln in enumerate(body_lines):
            if TAIL.match(ln.strip()):
                body_lines = body_lines[:n]
                break
        body = "\n".join(body_lines).strip()
        candidates.setdefault(key, []).append((heading, body))

    # Choosing between candidates for the same section.
    #
    # THE SUMMARY TRAP: template B repeats every heading twice — a short CMI
    # summary block, then the real leaflet — so the full section must win over
    # the summary. "Largest body" achieves that.
    #
    # But largest-body ALONE is wrong: column interleaving produces long lines
    # that contain the section's keywords in running prose, e.g.
    #     "It is not known whether many of these side effects are due to taking"
    # Those can carry a bigger body than the genuine heading and hijack the
    # section — 39% of side_effects sections on a first full-corpus run.
    #
    # Real CMI headings are short. So rank on (looks like a heading, then body
    # size): prefer candidates under HEADING_MAX chars, and only fall back to
    # long ones when there is nothing better.
    HEADING_MAX = 60
    out = {}
    for key, opts in candidates.items():
        opts = [(h, b) for h, b in opts if len(b) >= 25]
        if not opts:
            continue

        # CMI sections have subsections that match the same rules: "How to take
        # it", "How much to take", "How long to take it" are all `dose`. Picking
        # only the biggest gave Abilify a dose answer covering how LONG to take
        # it and not how MUCH — correct in kind, dangerously partial in content.
        # Keep every candidate, in document order, so the section is complete.
        #
        # Template B repeats its headings in the CMI summary block, so drop any
        # candidate whose body is contained in another (the summary version).
        norms = [' '.join(b.split()) for _, b in opts]
        keep = []
        for i, (h, b) in enumerate(opts):
            # Compare on the opening of the body, not the whole thing: the
            # summary version often carries a trailing navigation line
            # ("Where to find information in this leaflet:") that stops it
            # being a clean substring of the full section.
            first_line = next((ln.strip() for ln in b.splitlines() if ln.strip()), '')
            probe = ' '.join(first_line.split())[:80]
            if probe and any(i != j and len(norms[j]) > len(norms[i])
                             and probe in norms[j] for j in range(len(norms))):
                continue                      # summary duplicate of a fuller part
            keep.append((h, b))
        if not keep:
            keep = [max(opts, key=lambda hb: len(hb[1]))]

        # Label the section with the most heading-like of its parts.
        heading = min((h for h, _ in keep),
                      key=lambda h: (len(h) > HEADING_MAX, len(h)))
        out[key] = {
            'heading': tidy_heading(heading),
            'body': "\n\n".join(b for _, b in keep).strip(),
            'parts': len(keep),
        }
    return out


def parse(pdf_path: Path) -> dict:
    text = extract_text(pdf_path)
    if not text.strip():
        return {'file': pdf_path.name, 'error': 'no text extracted (scanned?)'}
    sections = split_sections(text)
    return {
        'file': pdf_path.name,
        'template': detect_template(text) or 'OTHER',
        'chars': len(text),
        'sections': sections,
        'missing': [k for k in REQUIRED if k not in sections],
        'has_placeholder': bool(PLACEHOLDER.search(text)),
        'australian_content': bool(AUSTRALIAN.search(text)),
    }


def collect_pdfs(paths):
    """
    Accept a folder, individual files, or a glob.

    PowerShell does NOT expand *.pdf before handing arguments to Python, unlike
    bash — so `parse_cmi.py --audit C:\\pdfs\\*.pdf` arrives as one literal
    string. Passing a FOLDER is the reliable cross-platform form; globs are
    expanded here as a courtesy.
    """
    out = []
    for p in paths:
        path = Path(p)
        if path.is_dir():
            out.extend(sorted(path.rglob('*.pdf')))
        elif path.exists():
            out.append(path)
        elif any(ch in str(p) for ch in '*?['):
            parent = path.parent if str(path.parent) not in ('', '.') else Path('.')
            out.extend(sorted(parent.glob(path.name)))
        else:
            print(f"  not found: {p}", file=sys.stderr)
    return out


def main():
    ap = argparse.ArgumentParser(
        description='Split Medsafe CMI PDFs into sections. Pass a FOLDER.')
    ap.add_argument('pdfs', nargs='+',
                    help='folder containing the PDFs (recommended), or individual files')
    ap.add_argument('--json', action='store_true', help='JSONL to stdout')
    ap.add_argument('--out', help='write JSONL to this file as UTF-8. Prefer this '
                                  'over "> file" on Windows: the console encoding '
                                  'is cp1252, which cannot encode the private-use '
                                  'bullet (U+F0B7) that Symbol-font CMIs are full '
                                  'of, and PowerShell redirection writes UTF-16 '
                                  'besides.')
    ap.add_argument('--audit', action='store_true', help='coverage report')
    args = ap.parse_args()

    files = collect_pdfs(args.pdfs)
    if not files:
        sys.exit("No PDFs found.\n"
                 "Pass the FOLDER, e.g.:\n"
                 r"  python parse_cmi.py --audit C:\Users\romme\projects\Pill-AI\medsafe_CMI_pdfs")
    if not args.json:
        print(f"Found {len(files)} PDFs\n", file=sys.stderr)

    results = [parse(p) for p in files]

    if args.out:
        with open(args.out, 'w', encoding='utf-8', newline='\n') as fh:
            for r in results:
                fh.write(json.dumps(r, ensure_ascii=False) + '\n')
        print(f"wrote {len(results)} documents to {args.out}", file=sys.stderr)
        return

    if args.json:
        # stdout only. Force UTF-8 so a cp1252 console cannot kill the run
        # partway through and leave a half-written file behind.
        try:
            sys.stdout.reconfigure(encoding='utf-8', newline='\n')
        except Exception:
            pass
        for r in results:
            print(json.dumps(r, ensure_ascii=False))
        return

    if args.audit:
        total = len(results)
        tpl, complete, ph, au, failed = {}, 0, 0, 0, []
        for r in results:
            tpl[r.get('template', 'ERROR')] = tpl.get(r.get('template', 'ERROR'), 0) + 1
            ph += bool(r.get('has_placeholder'))
            au += bool(r.get('australian_content'))
            if r.get('sections') and not r.get('missing'):
                complete += 1
            else:
                failed.append((r['file'], r.get('missing') or [r.get('error')]))
        print(f"documents:                {total}")
        for t, n in sorted(tpl.items()):
            print(f"  template {t:<12} {n:>5}  ({n/total:.0%})")
        print(f"all three sections:       {complete}  ({complete/total:.0%})")
        print(f"unreplaced placeholders:  {ph}   <- must not be served to users")
        print(f"Australian-oriented:      {au}   <- AUST R / TGA reporting")
        if failed:
            print(f"\nincomplete ({len(failed)}):")
            for name, missing in failed[:50]:
                print(f"  {name:<48} {', '.join(str(m) for m in missing)}")
        return

    for r in results:
        print(f"\n=== {r['file']}  [{r.get('template')}] ===")
        if r.get('error'):
            print('  ERROR:', r['error']); continue
        if r['has_placeholder']:
            print('  ⚠ contains unreplaced template placeholder')
        for key, sec in r['sections'].items():
            print(f"\n--- {key}  ({sec['heading']}) ---")
            print(sec['body'][:400] + ('…' if len(sec['body']) > 400 else ''))
        if r['missing']:
            print('\n  MISSING:', ', '.join(r['missing']))


if __name__ == '__main__':
    main()
