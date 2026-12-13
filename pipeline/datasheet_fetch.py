#!/usr/bin/env python3
"""
datasheet_fetch.py - step 1 of the data-sheet reader (13 Dec 2026).

Some medicines have no Medsafe consumer leaflet (CMI) at all, or lost it when
Medsafe withdrew it. Medsafe still publishes a Data Sheet (the prescriber
document) for most of them. This finds those data sheets and downloads them.
It writes nothing to the database.

  1  reads Medsafe's data-sheet index (profs/Datasheet/datasheet.htm)
  2  lists the active medicines that have no live leaflet, with their names
  3  matches index entries to those medicines by generic or brand name.
     A single-ingredient medicine never matches a combination product, and a
     combination needs every one of its ingredients in the entry.
  4  downloads every candidate PDF (politely, 2.5 s apart) into <out>/pdfs/

Output: <out>/datasheet-index.htm, <out>/candidates.json, <out>/pdfs/*.pdf.
Which candidate is loaded is decided after reading them (datasheet_load.py
takes a plan file); this script only gathers.

    python datasheet_fetch.py --out datasheet_2026-12-13
"""
import argparse, json, re, sys, time, urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import psycopg
import refresh_fetch
from medsafe_index import LinkParser

INDEX_URL = 'https://www.medsafe.govt.nz/profs/Datasheet/datasheet.htm'
COMBO = re.compile(r'\s(?:&|and|with|plus)\s|/|\+', re.I)
NOISE = {'topical', 'transdermal', 'ophthalmic', 'oral', 'hydrochloride', 'sodium', 'potassium',
         'antacid', 'with', 'and'}


def norm(s):
    s = (s or '').lower().replace('sulphate', 'sulfate').replace('oe', 'e')
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', s).split())


def parts_of(generic):
    """'Aspirin With Atorvastatin With Ramipril' -> ['aspirin', 'atorvastatin', 'ramipril'];
    'Aciclovir (Topical)' -> ['aciclovir']; 'Iron (Ferrous Fumarate)' -> ['ferrous fumarate']."""
    g = generic
    inner = re.search(r'\(([^)]+)\)', g)
    if inner and norm(inner.group(1)) not in NOISE:
        g = inner.group(1)
    g = re.sub(r'\([^)]*\)', ' ', g)
    bits = re.split(r'\s+(?:with|\+|and)\s+', g, flags=re.I)
    return [norm(b) for b in bits if norm(b)]


def has_words(hay, needle):
    return re.search(r'(?<![a-z0-9])' + re.escape(needle) + r'(?![a-z0-9])', hay) is not None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--dsn', help='default: built from PILLAI_DB_PASSWORD')
    ap.add_argument('--delay', type=float, default=2.5)
    ap.add_argument('--max-per-medicine', type=int, default=6)
    ap.add_argument('--index-html', help='use a saved copy of the index instead of fetching it')
    a = ap.parse_args()

    out = Path(a.out)
    (out / 'pdfs').mkdir(parents=True, exist_ok=True)
    if a.index_html:
        html = Path(a.index_html).read_text(encoding='utf-8', errors='replace')
    else:
        code, body, _ = refresh_fetch.fetch(INDEX_URL, a.delay, max_tries=5)
        if code != 200 or b'.pdf' not in body.lower():
            sys.exit(f'could not read the Medsafe data-sheet index (HTTP {code})')
        html = body.decode('utf-8', errors='replace')
    (out / 'datasheet-index.htm').write_text(html, encoding='utf-8')
    p = LinkParser(); p.feed(html)
    entries = []
    for href, text in p.links:
        url = urllib.parse.urljoin(INDEX_URL, href)
        name, _, form = text.rpartition(', ')
        if not name:
            name, form = text, ''
        entries.append({'text': text, 'name': name, 'form': form, 'url': url,
                        'file': urllib.parse.unquote(url.rsplit('/', 1)[-1]),
                        'n': norm(name), 'combo': bool(COMBO.search(name))})
    print(f'data-sheet index: {len(entries)} entries')
    if len(entries) < 500:
        sys.exit('the index looks truncated (under 500 entries) - stopping')

    if a.dsn:
        dsn = a.dsn
    else:
        sys.path.insert(0, str(HERE / 'patient_layer'))
        import db
        dsn = db.dsn()
    with psycopg.connect(dsn) as conn:
        cur = conn.cursor()
        cur.execute("""
            select m.id, m.key, m.generic_name,
                   coalesce((select array_agg(distinct n.name) from medicine_names n
                             where n.medicine_id = m.id and n.kind in ('brand','alias')), '{}'),
                   coalesce((select array_agg(distinct d.replaced_by) from cmi_documents d
                             where d.medicine_id = m.id and d.replacement_type = 'datasheet'
                               and d.replaced_by is not null), '{}')
            from medicines m
            where m.is_active
              and not exists (select 1 from cmi_documents d
                              where d.medicine_id = m.id and d.withdrawn_at is null)
            order by m.generic_name""")
        targets = cur.fetchall()
    print(f'medicines with no live leaflet: {len(targets)}')

    cands, want = {}, {}
    for mid, key, generic, names, recorded in targets:
        parts = parts_of(generic)
        combo = len(parts) > 1
        brands = [norm(b) for b in names if norm(b) and len(norm(b)) > 3]
        hits = []
        for e in entries:
            if combo:
                ok = all(has_words(e['n'], pt) for pt in parts)
                why = 'all ingredients'
            else:
                ok = not e['combo'] and (has_words(e['n'], parts[0]) if parts else False)
                why = 'generic'
                if not ok and not e['combo']:
                    b = next((b for b in brands if has_words(e['n'], b)), None)
                    ok, why = b is not None, f'brand {b}'
            if ok or e['url'] in recorded:
                hits.append({**{k: e[k] for k in ('text', 'form', 'url', 'file')},
                             'why': 'recorded at withdrawal' if e['url'] in recorded else why})
        for r in recorded:
            if not any(h['url'] == r for h in hits):
                hits.append({'text': '(recorded at withdrawal, not in index)', 'form': '', 'url': r,
                             'file': urllib.parse.unquote(r.rsplit('/', 1)[-1]),
                             'why': 'recorded at withdrawal'})
        cands[str(mid)] = {'key': key, 'generic': generic, 'brands': names, 'candidates': hits}
        for h in hits[:a.max_per_medicine]:
            want[h['url']] = h['file']
        print(f'  {generic}: {len(hits)} candidate(s)')

    json.dump(cands, open(out / 'candidates.json', 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    print(f'downloading {len(want)} PDF(s)...')
    got = bad = 0
    for url, fn in want.items():
        dest = out / 'pdfs' / fn
        if dest.exists():
            got += 1
            continue
        code, body, _ = refresh_fetch.fetch(url, a.delay)
        if code == 200 and body[:5] == b'%PDF-':
            dest.write_bytes(body); got += 1
        else:
            bad += 1
            print(f'  failed HTTP {code}: {url}')
    print(f'done: {got} PDFs in {out / "pdfs"}, {bad} failed')
    print(f'no candidate: {", ".join(v["generic"] for v in cands.values() if not v["candidates"]) or "none"}')


if __name__ == '__main__':
    main()
