#!/usr/bin/env python3
"""
healthify_links.py - Healthify as a clearly labelled, link-only extra layer.

Healthify's own policy page says its content is copyright and reuse needs
permission (Health Navigator Charitable Trust). So Pill-AI LINKS to the page and
quotes nothing. A link is never an answer and never replaces the Medsafe text.

Pages come from Healthify's public sitemap (medicines-a-z only). Matching is by
name only, conservatively:
  exact        slug == generic name
  salt         slug == generic name without its salt (metformin-hydrochloride -> metformin)
  combination  "a with b" -> a-and-b / a-plus-b / a-with-b
  prefix       metformin-for-diabetes (a page about that medicine for one use)
Every URL is fetched once (1 per second) to confirm it is live and read its title.
Rows are written unreviewed (reviewed_at NULL) - RLS hides them until signed off.

  python healthify_links.py --urls hf_urls.txt --out runs/healthify.json [--commit]
"""
import argparse, json, re, time, urllib.request
import psycopg
import db

SALTS = set(('hydrochloride hcl sodium potassium calcium magnesium phosphate sulfate sulphate maleate '
             'fumarate tartrate succinate monohydrate dihydrate trihydrate hemihydrate besylate besilate '
             'mesylate mesilate citrate acetate hyclate bromide hydrobromide nitrate lactate gluconate '
             'dipropionate propionate valerate disodium dihydrochloride embonate pamoate oxalate '
             'anhydrous hydrate').split())


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')


def candidates(generic):
    g = generic.lower()
    out = {slug(g): 'exact'}
    parts = [p.strip() for p in re.split(r'\s+with\s+|\s+and\s+|\s*\+\s*', g) if p.strip()]
    def nosalt(p):
        return ' '.join(w for w in p.split() if w not in SALTS)
    base = nosalt(g)
    if base and slug(base) not in out:
        out[slug(base)] = 'salt'
    if len(parts) > 1:
        ps = [slug(nosalt(p)) for p in parts]
        for j in ('and', 'plus', 'with'):
            out.setdefault(f'-{j}-'.join(ps), 'combination')
    return out


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Pill-AI link check)'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            html = r.read(200000).decode('utf-8', 'replace')
            m = re.search(r'<title>([^<]*)</title>', html)
            t = (m.group(1) if m else '').split('|')[0].strip()
            return r.status, t
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception:
        return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--urls', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--commit', action='store_true')
    a = ap.parse_args()
    pages = {}
    for u in open(a.urls, encoding='utf-8'):
        m = re.match(r'https://healthify\.nz/medicines-a-z/[a-z0-9]/([a-z0-9-]+)$', u.strip())
        if m:
            pages[m.group(1)] = u.strip()
    with psycopg.connect(db.dsn()) as conn:
        cur = conn.cursor()
        cur.execute("""select m.id, m.generic_name from medicines m where m.is_active
                       and exists (select 1 from answers a where a.medicine_id = m.id)""")
        meds = cur.fetchall()
        links = []
        for mid, gen in meds:
            cands = candidates(gen)
            found = {}
            for s, kind in cands.items():
                if s in pages:
                    found[pages[s]] = kind
            bases = [s for s, k in cands.items() if k in ('exact', 'salt')]
            for s, u in pages.items():
                for b in bases:
                    if s.startswith(b + '-for-') and not s.endswith('-faqs'):
                        found.setdefault(u, 'prefix')
            for u, kind in found.items():
                links.append(dict(medicine_id=mid, generic=gen, url=u, match_kind=kind))
        print(f'{len(meds)} medicines with answers, {len(links)} candidate links, '
              f'{len({l["medicine_id"] for l in links})} medicines covered')
        cache = {}
        for l in links:
            if l['url'] not in cache:
                cache[l['url']] = fetch(l['url'])
                time.sleep(1)
            l['http_status'], l['title'] = cache[l['url']]
        live = [l for l in links if l['http_status'] == 200]
        json.dump(links, open(a.out, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
        print(f'{len(live)} live (HTTP 200)')
        for l in live:
            cur.execute("""insert into secondary_links (medicine_id, source, url, title, match_kind,
                             http_status, verified_at)
                           values (%s,'healthify',%s,%s,%s,%s,now())
                           on conflict (medicine_id, url) do update set title = excluded.title,
                             http_status = excluded.http_status, verified_at = now()""",
                        (l['medicine_id'], l['url'], l['title'], l['match_kind'], l['http_status']))
        if a.commit:
            conn.commit()
            print('COMMITTED (unreviewed, hidden by RLS until signed off)')
        else:
            conn.rollback()
            print('DRY RUN - rolled back')


if __name__ == '__main__':
    main()
