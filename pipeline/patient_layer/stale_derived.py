#!/usr/bin/env python3
"""
stale_derived.py - keep the 7 patient-question answers honest after a leaflet refresh.

refresh_apply.py regenerates used_for / dose / side_effects when their section
changes. The patient-question answers (missed_dose, alcohol, ...) are built from
SEVERAL sections, listed in answers.source_sections. This script stores a hash of
those sections in answers.source_hash, and on later runs marks an answer stale
(is_stale = true -> not served) when the leaflet text behind it has changed or
the leaflet was withdrawn. Regenerate stale ones with gen_patient_intents.py.

  python stale_derived.py            # report only
  python stale_derived.py --commit   # set missing hashes, mark changed rows stale
Run it after every Medsafe refresh.
"""
import argparse, hashlib
import psycopg
import db

Q = """
select a.id, a.source_hash, a.is_stale, d.withdrawn_at,
       (select string_agg(s.section_key || ':' || coalesce(s.body,''), E'\\n' order by s.section_key, s.ordinal)
          from cmi_sections s where s.document_id = d.id and s.section_key = any(a.source_sections)) as txt
from answers a
left join lateral (select * from cmi_documents d where d.source_url = a.source_url
                   and d.medicine_id = a.medicine_id order by d.withdrawn_at nulls first limit 1) d on true
where a.source_sections is not null
"""


def h(t):
    return hashlib.sha256((t or '').encode('utf-8')).hexdigest()[:32]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--commit', action='store_true')
    a = ap.parse_args()
    with psycopg.connect(db.dsn()) as conn:
        cur = conn.cursor()
        cur.execute(Q)
        rows = cur.fetchall()
        seeded = changed = withdrawn = 0
        for aid, old, stale, wd, txt in rows:
            new = h(txt)
            if wd is not None and not stale:
                cur.execute("""update answers set is_stale = true, stale_at = now(),
                               stale_reason = 'source leaflet withdrawn' where id = %s""", (aid,))
                withdrawn += 1
            elif old is None:
                cur.execute("update answers set source_hash = %s where id = %s", (new, aid))
                seeded += 1
            elif old != new and not stale:
                cur.execute("""update answers set is_stale = true, stale_at = now(),
                               stale_reason = 'source sections changed - regenerate' where id = %s""", (aid,))
                changed += 1
        print(f'{len(rows)} derived answers | hash seeded {seeded} | changed -> stale {changed} | '
              f'withdrawn -> stale {withdrawn}')
        conn.commit() if a.commit else conn.rollback()
        print('COMMITTED' if a.commit else 'DRY RUN - rolled back')


if __name__ == '__main__':
    main()
