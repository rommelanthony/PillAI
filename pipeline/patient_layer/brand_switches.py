#!/usr/bin/env python3
"""
brand_switches.py - "same medicine, new box" explainers from Pharmac notices.

Source: Pharmac's public medicine notices (pharmac.govt.nz/medicine-funding-and-
supply/medicine-notices/...), found through Pharmac's sitemap. Only notices whose
title says the brand is changing are used. Nothing is invented: the model reads
ONE notice and may use only that notice. If the notice does not say the new brand
has the same active ingredient in the same amount, the explainer must not say
"same medicine".

  python brand_switches.py --html-dir DIR --titles ph_titles.txt --out runs/brand.jsonl [--commit]

Rows are written unreviewed (RLS hides them until a pharmacist signs off).
"""
import argparse, html, json, os, re, sys
from datetime import datetime, timezone
import psycopg
import db
from common import chat, fk_grade, LEAK
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import dose_numbers  # noqa: E402

SYSTEM = """You read ONE Pharmac (New Zealand) brand-change notice and write a short \
explainer for patients, for the Pill-AI medicines app. Use ONLY the notice. Never add \
anything from your own knowledge.

Return JSON only, with these keys:
  "is_brand_change": true if the notice is about a funded brand changing, else false
  "generic": the medicine (active ingredient) as named in the notice, lower case
  "old_brand": brand people are changing from (as written), or null
  "new_brand": brand people are changing to (as written), or null
  "product": strength and form covered (as written), or null
  "change_window": when it happens, as written in the notice, or null
  "same_ingredient": true ONLY if the notice says the new brand has the same active \
ingredient in the same amount (or the same tablets / same formulation)
  "explainer": the patient explainer (rules below)

EXPLAINER RULES (Year 8 reading level):
- Start with "Key points: " and one or two short sentences. If same_ingredient is \
true, the key point is that it is the same medicine in a new box or pack, with the \
brand names. If false, do NOT say it is the same medicine; say the brand is changing \
and to ask a pharmacist about any differences.
- Then up to 5 short bullets starting with "- ", only with facts in the notice that \
matter to a patient: when it changes, what looks different (tablet, pack, bottle, \
flavour, device), anything to watch for, who to ask.
- Always end with: "If you notice any difference or have questions, talk to your \
pharmacist or doctor."
- Leave out pharmacist-only details: pharmacodes, subsidies, prices, fees, tender, \
delisting jargon. Never mention a website, phone number or email.
- Do not mention "the notice" or Pharmac's reasons. 60-140 words."""


def text_of(path):
    t = open(path, encoding='utf-8', errors='replace').read()
    m = re.search(r'<main.*?</main>', t, re.S) or re.search(r'<body.*</body>', t, re.S)
    x = re.sub(r'<script.*?</script>|<style.*?</style>', '', m.group(0) if m else t, flags=re.S)
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', x))).strip()


from healthify_links import SALTS


def base(s):
    s = re.sub(r'\[[^\]]*\]|\([^)]*\)', ' ', (s or '').lower())
    return norm(' '.join(w for w in s.split() if w not in SALTS))


def norm(s):
    return re.sub(r'[^a-z0-9]', '', (s or '').lower())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--html-dir', required=True)
    ap.add_argument('--titles', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--model', default='gpt-5.6-luna')
    ap.add_argument('--commit', action='store_true')
    a = ap.parse_args()
    notices = []
    for line in open(a.titles, encoding='utf-8'):
        slug, _, title = line.partition(' | ')
        title = title.split(' - Pharmac')[0].strip()
        if re.search(r'brand', title, re.I):
            notices.append((slug.strip(), title))
    fetched = datetime.now(timezone.utc)
    with psycopg.connect(a.dsn if hasattr(a, 'dsn') else db.dsn()) as conn:
        cur = conn.cursor()
        cur.execute("""select n.medicine_id, n.name, n.kind from medicine_names n
                       join medicines m on m.id = n.medicine_id where m.is_active""")
        names = cur.fetchall()
        cur.execute("select id, generic_name from medicines where is_active")
        gens = cur.fetchall()
        results = []
        for slug, title in notices:
            body = text_of(os.path.join(a.html_dir, slug + '.html'))
            url = f'https://www.pharmac.govt.nz/medicine-funding-and-supply/medicine-notices/{slug}'
            raw = chat(SYSTEM, f'NOTICE TITLE: {title}\nNOTICE TEXT:\n{body[:10000]}', a.model)
            try:
                j = json.loads(re.sub(r'^```(?:json)?|```$', '', raw.strip(), flags=re.M))
            except Exception:
                results.append(dict(slug=slug, title=title, status='bad_json', raw=raw[:500]))
                continue
            r = dict(slug=slug, title=title, url=url, **j)
            probs = []
            ex = j.get('explainer') or ''
            if not j.get('is_brand_change'):
                probs.append('not a brand change')
            hard, _ = dose_numbers.compare(ex, body, body)
            if hard:
                probs.append('figure not in notice: ' + ', '.join(dose_numbers.fmt(c) for c, _ in hard))
            if not j.get('same_ingredient') and re.search(r'same medicine', ex, re.I):
                probs.append('says "same medicine" but notice does not support it')
            if re.search(r'pharmacode|subsid|\$\d|@|www\.|0800', ex, re.I):
                probs.append('pharmacist-only detail or contact in explainer')
            for b in (j.get('old_brand'), j.get('new_brand')):
                if b and norm(b) not in norm(body):
                    probs.append(f'brand "{b}" not in notice text')
            # match to medicines: generic name (salt-insensitive prefix) or a brand name
            g = base(j.get('generic'))
            mids = {mid for mid, gen in gens if g and base(gen) == g}
            if not mids:   # spelling variants kept as names (Oestradiol -> estradiol)
                mids = {mid for mid, nm, kind in names if kind in ('generic', 'alias') and base(nm) == g}
            if not mids:
                for mid, nm, kind in names:
                    if kind == 'brand' and len(norm(nm)) > 3 and \
                            norm(nm) in {norm(j.get('old_brand')), norm(j.get('new_brand'))}:
                        mids.add(mid)
            r.update(problems=probs, medicine_ids=sorted(mids), grade=fk_grade(ex),
                     status='ok' if not probs and mids else ('no_medicine' if not probs else 'failed_gate'))
            results.append(r)
            print(f"{r['status']:<12} {title[:70]:<70} -> {sorted(mids)} {probs}")
        with open(a.out, 'w', encoding='utf-8') as f:
            for r in results:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
        n = 0
        for r in results:
            if r['status'] != 'ok':
                continue
            for mid in r['medicine_ids']:
                cur.execute("""insert into brand_switches (medicine_id, old_brand, new_brand, product,
                                 change_window, notice_url, notice_title, notice_fetched_at, explainer,
                                 generated_by)
                               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                               on conflict (medicine_id, notice_url) do update set
                                 explainer = excluded.explainer, old_brand = excluded.old_brand,
                                 new_brand = excluded.new_brand, product = excluded.product,
                                 change_window = excluded.change_window,
                                 notice_fetched_at = excluded.notice_fetched_at,
                                 generated_by = excluded.generated_by, reviewed_at = null""",
                            (mid, r.get('old_brand'), r.get('new_brand'), r.get('product'),
                             r.get('change_window'), r['url'], r['title'], fetched, r['explainer'],
                             a.model + '+brand-v1'))
                n += 1
        print(f'{n} brand_switches rows')
        if a.commit:
            conn.commit()
            print('COMMITTED (unreviewed)')
        else:
            conn.rollback()
            print('DRY RUN - rolled back')


if __name__ == '__main__':
    main()
