"""
heading_map.py - step 3 of the 12 Dec gap fix: section headings over 9 words.

Most are not headings at all: the parser took the first line of the section
body as its heading ("Store it in a cool dry place away from moisture"), so
the heading is wrong AND that line is missing from the body. Three rules, each
applied only where the match is unambiguous:

  rename   a real heading that is merely long ("What is ADVANTAN used for and
           how does it work") -> the canonical heading for its section_key.
           Body untouched.
  lift     a whole instruction or subheading standing in for the heading
           (storage lines starting "Store", side-effect frequency bands)
           -> canonical heading, and the original text is put back as the
           first line of the body so nothing is lost.
  leave    everything else: fragments cut mid-sentence, prose after a colon,
           text that belongs to a different section. Listed, not touched.

    python heading_map.py --dsn ... --out cmi_gapfix_2026-12-12/heading-map.json [--apply]
"""
import argparse, json, re
import psycopg

CANON = {'used_for': 'What it is used for', 'warnings': 'Before you use it',
         'dose': 'How to use it', 'side_effects': 'Side effects', 'storage': 'Storage',
         'interactions': 'Taking other medicines', 'while_using': 'While you are using it',
         'description': 'Product description'}

REAL_HEADING = {
    'used_for': re.compile(r'^what\b.*\bused for\b(?:[^.:;•]*)\??$', re.I),
    'warnings': re.compile(r'^before you (?:start to )?(?:take|use|have|are given|or your baby takes)\b'
                           r'[^.:;•]*\bwhen you must not (?:take|use|have) it$', re.I),
}
SIDE_BAND = re.compile(r'^side effects reported (?:very )?(?:commonly|uncommonly|rarely|very rarely)'
                       r'\s*\([^)]*\)$', re.I)


def classify(key, h):
    h = h.strip()
    rx = REAL_HEADING.get(key)
    if rx and rx.match(h):
        return 'rename'
    if key == 'storage' and re.match(r'^store\b', h, re.I):
        return 'lift'
    if key == 'side_effects' and SIDE_BAND.match(h):
        return 'lift'
    return 'leave'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    plan = {'rename': [], 'lift': [], 'leave': []}
    with psycopg.connect(a.dsn) as conn:
        cur = conn.cursor()
        cur.execute(r"""select s.id, s.section_key, s.heading, s.body, d.source_filename
                        from cmi_sections s join cmi_documents d on d.id = s.document_id
                        where array_length(regexp_split_to_array(trim(s.heading), '\s+'), 1) > 9
                        order by d.source_filename, s.ordinal""")
        for sid, key, h, body, fn in cur.fetchall():
            kind = classify(key, h)
            new_h = CANON.get(key, h) if kind != 'leave' else h
            plan[kind].append({'section_id': sid, 'file': fn, 'section_key': key,
                               'old_heading': h, 'new_heading': new_h,
                               'body_changed': kind == 'lift'})
            if a.apply and kind == 'rename':
                cur.execute("update cmi_sections set heading=%s where id=%s", (new_h, sid))
            elif a.apply and kind == 'lift':
                cur.execute("update cmi_sections set heading=%s, body=%s where id=%s",
                            (new_h, h.strip() + '\n' + (body or ''), sid))
        if a.apply:
            conn.commit()
        else:
            conn.rollback()
    json.dump(plan, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'== {"APPLIED" if a.apply else "DRY RUN"} ==  rename {len(plan["rename"])} | '
          f'lift {len(plan["lift"])} | leave {len(plan["leave"])}')
    for k in ('rename', 'lift', 'leave'):
        print(f'\n-- {k} --')
        for p in plan[k]:
            print(f'  [{p["section_key"]}] {p["file"][:30]:<30} "{p["old_heading"][:80]}"'
                  + (f'  ->  "{p["new_heading"]}"' if k != 'leave' else ''))


if __name__ == '__main__':
    main()
