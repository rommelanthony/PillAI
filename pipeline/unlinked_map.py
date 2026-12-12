"""
unlinked_map.py - find the medicine for every live leaflet that has none (12 Dec 2026).

326 live cmi_documents had medicine_id NULL: the extractor never found an
identity, so their text was loaded but no answer could ever come from them.

The identity comes from Medsafe itself, not from guessing at the leaflet text:
Medsafe's product search (DbSearch/InfoSearch?med=<brand>) lists each CMI with
its active ingredient(s) and the exact PDF it links to. A row whose link is THIS
leaflet's file is the leaflet's own ingredient. The leaflet text is then used
only to corroborate (the ingredient name must appear in it).

Target medicine, in order:
  1. a medicine that already carries this leaflet's brand
  2. an existing single-ingredient medicine named after the ingredient (bare or
     with a salt: Amitriptyline / Omeprazole / Pregabalin ...), combinations
     excluded; an existing combination with exactly the same ingredients
  3. a new medicine named from the ingredient; combinations "X With Y"

Confidence:
  high    Medsafe row links this exact file, every ingredient is named in the
          leaflet, one unambiguous target, not a vaccine/biological mixture
  medium  Medsafe row matched by brand but not by file, or several candidate
          medicines, or a vaccine (naming needs a human), or not corroborated
  low     no Medsafe CMI row found

    python unlinked_map.py search --dsn ...      (polite, cached, resumable)
    python unlinked_map.py map --dsn ...         (writes the CSV + plan; changes nothing)
"""
import argparse, csv, html as H, json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path
import psycopg

OUT = Path('cmi_gapfix_2026-12-12')
CACHE = OUT / 'unlinked-search.json'
UA = 'Mozilla/5.0 (compatible; corpus-refresh/1.0; one request every few seconds)'
SALTS = set('''hydrochloride hcl sodium potassium calcium magnesium maleate fumarate hemifumarate tartrate
succinate monohydrate dihydrate trihydrate hemihydrate sesquihydrate anhydrous mesilate mesylate besilate
besylate citrate sulfate sulphate phosphate acetate bromide hyclate disodium dipropionate propionate valerate
hydrobromide nitrate lactate gluconate trometamol arginine embonate pamoate oxalate stearate napsilate
dimesilate tosilate hydrogen bitartrate decanoate enantate furoate xinafoate medoxomil cilexetil axetil
ethanolate erbumine lysine benzoate chloride hydroxide carbonate aspartate'''.split())
VACCINE = re.compile(r'vaccin|antigen|toxoid|virus|strain|polysaccharide|conjugate|serotype|'
                     r'bacteri|immunoglobulin|plasma|allergen|recombinant', re.I)


# Pharmacist review of the automatic 'high' list (12 Dec 2026). A product
# family that must NOT share one medicine (and so one answer slot) with the
# others the rule put it with, or that has a better existing home.
HOLD = {
    'Mirena.pdf': 'levonorgestrel intrauterine system - must not share a medicine with the pill or emergency contraception',
    'jaydess.pdf': 'levonorgestrel intrauterine system - must not share a medicine with the pill or emergency contraception',
    'jadelle.pdf': 'levonorgestrel implant - must not share a medicine with the pill or emergency contraception',
    'microlut.pdf': 'progestogen-only pill - must not share a medicine (and dose slot) with emergency contraception',
    'prolia.pdf': 'denosumab 60 mg every 6 months (osteoporosis) vs Xgeva 120 mg monthly (cancer) - one slot would mix doses',
    'xgeva.pdf': 'denosumab 120 mg monthly (cancer) vs Prolia 60 mg every 6 months - one slot would mix doses',
    'Avonex.pdf': 'interferon beta-1a vs Betaferon beta-1b - different products, doses and schedules',
    'Betaferon.pdf': 'interferon beta-1b vs Avonex beta-1a - different products, doses and schedules',
    'Botox.pdf': 'botulinum toxin units are not interchangeable between Botox, Dysport and Xeomin',
    'dysport.pdf': 'botulinum toxin units are not interchangeable between Botox, Dysport and Xeomin',
    'caelyx.pdf': 'pegylated liposomal doxorubicin is NOT interchangeable with conventional doxorubicin',
    'duodopa.pdf': 'levodopa/carbidopa intestinal gel by pump - indexed as topical; needs its own form/medicine decision',
}
RETARGET = {  # file -> (existing generic name, text that must appear in the leaflet)
    'postinor-1.pdf': ('Levonorgestrel (Emergency Contraception)', 'emergency'),
    'levonorgestrelBNM.pdf': ('Levonorgestrel (Emergency Contraception)', 'emergency'),
    'Levonorgestrel1.pdf': ('Levonorgestrel (Emergency Contraception)', 'emergency'),
    'Bemfola.pdf': ('Follitropin Alfa', 'follitropin alfa'),
}


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', (s or '').lower()).strip('-')


def base(name):
    w = [x for x in re.split(r'\s+', (name or '').strip().lower()) if x]
    while len(w) > 1 and w[-1] in SALTS:
        w.pop()
    return ' '.join(w)


def search(term):
    url = 'https://www.medsafe.govt.nz/DbSearch/InfoSearch?med=' + urllib.parse.quote(term)
    wait = 20
    for _ in range(5):
        try:
            page = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}),
                                          timeout=60).read().decode('utf-8', 'replace')
            break
        except Exception as e:
            print(f'    {type(e).__name__} - retry in {wait}s', flush=True)
            time.sleep(wait); wait *= 2
    else:
        return None
    rows = []
    for row in re.findall(r'<tr[^>]*>(.*?)</tr>', page, re.S):
        cells = [' '.join(H.unescape(re.sub(r'<[^>]+>', ' ', c)).split())
                 for c in re.findall(r'<td[^>]*>(.*?)</td>', row, re.S)]
        hrefs = re.findall(r'href="([^"]+)"', row)
        if len(cells) >= 4 and cells[0] == 'CMI':
            rows.append({'ingredient': cells[1], 'trade': cells[2],
                         'href': urllib.parse.urljoin(url, hrefs[0]) if hrefs else ''})
    return rows


def load_docs(cur):
    cur.execute("""select d.id, d.source_filename, coalesce(d.form_group,'unknown'),
                          coalesce(d.raw_text,'') || ' ' ||
                          coalesce((select string_agg(s.body, ' ') from cmi_sections s where s.document_id=d.id),''),
                          (select count(*) from cmi_sections s where s.document_id=d.id)
                   from cmi_documents d
                   where d.medicine_id is null and d.withdrawn_at is null order by d.source_filename""")
    return cur.fetchall()


def terms_for(fn, index):
    brands = (index.get(fn.lower()) or {}).get('brands') or []
    t = [b.split(',')[0].strip() for b in brands if b.strip()]
    stem = re.sub(r'\.pdf$', '', fn, flags=re.I)
    t.append(stem)
    return list(dict.fromkeys(t))


def cmd_search(a, cur, index):
    cache = json.load(open(CACHE, encoding='utf-8')) if CACHE.exists() else {}
    docs = load_docs(cur)
    for i, (did, fn, *_rest) in enumerate(docs, 1):
        if fn in cache:
            continue
        got = {}
        for t in terms_for(fn, index)[:2]:
            rows = search(t)
            time.sleep(a.delay)
            got[t] = rows
            if rows and any(Path(urllib.parse.unquote(r['href'])).name.lower() == fn.lower() for r in rows):
                break
        cache[fn] = got
        json.dump(cache, open(CACHE, 'w', encoding='utf-8'), indent=0)
        if i % 25 == 0:
            print(f'  [{i}/{len(docs)}]', flush=True)
    print(f'searched {len(cache)} leaflets -> {CACHE}')


def cmd_map(a, cur, index):
    cache = json.load(open(CACHE, encoding='utf-8'))
    cur.execute("select id, generic_name, key from medicines")
    meds = {mid: g for mid, g, _ in cur.fetchall()}
    cur.execute("select medicine_id, lower(name), kind from medicine_names")
    names = cur.fetchall()
    by_brand, by_name = {}, {}
    for mid, n, kind in names:
        (by_brand if kind == 'brand' else by_name).setdefault(n, set()).add(mid)
    # brand names carry ", Eye drops" etc. in places; index both forms
    for n in list(by_brand):
        by_brand.setdefault(n.split(',')[0].strip(), set()).update(by_brand[n])
    single = {}
    combo = {}
    for mid, g in meds.items():
        parts = [base(p) for p in re.split(r'\s+with\s+', g, flags=re.I)]
        if len(parts) > 1:
            combo.setdefault(frozenset(parts), set()).add(mid)
        else:
            single.setdefault(parts[0], set()).add(mid)
    for n, mids in by_name.items():           # aliases / generic spellings
        for mid in mids:
            if ' with ' not in meds[mid].lower():
                single.setdefault(base(n), set()).add(mid)

    rows_out = []
    for did, fn, form, text, nsec in load_docs(cur):
        tl = text.lower()
        brands = [b.split(',')[0].strip() for b in (index.get(fn.lower()) or {}).get('brands') or []]
        found = [r for rows in (cache.get(fn) or {}).values() for r in (rows or [])]
        exact = [r for r in found if Path(urllib.parse.unquote(r['href'])).name.lower() == fn.lower()]
        ingr_set = sorted({r['ingredient'] for r in exact})
        how = 'medsafe row links this file'
        if not exact:
            by_trade = [r for r in found if any(b and r['trade'].lower().startswith(b.lower()) for b in brands)]
            ingr_set = sorted({r['ingredient'] for r in by_trade})
            how = 'medsafe row matched by brand, not by file' if ingr_set else 'no medsafe CMI row'
        rec = {'document_id': did, 'file': fn, 'form': form, 'sections': nsec, 'brand': '; '.join(brands),
               'medsafe_ingredient': ' | '.join(ingr_set), 'target_medicine': '', 'target_id': '',
               'new_medicine': '', 'confidence': 'low', 'reason': how}
        # 1. a medicine already carrying the brand
        brand_hits = set()
        for b in brands:
            brand_hits |= by_brand.get(b.lower(), set())
        if len(ingr_set) != 1:
            if brand_hits and len(brand_hits) == 1:
                mid = next(iter(brand_hits))
                rec.update(target_medicine=meds[mid], target_id=mid, confidence='medium',
                           reason=how + '; brand already on this medicine; ingredient not confirmed')
            elif len(ingr_set) > 1:
                rec['reason'] = how + f'; Medsafe lists {len(ingr_set)} different ingredient sets'
            rows_out.append(rec)
            continue
        ingr = ingr_set[0]
        parts = [p.strip() for p in ingr.split('+') if p.strip()]
        bases = [base(p) for p in parts]
        corroborated = all(re.search(r'\b' + re.escape(b.split()[0]), tl) for b in bases)
        vaccine = bool(VACCINE.search(ingr)) or len(parts) > 4
        if len(parts) == 1:
            cands = set(single.get(bases[0], set()))
        else:
            cands = set(combo.get(frozenset(bases), set()))
        why = [how]
        if brand_hits & cands:
            cands = brand_hits & cands
            why.append('brand already on it')
        elif brand_hits and not cands:
            # the brand sits on a medicine with a different name (Postinor ->
            # Levonorgestrel Emergency Contraception): take it if the names agree
            agree = {m for m in brand_hits if all(b.split()[0] in meds[m].lower() for b in bases)}
            if len(agree) == 1:
                cands = agree
                why.append('brand already on it')
        if len(cands) == 1:
            mid = next(iter(cands))
            rec.update(target_medicine=meds[mid], target_id=mid)
            why.append('existing medicine')
        elif len(cands) > 1:
            rec['target_medicine'] = ' OR '.join(sorted(meds[m] for m in cands))
            why.append(f'{len(cands)} existing medicines fit - needs a human')
        else:
            name = ' With '.join(p.strip().title() for p in parts)
            rec.update(target_medicine=name, new_medicine='yes')
            why.append('new medicine')
        if not corroborated:
            why.append('ingredient NOT named in the leaflet text')
        if vaccine:
            why.append('vaccine/biological - naming needs a human')
        if nsec == 0:
            why.append('no sections')
        if (exact and corroborated and not vaccine and len(cands) <= 1 and nsec > 0):
            rec['confidence'] = 'high'
        elif len(cands) > 1 or vaccine or not corroborated or not exact:
            rec['confidence'] = 'medium'
        rec['reason'] = '; '.join(why)
        if fn in RETARGET and rec['confidence'] == 'high':
            g, must = RETARGET[fn]
            mid = next((m for m, gg in meds.items() if gg == g), None)
            if mid and must in tl:
                rec.update(target_medicine=g, target_id=mid, new_medicine='',
                           reason=rec['reason'] + f'; pharmacist review: belongs on {g}')
            else:
                rec.update(confidence='medium', reason=rec['reason'] + f'; retarget to {g} not confirmed')
        if fn in HOLD:
            rec.update(confidence='medium', reason=rec['reason'] + '; HELD on review: ' + HOLD[fn])
        rows_out.append(rec)

    path = OUT / 'unlinked-map.csv'
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(rows_out[0]))
        w.writeheader(); w.writerows(rows_out)
    from collections import Counter
    print(dict(Counter(r['confidence'] for r in rows_out)), '->', path)
    hi = [r for r in rows_out if r['confidence'] == 'high']
    print(f"high: {sum(1 for r in hi if r['new_medicine'])} to new medicines "
          f"({len({r['target_medicine'] for r in hi if r['new_medicine']})} distinct), "
          f"{sum(1 for r in hi if not r['new_medicine'])} to existing medicines")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['search', 'map'])
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--delay', type=float, default=2.5)
    a = ap.parse_args()
    index = {k.lower(): v for k, v in json.load(open('medsafe_index.json', encoding='utf-8')).items()}
    with psycopg.connect(a.dsn) as conn:
        cur = conn.cursor()
        (cmd_search if a.cmd == 'search' else cmd_map)(a, cur, index)


if __name__ == '__main__':
    main()
