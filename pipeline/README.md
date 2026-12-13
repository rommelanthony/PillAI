# Medicine data pipeline

Python scripts that build Pill-AI's answer database from Medsafe Consumer
Medicine Information (CMI) leaflets and load it into Supabase (project
`tmwdtttwzwjeogtwaiht`). The app never runs these; they run on a PC.

- `run_pipeline.ps1` / `run_pipeline.sh`: full build (parse, identity, generate, validate, load).
- `refresh_scheduled.py`: weekly Medsafe refresh (fetch, gate, apply, regenerate, flag stale, canary rollback).
  Runs on GitHub Actions (`.github/workflows/medsafe-refresh.yml`, Sunday 3 am NZDT).
  `run_refresh.ps1` is the old Task Scheduler wrapper, kept for a manual run on the PC.
- `state_sync.py`: the refresh's working files (workbook, Medsafe index, leaflet hashes,
  history, latest report) live in `public.pipeline_state` so Actions runs can pick them up.
  `python state_sync.py pull` gets them (and the latest report); `push` stores local changes.
- `quiz/gen_quiz.py`: Learn quiz questions, generated offline from leaflet sections, then
  `export` / `import` for pharmacist review. Only approved questions are served.
- Data sheets (13 Dec 2026): medicines with no consumer leaflet get their 3 core answers
  (used for, dose, side effects) from the Medsafe Data Sheet. `datasheet_fetch.py` finds and
  downloads candidates, `parse_datasheet.py` reads the numbered data-sheet layout,
  `datasheet_load.py check|load|finalize` loads them as `source_type = 'datasheet'`.
  A data sheet is never used for a medicine that has a live CMI, never feeds patient
  questions or the quiz, and the app labels every such answer as from the data sheet.
- `patient_layer/`: patient-facing intents, plain-language rewrite, Healthify links, brand switches.
- `test_*.py`: unit tests (`python test_x.py`; set `PYTHONIOENCODING=utf-8` on Windows).
- `requirements.txt`: Python packages.
- `identity_overrides.json`, `safety_fixes.json`: hand-made decisions the scripts read.

Only code and hand-made inputs live here. Downloaded PDFs, spreadsheets, run
logs, backups and generated JSON stay in `C:\Users\romme\projects\Pill-AI\pipeline`
and are not committed. Database passwords are passed on the command line or
as `PILLAI_DB_PASSWORD`, never stored in these files.
