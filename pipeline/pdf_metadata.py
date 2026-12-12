#!/usr/bin/env python3
"""
pdf_metadata.py — a third identity signal, already sitting in the files.

Every PDF carries a metadata dictionary: /Title, /Subject, /Author, /Keywords.
Sponsors fill these in from their document-management system, so a leaflet
whose text extraction is a two-column mess often still has a clean
"Ranitidine Tablets CMI" in /Title. It costs nothing to read and it is
INDEPENDENT of both the filename and the body text, which is exactly what a
corroborator has to be.

Run this where the PDFs are:

    python3 pdf_metadata.py --dir "C:\\Users\\...\\CMI" --out pdf_meta.json

Then pass --pdfmeta pdf_meta.json to extract_identity.py.
"""

import argparse
import glob
import json
import os
import re
import sys

try:
    import fitz                      # PyMuPDF
except ImportError:
    sys.exit("pip install pymupdf")


# Boilerplate that is the sponsor's TEMPLATE, not this product's identity.
# Accuretictab.pdf carries subject "Genotropin Product Info" — inherited from
# the template it was authored in. Accuretic is quinapril/hydrochlorothiazide;
# Genotropin is somatropin. Metadata can therefore name a completely different
# medicine with total confidence, which is why this signal is only ever allowed
# to CORROBORATE an identity, never to establish or contradict one.
NOISE = re.compile(
    r'^(microsoft word|untitled|document\d*|print|final|draft|cmi|pil|'
    r'consumer medicine information|new zealand|product information|'
    r'summary of product characteristics|data ?sheet( template)?|'
    r'template|package leaflet|patient information)\b', re.I)


def clean(v):
    """
    Metadata is full of authoring debris: "Microsoft Word - ranitidine cmi
    v3.docx". Strip the tooling, the extension and the version tag, keep the
    part that might be a medicine name.
    """
    if not v:
        return ''
    v = re.sub(r'^microsoft word\s*-\s*', '', str(v), flags=re.I)
    v = re.sub(r'\.(docx?|pdf|rtf)$', '', v, flags=re.I)
    v = re.sub(r'\b(v|ver|version|rev)\s*\.?\s*\d+(\.\d+)*\b', ' ', v, flags=re.I)
    v = re.sub(r'\b\d{6,8}\b', ' ', v)                 # date stamps
    v = re.sub(r'[_\-]+', ' ', v)
    v = ' '.join(v.split()).strip()
    return '' if NOISE.match(v) else v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True, help='folder of CMI PDFs')
    ap.add_argument('--out', required=True)
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.dir, '**', '*.pdf'), recursive=True))
    print(f'{len(files)} PDFs')

    out, useful, failed = {}, 0, 0
    for i, path in enumerate(files, 1):
        fn = os.path.basename(path)
        try:
            with fitz.open(path) as doc:
                md = doc.metadata or {}
        except Exception:
            failed += 1
            continue
        # /Author is a named employee of the sponsor. It is personal data,
        # it is no evidence of what the medicine is, and it has no business in
        # a downstream file. Never collected.
        rec = {k: clean(md.get(k)) for k in ('title', 'subject', 'keywords')}
        rec = {k: v for k, v in rec.items() if v}
        if rec:
            out[fn] = rec
            # "Useful" means it says something the filename does not.
            flat = ' '.join(rec.values()).lower()
            stem = re.sub(r'[^a-z]', '', fn.lower().replace('.pdf', ''))
            if any(w for w in re.findall(r'[a-z]{5,}', flat) if w not in stem):
                useful += 1
        if i % 300 == 0:
            print(f'  {i}/{len(files)}')

    json.dump(out, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'PDFs with usable metadata      {len(out)} ({len(out)/max(1,len(files)):.0%})')
    print(f'  saying more than the filename {useful} ({useful/max(1,len(files)):.0%})'
          '   <- these are the ones that add evidence')
    print(f'unreadable                     {failed}')
    for fn, rec in list(out.items())[:8]:
        print(f'    {fn:<32} {rec}')
    print(f'\nwrote {args.out}')


if __name__ == '__main__':
    main()
