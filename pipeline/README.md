# Medicine data pipeline

Python scripts that build Pill-AI's answer database from Medsafe Consumer
Medicine Information (CMI) leaflets and load it into Supabase (project
`tmwdtttwzwjeogtwaiht`). The app never runs these; they run on a PC.

- `run_pipeline.ps1` / `run_pipeline.sh`: full build (parse, identity, generate, validate, load).
- `run_refresh.ps1` -> `refresh_scheduled.py`: scheduled Medsafe refresh (fetch, apply, regenerate).
- `patient_layer/`: patient-facing intents, plain-language rewrite, Healthify links, brand switches.
- `test_*.py`: unit tests (`python -m pytest pipeline`).
- `identity_overrides.json`, `safety_fixes.json`: hand-made decisions the scripts read.

Only code and hand-made inputs live here. Downloaded PDFs, spreadsheets, run
logs, backups and generated JSON stay in `C:\Users\romme\projects\Pill-AI\pipeline`
and are not committed. Database passwords are passed on the command line or
as `PILLAI_DB_PASSWORD`, never stored in these files.
