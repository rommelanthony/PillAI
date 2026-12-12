"""
refresh_fetch.py - phase B step 1 of the stale-leaflet refresh.

Downloads the CURRENT Medsafe PDF for every corpus document and compares it
with the copy the corpus was built from (the May 2025 scrape on disk).

Why not compare with cmi_documents.source_hash: load_corpus.py fills that
column with sha256 of the FILENAME, not the file, so it can never detect a
changed leaflet. The baseline here is the sha256 of the original PDF bytes.

Polite: at least --delay seconds between requests; Medsafe answers bursts
with 403, so a 403/429/5xx backs off exponentially and retries. Resumable:
a file already downloaded is not fetched again, and the manifest is rewritten
after every document so an interrupted run loses nothing.

    python refresh_fetch.py --dsn ... --old-dir <May 2025 PDFs> --out-dir cmi_refresh_2026-12-11

Manifest (out-dir/manifest.json): filename -> {status, url, old_sha, new_sha, http}
  status: same | changed | removed | new_only | error
"""
import argparse, hashlib, json, os, sys, time
import urllib.request, urllib.error, urllib.parse

try:
    import psycopg
except ImportError:
    sys.exit("pip install 'psycopg[binary]'")

UA = 'Mozilla/5.0 (compatible; corpus-refresh/1.0; one request per second)'


def sha(b):
    return hashlib.sha256(b).hexdigest()


LAST_ERROR = ['none']


def fetch(url, delay, max_tries=6):
    wait = 30
    for attempt in range(max_tries):
        time.sleep(delay)
        # Some filenames have spaces ("Brevinor-1 21.pdf"). urllib refuses an
        # unencoded space with InvalidURL, which the generic retry below then
        # backed off on for 25 minutes per file.
        req = urllib.request.Request(urllib.parse.quote(url, safe=':/%'),
                                     headers={'User-Agent': UA})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, r.read(), r.headers.get('Content-Type', '')
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                return e.code, b'', ''
            if e.code in (403, 429) or e.code >= 500:
                LAST_ERROR[0] = f'{time.strftime("%H:%M:%S")} HTTP {e.code} on {url.rsplit("/", 1)[-1]}, backing off {wait}s'
                print(f'    HTTP {e.code} - backing off {wait}s', flush=True)
                time.sleep(wait)
                wait = min(wait * 2, 600)
                continue
            return e.code, b'', ''
        except Exception as e:  # network blip
            LAST_ERROR[0] = f'{time.strftime("%H:%M:%S")} {type(e).__name__} on {url.rsplit("/", 1)[-1]}'
            print(f'    {type(e).__name__}: {e} - retry in {wait}s', flush=True)
            time.sleep(wait)
            wait = min(wait * 2, 600)
    return -1, b'', ''


def write_progress(path, manifest, total, t0, done_at_start):
    from collections import Counter
    c = Counter(r['status'] for r in manifest.values())
    done = sum(v for k, v in c.items() if k != 'error')
    rate = (done - done_at_start) / max(time.time() - t0, 1)      # docs per second this run
    left = (total - done) / rate / 60 if rate > 0 else float('nan')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(f'updated     {time.strftime("%Y-%m-%d %H:%M:%S")}\n'
                f'done        {done} / {total}\n'
                f'changed     {c.get("changed", 0)}\n'
                f'same        {c.get("same", 0)}\n'
                f'removed     {c.get("removed", 0)}\n'
                f'errors      {c.get("error", 0)} (retried on the next run)\n'
                f'est. left   {left:.0f} min\n'
                f'last error  {LAST_ERROR[0]}\n'
                f'finished    {"yes" if done >= total else "no"}\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--old-dir', required=True)
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--delay', type=float, default=1.5)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--progress', default='refresh-progress.txt')
    args = ap.parse_args()
    if args.delay < 1:
        sys.exit('--delay must be at least 1 second')

    os.makedirs(os.path.join(args.out_dir, 'pdfs'), exist_ok=True)
    mpath = os.path.join(args.out_dir, 'manifest.json')
    manifest = json.load(open(mpath, encoding='utf-8')) if os.path.exists(mpath) else {}

    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()
        cur.execute("select source_filename, source_url from cmi_documents order by source_filename")
        docs = cur.fetchall()
    if args.limit:
        docs = docs[:args.limit]

    old_files = {f.lower(): f for f in os.listdir(args.old_dir)}
    t0 = time.time()
    done_at_start = sum(1 for r in manifest.values() if r['status'] != 'error')
    write_progress(args.progress, manifest, len(docs), t0, done_at_start)
    for i, (fn, url) in enumerate(docs, 1):
        if fn in manifest and manifest[fn]['status'] != 'error':
            continue
        old_name = old_files.get(fn.lower())
        old_sha = sha(open(os.path.join(args.old_dir, old_name), 'rb').read()) if old_name else None
        code, body, ctype = fetch(url, args.delay)
        rec = {'url': url, 'old_sha': old_sha, 'http': code, 'new_sha': None}
        if code == 200 and body[:5] == b'%PDF-':
            new_sha = sha(body)
            rec['new_sha'] = new_sha
            open(os.path.join(args.out_dir, 'pdfs', fn), 'wb').write(body)
            rec['status'] = ('new_only' if old_sha is None else
                             'same' if new_sha == old_sha else 'changed')
        elif code == 200:
            # Medsafe serves an HTML page for some withdrawn leaflets.
            rec['status'] = 'removed'
            rec['note'] = f'200 but not a PDF ({ctype})'
        elif code in (404, 410):
            rec['status'] = 'removed'
        else:
            rec['status'] = 'error'
        manifest[fn] = rec
        json.dump(manifest, open(mpath, 'w', encoding='utf-8'), indent=1)
        write_progress(args.progress, manifest, len(docs), t0, done_at_start)
        if i % 50 == 0 or rec['status'] not in ('same',):
            el = time.time() - t0
            print(f'  [{i}/{len(docs)}] {fn}: {rec["status"]} (http {code})  {el/60:.0f} min', flush=True)

    from collections import Counter
    print('\n', dict(Counter(r['status'] for r in manifest.values())))


if __name__ == '__main__':
    main()

