"""
refresh_scheduled.py - the weekly Medsafe leaflet refresh, unattended.

Chains the steps that were run by hand on 11-12 Dec 2026, with a gate before
anything is written and an automatic rollback if the canaries fail.

  1  backup     answers snapshot (answer_snapshots, label refresh-auto-YYYY-MM-DD),
                copies of the workbook / Medsafe index / full-text JSON, and the
                document + answer state this run may change (refresh-runs/<date>/backup)
  2  fetch      Medsafe's CMI index, then every live leaflet from Medsafe's OWN
                link for that file (stored URL only as a fall-back). Polite:
                2 s between requests, exponential back-off on 403/429/5xx.
                A leaflet is compared by its bytes with refresh-state.json
                (sha256 of the last copy accepted); only changed PDFs are kept.
  3  dry run    refresh_apply.py (sections) and gapfix_withdrawn.py (leaflets
                Medsafe no longer serves, matched by withdrawn_match.py).
     GATE       abort with nothing written if more than --max-changed (50)
                leaflets changed text, more than --max-withdrawn (10) were
                withdrawn, too many fetches failed, or a dry run errored.
  4  apply      moved links followed, sections replaced (old ones backed up),
                withdrawn leaflets marked withdrawn (never deleted), raw text
                for the validator refreshed.
  5  regenerate generate_answers.py --ids for answers whose source section
                changed (and answers of a withdrawn leaflet whose medicine keeps
                a sibling leaflet).
  6  safety     every fix in safety_fixes.json re-checked; a lost one is restored
                from the latest earlier version that still passes.
  7  flag       every changed / regenerated / restored answer: is_stale = true,
                reviewed_at = NULL, stale_reason "leaflet updated <date>".
                Answers whose leaflet is withdrawn: is_stale, "leaflet withdrawn".
                The RLS policy serves only reviewed, non-stale answers, so these
                stop serving until a pharmacist re-reviews them. reviewed_at is
                only ever cleared, never set.
  8  validate   validate_corpus.py with the full-text JSON. A canary failure rolls
                this run back (answers, sections, documents, files) and
                validates again.
  9  alerts     a PASSED run writes leaflet updated / withdrawn rows to
                medicine_changes (change_alerts.py) for the app's change alerts.
  10 report     refresh-reports/refresh-YYYY-MM-DD.txt + one line in history.log.

Exit codes: 0 done (or nothing changed) | 1 canary failure, rolled back |
2 gate tripped, nothing applied | 3 infrastructure error (network, database,
crash) - the only one worth retrying.

The database password and OpenAI key are read from the environment or the
Windows user environment (PILLAI_DB_PASSWORD, OPENAI_API_KEY) and never written
or printed: every child's output is masked before it is logged.

    python refresh_scheduled.py                 # the weekly run
    python refresh_scheduled.py --dry-run       # fetch + dry runs + gate, write nothing
"""
import argparse, ctypes, datetime as dt, hashlib, json, os, re, shutil, subprocess, sys, time, traceback
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.chdir(HERE)
sys.path.insert(0, str(HERE))

import psycopg
import refresh_fetch
from withdrawn_match import Links

INDEX_URL = 'https://www.medsafe.govt.nz/consumers/cmi/cmiindex.htm'
XLSX = HERE / 'medsafe_CMI_combined.xlsx'
INDEX_JSON = HERE / 'medsafe_index.json'
RAW_JSON = HERE / 'raw_text_full.json'
STATE = HERE / 'refresh-state.json'
SAFETY = HERE / 'safety_fixes.json'
REPORTS = HERE / 'refresh-reports'
RUNS = HERE / 'refresh-runs'
POOLER = 'aws-0-ap-southeast-2.pooler.supabase.com:5432/postgres'
DB_USER = 'postgres.tmwdtttwzwjeogtwaiht'

SECRETS = []


class GateTripped(Exception):
    pass


class Infra(Exception):
    pass


# ── plumbing ────────────────────────────────────────────────────────────────
def user_env(name):
    v = os.environ.get(name)
    if v:
        return v
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def mask(s):
    for x in SECRETS:
        if x:
            s = s.replace(x, '<secret>')
    return s


def keep_awake(on):
    if os.name == 'nt':
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(
            ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))


class Log:
    def __init__(self, path):
        self.f = open(path, 'a', encoding='utf-8')

    def __call__(self, *parts):
        line = mask(' '.join(str(p) for p in parts))
        stamp = time.strftime('%H:%M:%S')
        print(f'{stamp} {line}', flush=True)
        self.f.write(f'{stamp} {line}\n'); self.f.flush()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def run_child(log, out_file, *args, ok=(0,)):
    """Run a pipeline script with --dsn, masked output to out_file."""
    cmd = [sys.executable, '-u', *map(str, args)]
    log('  run', ' '.join(str(a) for a in args if a != DSN[0]))
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    p = subprocess.run(cmd, cwd=HERE, env=env, capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    text = mask((p.stdout or '') + ('\n--- stderr ---\n' + p.stderr if p.stderr else ''))
    Path(out_file).write_text(text + f'\nEXIT CODE: {p.returncode}\n', encoding='utf-8')
    if p.returncode not in ok:
        raise RuntimeError(f'{Path(args[0]).name} exited {p.returncode} - see {out_file}')
    return p.returncode, text


DSN = [None]


# ── steps ───────────────────────────────────────────────────────────────────
def backup(log, cur, conn, run, label):
    b = run / 'backup'
    b.mkdir(parents=True, exist_ok=True)
    for f in (XLSX, INDEX_JSON, RAW_JSON, STATE):
        if f.exists():
            shutil.copy2(f, b / f.name)
    cur.execute("select count(*) from answer_snapshots where snapshot_label=%s", (label,))
    if cur.fetchone()[0]:
        raise Infra(f'snapshot {label} already exists')
    cur.execute("""insert into answer_snapshots (snapshot_label, taken_at, answer_id, medicine_id, intent,
                       lang, form_group, body, source_url, generated_by, generated_at)
                   select %s, now(), id, medicine_id, intent, lang, form_group, body, source_url,
                          generated_by, generated_at from answers""", (label,))
    n = cur.rowcount
    cur.execute("""select id, source_url, source_filename, source_hash, cmi_version_date::text,
                          fetched_at::text, withdrawn_at::text, replaced_by, replacement_type, withdrawn_note
                   from cmi_documents""")
    cols = [d.name for d in cur.description]
    docs = [dict(zip(cols, r)) for r in cur.fetchall()]
    cur.execute("select id, source_url, is_stale, stale_reason, stale_at::text from answers")
    cols = [d.name for d in cur.description]
    answers = [dict(zip(cols, r)) for r in cur.fetchall()]
    json.dump({'documents': docs, 'answers': answers}, open(b / 'db-state.json', 'w', encoding='utf-8'))
    conn.commit()
    log(f'  snapshot {label}: {n} answers; files and document/answer state saved to {b}')
    return n


def fetch_all(log, cur, run, delay, limit=0):
    pdfs = run / 'pdfs'
    pdfs.mkdir(parents=True, exist_ok=True)
    code, body, _ = refresh_fetch.fetch(INDEX_URL, delay, max_tries=5)
    if code != 200 or b'.pdf' not in body.lower():
        raise Infra(f'could not read the Medsafe CMI index (HTTP {code})')
    html = body.decode('utf-8', errors='replace')
    (run / 'cmiindex.htm').write_text(html, encoding='utf-8')
    p = Links(); p.feed(html)
    index = {}
    for href, _ in p.links:
        index.setdefault(urllib.parse.unquote(href.rsplit('/', 1)[-1]).lower(),
                         urllib.parse.urljoin(INDEX_URL, href))
    log(f'  Medsafe index: {len(index)} leaflet links')

    state = json.load(open(STATE, encoding='utf-8')) if STATE.exists() else {}
    cur.execute("""select source_filename, source_url from cmi_documents
                   where withdrawn_at is null order by source_filename""")
    docs = cur.fetchall()
    if limit:
        docs = docs[:limit]
    manifest, t0 = {}, time.time()
    for i, (fn, url) in enumerate(docs, 1):
        idx_url = index.get(fn.lower())
        if idx_url and idx_url.lower() == (url or '').lower():
            idx_url = None          # same address, only the letter case differs
        tries = [u for u in (idx_url, url) if u]
        tries = list(dict.fromkeys(tries))
        rec = {'url': url, 'old_sha': state.get(fn), 'new_sha': None}
        for u in tries:
            code, body, ctype = refresh_fetch.fetch(u, delay)
            rec['http'] = code
            if code == 200 and body[:5] == b'%PDF-':
                rec['new_sha'] = sha(body)
                if u != url:
                    rec['moved_to'] = u
                if rec['new_sha'] != rec['old_sha']:
                    (pdfs / fn).write_bytes(body)
                rec['status'] = 'same' if rec['new_sha'] == rec['old_sha'] else 'changed'
                if rec['old_sha'] is None:
                    rec['note'] = 'no baseline hash yet - compared by text'
                break
            elif code == 200 or code in (404, 410):
                rec['status'] = 'removed'
                rec['note'] = f'HTTP {code}' + (' (not a PDF)' if code == 200 else '')
            else:
                rec['status'] = 'error'
        manifest[fn] = rec
        if i % 100 == 0:
            log(f'  [{i}/{len(docs)}] {(time.time() - t0) / 60:.0f} min')
    json.dump(manifest, open(run / 'manifest.json', 'w', encoding='utf-8'), indent=1)
    from collections import Counter
    c = Counter(r['status'] for r in manifest.values())
    log(f'  fetched {len(docs)} live leaflets in {(time.time() - t0) / 60:.0f} min: {dict(c)}; '
        f'followed Medsafe\'s link for {sum(1 for r in manifest.values() if r.get("moved_to"))}')
    return manifest


def update_raw_text(log, files_text, run):
    """Workbook + full-text JSON the validator reads. Strips characters openpyxl refuses."""
    if not files_text:
        return 0
    import pandas as pd
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    raw_full = json.load(open(RAW_JSON, encoding='utf-8')) if RAW_JSON.exists() else {}
    df = pd.read_excel(XLSX)
    n0 = len(df)
    for fn, text in files_text.items():
        if fn in raw_full or len(text) > 32000:
            raw_full[fn] = text
    clean = {fn: ILLEGAL_CHARACTERS_RE.sub('', t)[:32000] for fn, t in files_text.items()}
    hit = df.Filename.isin(clean)
    df.loc[hit, 'Content'] = df.loc[hit, 'Filename'].map(clean)
    df['Content'] = df['Content'].map(lambda s: ILLEGAL_CHARACTERS_RE.sub('', s) if isinstance(s, str) else s)
    tmp = run / 'workbook.tmp.xlsx'
    df.to_excel(tmp, index=False)
    back = pd.read_excel(tmp)
    if len(back) != n0:
        raise RuntimeError('workbook did not read back with the same row count')
    shutil.move(str(tmp), XLSX)
    json.dump(raw_full, open(RAW_JSON, 'w', encoding='utf-8'), ensure_ascii=False)
    log(f'  validator raw text refreshed for {int(hit.sum())} leaflet(s)')
    return int(hit.sum())


def safety_check(log, cur, label):
    cfg = json.load(open(SAFETY, encoding='utf-8'))['fixes']
    results, restored = [], []
    for fx in cfg:
        aid, pats = fx['answer_id'], [re.compile(p) for p in fx['require']]
        ok = lambda body: body is not None and all(p.search(body) for p in pats)
        cur.execute("select body from answers where id=%s", (aid,))
        r = cur.fetchone()
        if r is None:
            results.append((aid, fx['label'], 'MISSING - answer row not found'))
            continue
        if ok(r[0]):
            results.append((aid, fx['label'], 'intact'))
            continue
        cur.execute("""select body, snapshot_label from answer_snapshots where answer_id=%s
                       order by taken_at desc""", (aid,))
        good = next(((b, l) for b, l in cur.fetchall() if ok(b)), None)
        if good is None:
            results.append((aid, fx['label'], 'LOST - no earlier version passes; NOT restored'))
            continue
        cur.execute("update answers set body=%s where id=%s", (good[0], aid))
        restored.append(aid)
        results.append((aid, fx['label'], f'RESTORED from snapshot {good[1]}'))
    for aid, lab, res in results:
        log(f'  {aid} {lab}: {res}')
    return results, restored


def patient_layer(log, run, R, today):
    """Plain-language rewrite of the core answers this run regenerated, then
    stale_derived.py for the 7 patient-question answers built from several
    sections, and gen_quiz.py stale for Learn quiz questions. A failure is recorded in the report; the core run stands."""
    P = R['patient']
    ids = R['regen'].get('rewritten_ids', []) if R['regen'] else []
    if not ids:
        P['plain_rewrite'] = 'skipped - no core answer was regenerated'
    else:
        try:
            out_jsonl = run / 'plain.jsonl'
            run_child(log, run / 'plain-generate.txt', 'patient_layer/plain_rewrite.py', 'generate',
                      '--out', out_jsonl, '--ids', ','.join(map(str, ids)), '--fresh')
            from collections import Counter
            c = Counter(json.loads(l)['status'] for l in open(out_jsonl, encoding='utf-8'))
            _, out = run_child(log, run / 'plain-apply.txt', 'patient_layer/plain_rewrite.py', 'apply',
                               '--in', out_jsonl, '--label', f'refresh-{run.name}', '--commit')
            m = re.search(r'rewritten (\d+)', out)
            P['plain_rewrite'] = (f'{m.group(1) if m else "?"} of {len(ids)} rewritten; gate results {dict(c)} '
                                  f'(a failed gate keeps the regenerated text)')
        except Exception as e:
            P['plain_rewrite'] = f'FAILED - {mask(str(e))}'
    try:
        _, out = run_child(log, run / 'stale-derived.txt', 'patient_layer/stale_derived.py', '--commit')
        m = re.search(r'(\d+ derived answers.*)', out)
        P['stale_derived'] = m.group(1).strip() if m else 'ran (no summary line)'
    except Exception as e:
        P['stale_derived'] = f'FAILED - {mask(str(e))}'
    try:
        # Interaction checker: new leaflet text gives new candidates (unreviewed),
        # and quotes from changed or withdrawn leaflets stop serving.
        _, out = run_child(log, run / 'interactions-sync.txt', 'gen_interactions.py', 'sync', '--commit')
        m = re.search(r'(interactions: .*)', out)
        P['interactions'] = m.group(1).strip() if m else 'ran (no summary line)'
    except Exception as e:
        P['interactions'] = f'FAILED - {mask(str(e))}'
    try:
        _, out = run_child(log, run / 'stale-quiz.txt', 'quiz/gen_quiz.py', 'stale', '--commit')
        m = re.search(r'(quiz: .*)', out)
        P['stale_quiz'] = m.group(1).strip() if m else 'ran (no summary line)'
    except Exception as e:
        P['stale_quiz'] = f'FAILED - {mask(str(e))}'
    for k, v in P.items():
        log(f'  {k}: {v}')


def flag(cur, ids, reason):
    if not ids:
        return 0
    cur.execute("""update answers set is_stale=true, reviewed_at=null, stale_reason=%s, stale_at=now()
                   where id = any(%s)""", (reason, sorted(ids)))
    return cur.rowcount


def rollback(log, conn, run, label, touched_docs):
    """Undo this run: answers from the snapshot + saved state, sections from the
    backups, documents from the saved state, files from the copies."""
    b = run / 'backup'
    st = json.load(open(b / 'db-state.json', encoding='utf-8'))
    cur = conn.cursor()
    cur.execute("""update answers a set body=s.body, source_url=s.source_url,
                          generated_by=s.generated_by, generated_at=s.generated_at
                   from answer_snapshots s
                   where s.snapshot_label=%s and s.answer_id=a.id
                     and (a.body is distinct from s.body or a.source_url is distinct from s.source_url
                          or a.generated_at is distinct from s.generated_at)""", (label,))
    n_ans = cur.rowcount
    for a in st['answers']:
        cur.execute("""update answers set is_stale=%s, stale_reason=%s, stale_at=%s
                       where id=%s and (is_stale is distinct from %s or stale_reason is distinct from %s)""",
                    (a['is_stale'], a['stale_reason'], a['stale_at'], a['id'], a['is_stale'], a['stale_reason']))
    docs = {d['id']: d for d in st['documents']}
    for did in touched_docs:
        d = docs.get(did)
        if not d:
            continue
        cur.execute("""update cmi_documents set source_url=%s, source_filename=%s, source_hash=%s,
                       cmi_version_date=%s, fetched_at=%s, withdrawn_at=%s, replaced_by=%s,
                       replacement_type=%s, withdrawn_note=%s where id=%s""",
                    (d['source_url'], d['source_filename'], d['source_hash'], d['cmi_version_date'],
                     d['fetched_at'], d['withdrawn_at'], d['replaced_by'], d['replacement_type'],
                     d['withdrawn_note'], did))
    secs = json.load(open(b / 'sections.json', encoding='utf-8')) if (b / 'sections.json').exists() else {}
    for did, rows in secs.items():
        cur.execute("delete from cmi_sections where document_id=%s", (int(did),))
        cur.executemany("insert into cmi_sections (document_id, ordinal, heading, section_key, body) "
                        "values (%s,%s,%s,%s,%s)",
                        [(int(did), r['ordinal'], r['heading'], r['section_key'], r['body']) for r in rows])
    conn.commit()
    for f in (XLSX, INDEX_JSON, RAW_JSON, STATE):
        if (b / f.name).exists():
            shutil.copy2(b / f.name, f)
    log(f'  ROLLED BACK: {n_ans} answer bodies, {len(touched_docs)} documents, '
        f'{len(secs)} documents\' sections, files restored')


# ── main ────────────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true', help='fetch, dry runs and gate only')
    ap.add_argument('--max-changed', type=int, default=50)
    ap.add_argument('--max-withdrawn', type=int, default=10)
    ap.add_argument('--max-fetch-errors', type=int, default=25)
    ap.add_argument('--delay', type=float, default=2.0)
    ap.add_argument('--limit', type=int, default=0, help='testing: fetch only the first N leaflets (needs --dry-run)')
    ap.add_argument('--reuse-run', help='testing: reuse the manifest and PDFs of an earlier run folder instead of fetching')
    a = ap.parse_args()
    if a.limit and not a.dry_run:
        sys.exit('--limit is for testing and needs --dry-run')

    today = dt.date.today().isoformat()
    REPORTS.mkdir(exist_ok=True); RUNS.mkdir(exist_ok=True)
    run = RUNS / today
    if run.exists():
        run = RUNS / f'{today}-{time.strftime("%H%M")}'
    run.mkdir(parents=True)
    log = Log(run / 'run.log')
    lock = RUNS / '.lock'
    if lock.exists() and time.time() - lock.stat().st_mtime < 12 * 3600:
        log('another refresh is running (refresh-runs/.lock) - exiting'); return 3
    lock.write_text(str(os.getpid()))
    keep_awake(True)

    pw, key = user_env('PILLAI_DB_PASSWORD'), user_env('OPENAI_API_KEY')
    enc = urllib.parse.quote(pw or '', safe='')
    SECRETS.extend([pw, enc, key])
    DSN[0] = f'postgresql://{DB_USER}:{enc}@{POOLER}'
    SECRETS.append(DSN[0])
    if key:
        os.environ['OPENAI_API_KEY'] = key

    label = f'refresh-auto-{today}' + ('' if run.name == today else run.name[len(today):])
    R = {'date': today, 'run_dir': str(run.relative_to(HERE)), 'outcome': 'error', 'label': label,
         'changed': [], 'withdrawn': [], 'refused': [], 'byte_only': 0, 'moved': [],
         'flag_updated': [], 'flag_withdrawn': [], 'safety': [], 'regen': {}, 'validate': {},
         'fetch': {}, 'notes': [], 'patient': {}}
    code = 3
    started = dt.datetime.now(dt.timezone.utc)
    touched_docs = set()
    conn = None
    try:
        if not pw:
            raise Infra('PILLAI_DB_PASSWORD is not set')
        try:
            conn = psycopg.connect(DSN[0], connect_timeout=30)
        except Exception as e:
            raise Infra(f'database unreachable ({type(e).__name__})')
        cur = conn.cursor()
        cur.execute("alter table answers add column if not exists stale_reason text")
        cur.execute("alter table answers add column if not exists stale_at timestamptz")
        conn.commit()

        log(f'== Medsafe refresh {today} {"(DRY RUN)" if a.dry_run else ""} ==')
        log('1 backup')
        if not a.dry_run:
            backup(log, cur, conn, run, label)

        log('2 fetch')
        if a.reuse_run:
            # testing: replay an earlier run's fetch instead of downloading again
            src = Path(a.reuse_run)
            shutil.copy2(src / 'manifest.json', run / 'manifest.json')
            shutil.copy2(src / 'cmiindex.htm', run / 'cmiindex.htm')
            shutil.copytree(src / 'pdfs', run / 'pdfs', dirs_exist_ok=True)
            manifest = json.load(open(run / 'manifest.json', encoding='utf-8'))
            log(f'  reusing the fetch from {src} ({len(manifest)} leaflets)')
        else:
            manifest = fetch_all(log, cur, run, a.delay, a.limit)
        from collections import Counter
        R['fetch'] = dict(Counter(r['status'] for r in manifest.values()))
        errors = [f for f, r in manifest.items() if r['status'] == 'error']
        if len(errors) > a.max_fetch_errors:
            raise Infra(f'{len(errors)} leaflets could not be fetched (limit {a.max_fetch_errors}) - '
                        f'Medsafe or the network is not answering properly')
        removed = sorted(f for f, r in manifest.items() if r['status'] == 'removed')

        log('3 dry runs')
        run_child(log, run / 'apply-dryrun.txt', 'refresh_apply.py', '--dsn', DSN[0], '--refresh-dir', run)
        dry = json.load(open(run / 'dryrun-result.json', encoding='utf-8'))
        if removed:
            run_child(log, run / 'withdrawn-match.txt', 'withdrawn_match.py', '--dsn', DSN[0],
                      '--html', run / 'cmiindex.htm', '--manifest', run / 'manifest.json',
                      '--old-index', INDEX_JSON, '--out', run / 'withdrawn-match.json')
            # A different file under the same brand is a human decision (penmix
            # was once auto-matched to the wrong insulin): record it, do not load it.
            hand = {}
            for r in json.load(open(run / 'withdrawn-match.json', encoding='utf-8')):
                if r['type'] in ('renamed', 'moved'):
                    hand[r['file']] = {'type': 'renamed_unverified',
                                       'note': f'possible replacement {r.get("url")} - check by hand. ' + r.get('note', '')}
            json.dump(hand, open(run / 'decisions_overrides.json', 'w', encoding='utf-8'), indent=1)
            run_child(log, run / 'withdrawn-dryrun.txt', 'gapfix_withdrawn.py', '--dsn', DSN[0], '--dir', run)
        R['changed'] = [t['file'] for t in dry['text_changed']]
        R['refused'] = dry['refused']
        R['byte_only'] = len(dry['byte_only'])
        R['withdrawn'] = removed
        R['moved'] = sorted(f for f, r in manifest.items() if r.get('moved_to'))
        log(f'  text changed {len(R["changed"])} | byte-only {R["byte_only"]} | parse refused '
            f'{len(R["refused"])} | withdrawn {len(removed)} | moved link {len(R["moved"])}')

        problems = []
        if len(R['changed']) > a.max_changed:
            problems.append(f'{len(R["changed"])} leaflets changed text (limit {a.max_changed})')
        if len(removed) > a.max_withdrawn:
            problems.append(f'{len(removed)} leaflets withdrawn (limit {a.max_withdrawn})')
        if problems:
            raise GateTripped('; '.join(problems))
        if a.dry_run:
            R['outcome'] = 'dry run - gate passed, nothing written'; code = 0
            return code

        log('4 apply')
        cur.execute("select id, source_filename, source_url from cmi_documents where withdrawn_at is null")
        by_fn = {fn: (did, url) for did, fn, url in cur.fetchall()}
        affected = set(R['changed']) | set(removed) | set(R['moved'])
        sec_backup = {}
        for fn in affected:
            did = by_fn[fn][0]
            touched_docs.add(did)
            cur.execute("select ordinal, heading, section_key, body from cmi_sections where document_id=%s", (did,))
            sec_backup[did] = [{'ordinal': o, 'heading': h, 'section_key': k, 'body': b}
                               for o, h, k, b in cur.fetchall()]
        for fn in dry['byte_only']:
            touched_docs.add(by_fn[fn][0])
        json.dump(sec_backup, open(run / 'backup' / 'sections.json', 'w', encoding='utf-8'), ensure_ascii=False)
        for fn in R['moved']:
            did, old = by_fn[fn]
            new = manifest[fn]['moved_to']
            cur.execute("update cmi_documents set source_url=%s where id=%s", (new, did))
            cur.execute("update answers set source_url=%s where source_url=%s", (new, old))
            manifest[fn]['url'] = new
        conn.commit()
        if R['moved']:
            log(f'  followed Medsafe\'s link for {len(R["moved"])} leaflet(s)')
        json.dump(manifest, open(run / 'manifest.json', 'w', encoding='utf-8'), indent=1)

        run_child(log, run / 'apply.txt', 'refresh_apply.py', '--dsn', DSN[0], '--refresh-dir', run, '--apply')
        res = json.load(open(run / 'apply-result.json', encoding='utf-8'))
        regen = set(res['regen_ids'])
        stale_withdrawn = set()
        new_text = {}
        import parse_cmi
        for t in res['text_changed']:
            new_text[t['file']] = parse_cmi.extract_text(run / 'pdfs' / t['file'])
        if removed:
            run_child(log, run / 'withdrawn-apply.txt', 'gapfix_withdrawn.py', '--dsn', DSN[0], '--dir', run, '--apply')
            w = json.load(open(run / 'withdrawn-apply.json', encoding='utf-8'))
            regen |= set(w['regen_ids'])
            stale_withdrawn |= set(w['stale_ids'])
            nt = run / 'new_raw_text.json'
            if nt.exists():
                new_text.update(json.load(open(nt, encoding='utf-8')))
        update_raw_text(log, new_text, run)

        # refresh-state: the bytes now accepted for each leaflet. A refused parse
        # keeps no new baseline, so it is tried (and reported) again next week.
        state = json.load(open(STATE, encoding='utf-8')) if STATE.exists() else {}
        refused = set(res['refused'])
        for fn, r in manifest.items():
            if r.get('new_sha') and fn not in refused:
                state[fn] = r['new_sha']
        json.dump(state, open(STATE, 'w', encoding='utf-8'), indent=0, sort_keys=True)

        log(f'5 regenerate {len(regen)} answer(s)')
        if regen:
            ids = ','.join(map(str, sorted(regen)))
            (run / 'regen-ids.txt').write_text(ids, encoding='utf-8')
            _, out = run_child(log, run / 'regenerate.txt', 'generate_answers.py', '--dsn', DSN[0], '--ids', ids)
            m = re.search(r'generated (\d+) \| refused \(not in section\) (\d+) \| failed (\d+) \| skipped (\d+)', out)
            R['regen'] = dict(zip(('generated', 'refused', 'failed', 'skipped'), map(int, m.groups()))) if m else {}
            cur.execute("select id from answers where id = any(%s) and generated_at >= %s", (sorted(regen), started))
            R['regen']['rewritten_ids'] = sorted(r[0] for r in cur.fetchall())
            R['regen']['not_rewritten_ids'] = sorted(regen - set(R['regen']['rewritten_ids']))
        log(f'  {R["regen"]}' if regen else '  nothing to regenerate')

        log('6 safety fixes')
        R['safety'], restored = safety_check(log, cur, label)
        conn.commit()

        log('6b patient layer')
        patient_layer(log, run, R, today)

        log('7 flag for pharmacist re-review')
        changed_ids = regen | set(restored)
        n1 = flag(cur, changed_ids, f'leaflet updated {today}')
        # every answer still pointing at a withdrawn leaflet (incl. a sibling
        # slot the generator could not refill)
        cur.execute("""select a.id from answers a join cmi_documents d on d.source_url=a.source_url
                       where d.withdrawn_at is not null and a.generated_by is not null
                         and a.generated_by <> 'raw-section'
                         and (a.is_stale is not true or a.stale_reason is null)
                         and not exists (select 1 from cmi_documents d2
                                         where d2.source_url = a.source_url and d2.withdrawn_at is null)""")
        newly = {r[0] for r in cur.fetchall()} | (stale_withdrawn - changed_ids)
        n2 = flag(cur, newly, f'leaflet withdrawn by Medsafe {today}')
        conn.commit()
        R['flag_updated'] = sorted(changed_ids)
        R['flag_withdrawn'] = sorted(newly)
        log(f'  {n1} answer(s) flagged "leaflet updated", {n2} flagged "leaflet withdrawn"')

        log('8 validate')
        vcode, vout = run_child(log, run / 'validate.txt', 'validate_corpus.py', '--dsn', DSN[0],
                                '--xlsx', XLSX, '--index', INDEX_JSON, '--overrides', 'identity_overrides.json',
                                '--raw-json', RAW_JSON, '--generated', ok=(0, 1))
        R['validate'] = parse_validate(vout)
        if vcode == 1:
            log('  CANARY FAILURE - rolling this run back')
            rollback(log, conn, run, label, touched_docs)
            v2, out2 = run_child(log, run / 'validate-after-rollback.txt', 'validate_corpus.py', '--dsn', DSN[0],
                                 '--xlsx', XLSX, '--index', INDEX_JSON, '--overrides', 'identity_overrides.json',
                                 '--raw-json', RAW_JSON, '--generated', ok=(0, 1))
            R['notes'].append('canaries after rollback: ' + ('PASS' if v2 == 0 else 'STILL FAILING - needs a human'))
            R['outcome'] = 'FAIL - canary failure, run rolled back'
            code = 1
        else:
            R['outcome'] = 'PASS'
            code = 0
            # Change alerts for the app, only for a run that stands. A failure
            # here is reported; it does not undo the refresh.
            log('9 change alerts')
            try:
                import change_alerts
                changed_files = [t['file'] for t in res['text_changed'] if t['file'] not in refused]
                n = change_alerts.record(cur, today, changed_files, removed)
                conn.commit()
                R['notes'].append(f'change alerts: {n}')
                log(f'  {n}')
            except Exception as e:
                conn.rollback()
                R['notes'].append(f'change alerts FAILED - {type(e).__name__}: {mask(str(e))}')
                log(f'  FAILED - {mask(str(e))}')
    except GateTripped as e:
        R['outcome'] = f'GATE - not applied: {e}'
        code = 2
    except Infra as e:
        R['outcome'] = f'ERROR - {e}'
        code = 3
    except Exception as e:
        R['outcome'] = f'ERROR - {type(e).__name__}: {mask(str(e))}'
        (run / 'traceback.txt').write_text(mask(traceback.format_exc()), encoding='utf-8')
        code = 3
        # Something broke after changes began: put everything back.
        if conn is not None and (run / 'backup' / 'db-state.json').exists() and touched_docs:
            try:
                conn.rollback()
                rollback(log, conn, run, label, touched_docs)
                R['notes'].append('crashed after applying - rolled back')
            except Exception as e2:
                R['notes'].append(f'ROLLBACK FAILED ({type(e2).__name__}) - restore from {run}/backup by hand')
    finally:
        log(f'== {R["outcome"]} ==')
        write_report(R, run, started)
        if conn is not None:
            conn.close()
        keep_awake(False)
        lock.unlink(missing_ok=True)
    return code


def parse_validate(out):
    counts = {}
    tail = out.split('=' * 62)[-1]
    for line in tail.splitlines():
        m = re.match(r'\s{2}(\S.*?)\s+(\d+)\s*$', line)
        if m:
            counts[m.group(1).strip()] = int(m.group(2))
    return counts


def write_report(R, run, started):
    mins = (dt.datetime.now(dt.timezone.utc) - started).total_seconds() / 60
    L = [f'Pill-AI Medsafe leaflet refresh - {R["date"]}',
         f'Result: {R["outcome"]}',
         f'Run folder: {R["run_dir"]}   ({mins:.0f} min)',
         f'Answer snapshot: {R["label"]}', '',
         'Counts']
    L += [f'  fetched            {R["fetch"]}',
          f'  text changed       {len(R["changed"])}',
          f'  bytes only         {R["byte_only"]}',
          f'  parse refused      {len(R["refused"])}  (stored text kept; retried weekly)',
          f'  withdrawn          {len(R["withdrawn"])}',
          f'  moved link         {len(R["moved"])}']
    if R['regen']:
        g = R['regen']
        L.append(f'  regenerated        {g.get("generated", 0)} (model refused {g.get("refused", 0)}, '
                 f'failed {g.get("failed", 0)}, skipped {g.get("skipped", 0)})')
    L.append(f'  flagged: leaflet updated   {len(R["flag_updated"])}')
    L.append(f'  flagged: leaflet withdrawn {len(R["flag_withdrawn"])}')
    if R.get('patient'):
        L += ['', 'Patient layer (failures here do not roll back the core run)'] + \
             [f'  {k:<22} {v}' for k, v in R['patient'].items()]
    if R['validate']:
        L += ['', 'Validation'] + [f'  {k:<22} {v}' for k, v in R['validate'].items()]
    if R['safety']:
        L += ['', 'Hand safety fixes'] + [f'  {aid} {lab}: {res}' for aid, lab, res in R['safety']]
    for title, items in (('Leaflets with changed text', R['changed']), ('Withdrawn leaflets', R['withdrawn']),
                         ('Parse refused', R['refused']), ('Moved links followed', R['moved'])):
        if items:
            L += ['', title] + [f'  {x}' for x in items]
    if R['changed']:
        try:
            import psycopg as _p
            with _p.connect(DSN[0]) as c:
                cur = c.cursor()
                cur.execute("""select distinct m.generic_name from cmi_documents d join medicines m on m.id=d.medicine_id
                               where d.source_filename = any(%s) order by 1""", (R['changed'],))
                L += ['', 'Changed medicines'] + [f'  {r[0]}' for r in cur.fetchall()]
        except Exception:
            pass
    if R['flag_updated']:
        L += ['', 'Answer ids flagged (leaflet updated):', '  ' + ', '.join(map(str, R['flag_updated']))]
    if R['flag_withdrawn']:
        L += ['', 'Answer ids flagged (leaflet withdrawn):', '  ' + ', '.join(map(str, R['flag_withdrawn']))]
    if R['regen'].get('not_rewritten_ids'):
        L += ['', 'Source changed but answer NOT rewritten (old text kept, flagged):',
              '  ' + ', '.join(map(str, R['regen']['not_rewritten_ids']))]
    if R['notes']:
        L += ['', 'Notes'] + [f'  {n}' for n in R['notes']]
    L += ['', 'Nothing was marked reviewed. Flagged answers stop serving (RLS serves only '
              'reviewed, non-stale answers) until a pharmacist re-reviews them.']
    text = mask('\n'.join(L) + '\n')
    name = f'refresh-{R["date"]}' + run.name[len(R['date']):] + '.txt'
    (REPORTS / name).write_text(text, encoding='utf-8')
    (run / 'report.txt').write_text(text, encoding='utf-8')
    status = R['outcome'].split(' ')[0]
    line = (f'{dt.datetime.now():%Y-%m-%d %H:%M} {status:<5} changed={len(R["changed"])} '
            f'withdrawn={len(R["withdrawn"])} refused={len(R["refused"])} '
            f'regenerated={R["regen"].get("generated", 0)} flagged={len(R["flag_updated"]) + len(R["flag_withdrawn"])} '
            f'canaries={"fail" if R["validate"].get("canary failures") else ("pass" if R["validate"] else "n/a")} '
            f'| {R["outcome"]}')
    with open(REPORTS / 'history.log', 'a', encoding='utf-8') as f:
        f.write(mask(line) + '\n')


if __name__ == '__main__':
    sys.exit(main())
