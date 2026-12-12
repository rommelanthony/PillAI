"""
withdrawn_match.py - step 1 of the 12 Dec gap fix: find a current Medsafe
source for each leaflet refresh_fetch.py could not download.

Reads the CURRENT Medsafe CMI index (saved HTML) so it uses Medsafe's own
links rather than the URL load_corpus.py guessed (/Consumers/CMI/<letter>/<file>).
For each removed document, in order:

  moved      same filename, listed in the index at a different path
  renamed    same brand name, different filename (re-sponsored / re-issued)
  sibling    another CMI already in the corpus for the same medicine and
             dose form, still live - the medicine keeps a current leaflet
  candidate  a CMI in the index (not yet in the corpus) whose brand or file
             name contains the generic - listed for a human, never auto-used
  none

Writes JSON; changes nothing.
"""
import argparse, json, re, sys
from html.parser import HTMLParser
from urllib.parse import urljoin
import psycopg

BASE = 'https://www.medsafe.govt.nz/consumers/cmi/cmiindex.htm'


class Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.links, self._h, self._b = [], None, []
    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            h = dict(attrs).get('href', '')
            if h.lower().endswith('.pdf'):
                self._h, self._b = h, []
    def handle_data(self, d):
        if self._h is not None: self._b.append(d)
    def handle_endtag(self, tag):
        if tag == 'a' and self._h is not None:
            self.links.append((self._h, ' '.join(''.join(self._b).split()))); self._h = None


def norm(s):
    return re.sub(r'[^a-z0-9]', '', (s or '').lower())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--html', required=True)
    ap.add_argument('--manifest', required=True)
    ap.add_argument('--old-index', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()

    p = Links(); p.feed(open(a.html, encoding='utf-8', errors='replace').read())
    by_file, by_brand = {}, {}
    for href, text in p.links:
        url = urljoin(BASE, href)
        fn = href.rsplit('/', 1)[-1]
        brand = text.split(',')[0].strip()
        by_file.setdefault(fn.lower(), (url, fn, []))[2].append(text)
        by_brand.setdefault(norm(brand), set()).add((url, fn))
    manifest = json.load(open(a.manifest, encoding='utf-8'))
    old_index = {k.lower(): v for k, v in json.load(open(a.old_index, encoding='utf-8')).items()}
    removed = sorted(f for f, r in manifest.items() if r['status'] == 'removed')

    out = []
    with psycopg.connect(a.dsn) as conn:
        cur = conn.cursor()
        cur.execute("select lower(source_filename) from cmi_documents")
        in_corpus = {r[0] for r in cur.fetchall()}
        for fn in removed:
            cur.execute("""select d.id, d.medicine_id, m.generic_name, d.form_group, d.source_url
                           from cmi_documents d left join medicines m on m.id=d.medicine_id
                           where d.source_filename=%s""", (fn,))
            did, mid, gen, form, url = cur.fetchone()
            cur.execute("""select id, intent from answers where source_url=%s
                           and generated_by is not null and generated_by <> 'raw-section'
                           order by id""", (url,))
            answers = [r[0] for r in cur.fetchall()]
            rec = {'file': fn, 'document_id': did, 'medicine': gen, 'form': form,
                   'old_url': url, 'answers': answers, 'type': 'none', 'url': None, 'note': ''}
            brands = (old_index.get(fn.lower()) or {}).get('brands', [])
            if fn.lower() in by_file:
                rec.update(type='moved', url=by_file[fn.lower()][0],
                           note='same file, Medsafe path changed')
            else:
                hits = set()
                for b in brands:
                    hits |= {h for h in by_brand.get(norm(b), set())
                             if h[1].lower() not in in_corpus or h[1].lower() == fn.lower()}
                if hits:
                    u, f = sorted(hits)[0]
                    rec.update(type='renamed', url=u, new_file=f,
                               note=f'brand {brands[0]!r} now published as {f}'
                                    + (f' (+{len(hits)-1} more)' if len(hits) > 1 else ''))
            if rec['type'] == 'none' and mid:
                cur.execute("""select d.source_filename, d.source_url from cmi_documents d
                               where d.medicine_id=%s and d.id<>%s
                                 and coalesce(d.form_group,'unknown') = coalesce(%s,'unknown')""",
                            (mid, did, form))
                sib = [r for r in cur.fetchall()
                       if manifest.get(r[0], {}).get('status') in ('same', 'changed')]
                if sib:
                    rec.update(type='sibling', url=sib[0][1],
                               note=f'{gen} ({form}) still has {", ".join(s[0] for s in sib[:3])}')
            if rec['type'] == 'none' and gen:
                key = norm(gen.split(' With ')[0].split()[0])
                cand = sorted({(u, f) for f, (u, _, texts) in
                               ((k, by_file[k]) for k in by_file)
                               if f not in in_corpus and len(key) >= 5 and
                               (key in norm(f) or any(key in norm(t) for t in texts))})
                if cand:
                    rec['candidates'] = [u for u, _ in cand[:5]]
                    rec['note'] = 'not in the corpus yet, check by hand: ' + ', '.join(
                        u.rsplit('/', 1)[-1] for u, _ in cand[:5])
            out.append(rec)

    json.dump(out, open(a.out, 'w', encoding='utf-8'), indent=1)
    from collections import Counter
    print(dict(Counter(r['type'] for r in out)))
    for r in out:
        print(f"  {r['file']:<44} {r['type']:<8} {(r['url'] or '').rsplit('/', 1)[-1]:<36} "
              f"answers {len(r['answers'])}  {r['note'][:90]}")


if __name__ == '__main__':
    main()
