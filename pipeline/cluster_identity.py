#!/usr/bin/env python3
"""
cluster_identity.py — let the corpus check itself.

Generic medicines are published by several sponsors, and their CMI leaflets are
near-identical text with a different brand on the front. That redundancy is
free evidence: if six leaflets are 90% the same document and five of them
resolve to omeprazole while the sixth resolves to something else, the sixth is
almost certainly the error.

No model, no network, no external list. Just the corpus disagreeing with
itself, which is the cheapest bug detector available.

    python3 cluster_identity.py --dsn postgresql://... --xlsx medsafe_CMI_combined.xlsx
    python3 cluster_identity.py --dsn ... --xlsx ... --threshold 0.75 --out votes.json

Reports three things:
  * OUTLIERS   — a document whose cluster overwhelmingly says something else.
  * RESCUES    — an UNMATCHED document sitting inside a confident cluster,
                 which is an identity we can recover for free.
  * SPLITS     — a cluster with no majority, meaning the text is shared between
                 genuinely different medicines (combination products); these
                 are not errors, they are a warning not to trust similarity
                 alone.
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict

try:
    import psycopg
    import pandas as pd
except ImportError:
    sys.exit("pip install 'psycopg[binary]' pandas openpyxl")

STOP = set('the a an and or of to in is are was for with you your this that it be as '
           'at on if not do does may can will been have has had from any all other '
           'more most such which they them their there than then also medicine '
           'medicines doctor pharmacist tablet tablets take taking leaflet'.split())


def shingles(text, k=5):
    """
    Word 5-grams. Comparing sets of 5-grams rather than bare words is what
    makes this a similarity of DOCUMENTS rather than of vocabulary — every
    CMI shares the vocabulary of medicine leaflets, so bare words would find
    everything similar to everything.
    """
    w = [x for x in re.findall(r'[a-z]{3,}', str(text or '').lower()) if x not in STOP]
    return {hash(tuple(w[i:i + k])) for i in range(max(0, len(w) - k + 1))}


def band(sig, mod=64):
    """
    A deterministic 1-in-`mod` sample of the shingle set, used only to find
    CANDIDATE pairs cheaply. Two documents that share any sampled shingle get
    compared properly; the real decision is always full Jaccard below. Sampling
    the candidates, not the comparison, is what keeps this exact.
    """
    return {h for h in sig if h % mod == 0}


def jaccard(a, b):
    if not a or not b:
        return 0.0
    A, B = set(a), set(b)
    return len(A & B) / len(A | B)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--xlsx', required=True)
    ap.add_argument('--threshold', type=float, default=0.60)
    ap.add_argument('--min-majority', type=float, default=0.70)
    ap.add_argument('--out')
    args = ap.parse_args()

    df = pd.read_excel(args.xlsx)
    raw = dict(zip(df.Filename, df.Content))

    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()
        cur.execute("""select d.source_filename, m.generic_name
                       from cmi_documents d
                       left join medicines m on m.id = d.medicine_id""")
        ident = dict(cur.fetchall())

    files = [f for f in ident if f in raw]
    print(f'documents with text: {len(files)}')

    sigs = {f: shingles(raw[f]) for f in files}
    sigs = {f: s for f, s in sigs.items() if len(s) >= 40}
    print(f'documents long enough to fingerprint: {len(sigs)}')

    # Bucket by shared hash to avoid an O(n^2) sweep over 1,400 documents.
    bands = {f: band(s) for f, s in sigs.items()}
    buckets = defaultdict(list)
    for f, b in bands.items():
        for h in b:
            buckets[h].append(f)

    seen, clusters = set(), []
    for f in sigs:
        if f in seen:
            continue
        cand = {g for h in bands[f] for g in buckets[h] if g not in seen}
        group = [g for g in cand if jaccard(sigs[f], sigs[g]) >= args.threshold]
        if len(group) > 1:
            clusters.append(sorted(group))
            seen.update(group)
    print(f'clusters of near-duplicate leaflets: {len(clusters)}')

    outliers, rescues, splits = [], [], []
    for group in clusters:
        votes = Counter(ident[g] for g in group if ident.get(g))
        if not votes:
            continue
        winner, n = votes.most_common(1)[0]
        share = n / sum(votes.values())
        if share < args.min_majority:
            splits.append((group, dict(votes)))
            continue
        for g in group:
            cur_id = ident.get(g)
            if cur_id is None:
                rescues.append((g, winner, share, len(group)))
            elif cur_id != winner:
                outliers.append((g, cur_id, winner, share, len(group)))

    print(f'\n=== OUTLIERS — the cluster disagrees with this document ===')
    print(f'  {len(outliers)} found')
    for g, cur_id, winner, share, n in outliers[:15]:
        print(f'    {g:<32} we say {cur_id:<26} cluster of {n} says {winner} ({share:.0%})')

    print(f'\n=== RESCUES — unmatched document inside a confident cluster ===')
    print(f'  {len(rescues)} found  <- identity recoverable with no new source')
    for g, winner, share, n in rescues[:15]:
        print(f'    {g:<32} -> {winner} (cluster of {n}, {share:.0%})')

    print(f'\n=== SPLITS — cluster with no majority ===')
    print(f'  {len(splits)} found  <- shared text across different medicines; '
          f'do NOT auto-assign these')
    for group, votes in splits[:6]:
        print(f'    {len(group)} docs: {votes}')

    if args.out:
        json.dump({'outliers': [list(map(str, o)) for o in outliers],
                   'rescues': [list(map(str, r)) for r in rescues],
                   'splits': [[g, v] for g, v in splits]},
                  open(args.out, 'w'), indent=1)
        print(f'\nwrote {args.out}')


if __name__ == '__main__':
    main()
