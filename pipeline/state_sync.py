#!/usr/bin/env python3
"""
state_sync.py - carry the weekly refresh's working files between runs.

refresh_scheduled.py keeps state on disk (the Medsafe workbook, the Medsafe
index, the full leaflet text the validator checks against, and the hash of
every leaflet it last accepted). On a PC that disk persists; on GitHub Actions
every run starts empty. So the files live in public.pipeline_state in the
Pill-AI database (Sydney), gzipped. RLS is on with no policies and the anon
and authenticated roles have no grants, so the app can never read them.

    python state_sync.py status           # what is stored, and how it compares with disk
    python state_sync.py push             # disk -> database (only files that changed)
    python state_sync.py pull             # database -> disk (overwrites local copies)

The workflow pulls before the refresh and pushes after it, whatever the exit
code, because a gate or rollback still updates the history log.
"""
import argparse, gzip, hashlib, os, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'patient_layer'))
import psycopg  # noqa: E402
import db  # noqa: E402

FILES = [
    'medsafe_CMI_combined.xlsx',
    'medsafe_index.json',
    'raw_text_full.json',
    'refresh-state.json',
    'medlist_enriched.json',
    'pdf_meta.json',
    'refresh-reports/history.log',
    'refresh-reports/latest.txt',  # newest run report, kept out of the public Actions log
]


def sha(b):
    return hashlib.sha256(b).hexdigest()


def stored(cur):
    cur.execute('select name, sha256, size_bytes, updated_at from pipeline_state')
    return {n: (s, z, u) for n, s, z, u in cur.fetchall()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=('status', 'push', 'pull'))
    ap.add_argument('--dir', default=None, help='pipeline folder holding the files (default: this one)')
    a = ap.parse_args()
    base = Path(a.dir).resolve() if a.dir else HERE
    with psycopg.connect(db.dsn()) as conn:
        cur = conn.cursor()
        have = stored(cur)
        if a.cmd == 'status':
            for f in FILES:
                p = base / f
                local = sha(p.read_bytes()) if p.exists() else None
                s = have.get(f)
                state = ('not stored' if not s else 'same' if local == s[0]
                         else 'no local copy' if local is None else 'differs')
                print(f'{f:32} {state:14} {f"{s[1]:,} bytes, {s[2]:%Y-%m-%d %H:%M}" if s else ""}')
        elif a.cmd == 'push':
            n = 0
            for f in FILES:
                p = base / f
                if not p.exists():
                    continue
                b = p.read_bytes()
                h = sha(b)
                if have.get(f, (None,))[0] == h:
                    continue
                cur.execute("""insert into pipeline_state (name, body, sha256, size_bytes, updated_at)
                               values (%s, %s, %s, %s, now())
                               on conflict (name) do update set body = excluded.body, sha256 = excluded.sha256,
                                 size_bytes = excluded.size_bytes, updated_at = now()""",
                            (f, gzip.compress(b, 6), h, len(b)))
                n += 1
                print(f'  pushed {f} ({len(b):,} bytes)')
            conn.commit()
            print(f'{n} file(s) pushed')
        else:
            cur.execute('select name, body, sha256 from pipeline_state')
            n = 0
            for name, body, h in cur.fetchall():
                if name not in FILES:
                    continue
                b = gzip.decompress(bytes(body))
                if sha(b) != h:
                    sys.exit(f'{name}: stored copy is corrupt (hash mismatch) - not written')
                p = base / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b)
                n += 1
                print(f'  pulled {name} ({len(b):,} bytes)')
            missing = [f for f in FILES[:4] if not (base / f).exists()]
            if missing:
                sys.exit(f'missing required state: {", ".join(missing)} - run "state_sync.py push" from the PC first')
            print(f'{n} file(s) pulled')


if __name__ == '__main__':
    main()
