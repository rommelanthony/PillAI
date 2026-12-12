#!/usr/bin/env bash
# run_pipeline.sh — the whole corpus build, in order, with the gates in place.
#
#   ./run_pipeline.sh "postgresql://user:pass@host/db"
#
# Order matters. Identity is established before anything is loaded, validation
# runs before any money is spent on generation, and mutate_test runs before you
# are allowed to believe the validation.

set -euo pipefail
DSN="${1:?usage: run_pipeline.sh <postgres-dsn>}"
XLSX="${XLSX:-medsafe_CMI_combined.xlsx}"
CMI_DIR="${CMI_DIR:-../CMI}"

echo "── 0. Medsafe index (ground truth) ──────────────────────────────"
# Save https://www.medsafe.govt.nz/consumers/cmi/cmiindex.htm first (Ctrl+S,
# HTML only). Re-save it whenever Medsafe publishes new leaflets.
python3 medsafe_index.py --html cmiindex.htm --out medsafe_index.json \
    --corpus cmi_sections.jsonl

echo "── 1. PDF metadata (third corroborator) ─────────────────────────"
python3 pdf_metadata.py --dir "$CMI_DIR" --out pdf_meta.json || \
    echo "  (skipped — PDFs not present here)"

echo "── 2. Identity map ──────────────────────────────────────────────"
python3 extract_identity.py --xlsx "$XLSX" --seed medlist.json \
    --index medsafe_index.json --pdfmeta pdf_meta.json \
    --out medlist_enriched.json

echo "── 3. Load ──────────────────────────────────────────────────────"
python3 load_corpus.py --dsn "$DSN" --sections cmi_sections.jsonl \
    --medlist medlist_enriched.json --index medsafe_index.json \
    --reset --seed-draft-answers

echo "── 3b. Dose form ────────────────────────────────────────────────"
# Keys `answers` by (medicine, intent, lang, form) and reports which medicines
# the app must ask about before it may show a dose.
python3 formulation.py --dsn "$DSN" --index medsafe_index.json

echo "── 4. Cross-document voting ─────────────────────────────────────"
python3 cluster_identity.py --dsn "$DSN" --xlsx "$XLSX" --out cluster_votes.json

echo "── 5. Risk tiers ────────────────────────────────────────────────"
python3 risk_tiers.py --dsn "$DSN"

echo "── 6. Validate (GATE — exits 1 on a canary failure) ─────────────"
python3 validate_corpus.py --dsn "$DSN" --xlsx "$XLSX" \
    --index medsafe_index.json --record

echo "── 7. Test the tests (GATE — exits 1 on a blind spot) ───────────"
python3 mutate_test.py --dsn "$DSN" --xlsx "$XLSX" --index medsafe_index.json --n 5

echo
echo "Both gates passed. Generation is now allowed to run:"
echo "  python3 generate_answers.py --dsn \"\$DSN\" --limit 20   # pilot first"
echo
echo "Optional, needs OPENAI_API_KEY — judge the review queue:"
echo "  python3 judge_identity.py --dsn \"\$DSN\" --queue uncorroborated --limit 50"
