<#
run_pipeline.ps1 - the whole corpus build, in order, with the gates in place.

PowerShell version of run_pipeline.sh, because Windows will not run a .sh.

    cd ~\projects\Pill-AI\pipeline
    .\run_pipeline.ps1 -Dsn "postgresql://postgres:YOURPASSWORD@db.tmwdtttwzwjeogtwaiht.supabase.co:5432/postgres"

ASCII ONLY in this file, deliberately. Windows PowerShell 5.1 reads .ps1 as
ANSI unless the file has a UTF-8 BOM, so box-drawing characters and em dashes
turn into mojibake and break the parser before a single line runs.

If your password contains @ : / ? # or %, percent-encode it - the DSN is a URL.
@ becomes %40, # becomes %23, / becomes %2F. Easiest is to reset the password
to something alphanumeric.

First run only, install the dependencies:

    pip install "psycopg[binary]" pandas openpyxl pymupdf

Order matters. Identity is established before anything is loaded, validation
runs before any money is spent on generation, and mutate_test runs before you
are allowed to believe the validation.
#>

param(
    # Preferred: give the password on its own and let the script build the DSN.
    # A Supabase password can contain @ + ! # / ? %, all of which mean something
    # inside a URL. Hand-assembling the DSN splits it at the first @ and the
    # password ends up in an error message as part of a bogus hostname.
    [string]$Password,
    [string]$ProjectRef = "tmwdtttwzwjeogtwaiht",
    [string]$Region = "ap-southeast-2",
    # aws-0 is the pool this project is actually on. Pointing at aws-1 gives
    # "FATAL: (ENOTFOUND) tenant/user postgres.<ref> not found", which reads
    # like an auth failure and is not one - the host resolves, it just holds
    # a different set of tenants.
    [ValidateSet("aws-0", "aws-1")][string]$PoolerPrefix = "aws-0",

    # Escape hatch: pass a complete DSN yourself.
    [string]$Dsn,
    [string]$Xlsx = "medsafe_CMI_combined.xlsx",
    [string]$CmiDir = "$HOME\OneDrive\Documents\Projects\Pill-AI\CMI\medsafe_CMI_pdfs",
    [switch]$SkipSlow,         # skip clustering + mutation testing (the long ones)
    [switch]$SkipPrep          # skip steps 0-2 (index, PDF metadata, identity map);
                               # they do not touch the database, so there is no
                               # reason to redo them while fixing a connection
)

$ErrorActionPreference = "Stop"

if (-not $Dsn) {
    if (-not $Password) {
        Write-Host "Give me either -Password or -Dsn." -ForegroundColor Red
        Write-Host '  .\run_pipeline.ps1 -Password "yourpassword"'
        exit 1
    }
    # Percent-encode every character that is not URL-safe, so @ + ! # / ? %
    # in a password can never be mistaken for URL structure.
    Add-Type -AssemblyName System.Web -ErrorAction SilentlyContinue
    $enc = [System.Uri]::EscapeDataString($Password)
    $Dsn = "postgresql://postgres.$ProjectRef" + ":" + $enc +
           "@$PoolerPrefix-$Region.pooler.supabase.com:5432/postgres"
    Write-Host "Using session pooler: $PoolerPrefix-$Region.pooler.supabase.com:5432 as postgres.$ProjectRef" -ForegroundColor DarkGray
}

function Step($n, $text) {
    Write-Host ""
    Write-Host ("== $n $text " + ("=" * [Math]::Max(1, 58 - $text.Length))) -ForegroundColor Cyan
}

function Run($file, $argv) {
    & python $file @argv
    if ($LASTEXITCODE -ne 0) {
        Write-Host ""
        Write-Host "FAILED: $file exited $LASTEXITCODE - stopping here." -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

if ($Dsn -match '<|>') {
    Write-Host "That DSN still has the placeholder in it. Replace <password> with your real one." -ForegroundColor Red
    exit 1
}
if (-not (Test-Path $Xlsx)) {
    Write-Host "Cannot find $Xlsx in this folder. Pass -Xlsx with its full path." -ForegroundColor Red
    exit 1
}

if (-not $SkipPrep) {
Step "0." "Medsafe index (ground truth)"
# Save https://www.medsafe.govt.nz/consumers/cmi/cmiindex.htm first (Ctrl+S,
# HTML only). Re-save it whenever Medsafe publishes new leaflets.
Run "medsafe_index.py" @("--html", "cmiindex.htm", "--out", "medsafe_index.json",
                         "--corpus", "cmi_sections.jsonl")

Step "1." "PDF metadata (third corroborator)"
if (Test-Path $CmiDir) {
    Run "pdf_metadata.py" @("--dir", $CmiDir, "--out", "pdf_meta.json")
} else {
    Write-Host "  (skipped - $CmiDir not found; pass -CmiDir if the PDFs moved)" -ForegroundColor Yellow
}

Step "2." "Identity map"
$idArgs = @("--xlsx", $Xlsx, "--seed", "medlist.json", "--index", "medsafe_index.json",
            "--out", "medlist_enriched.json")
if (Test-Path "pdf_meta.json") { $idArgs += @("--pdfmeta", "pdf_meta.json") }
# Hand-corrected identities, applied last. Without this the seven junk generics
# (Available, Investigate, Vaccine ...) and the five duplicate spellings come
# straight back on every rebuild. The canary set fails loudly if it is dropped.
if (Test-Path "identity_overrides.json") {
    $idArgs += @("--overrides", "identity_overrides.json")
} else {
    Write-Host "  WARNING: identity_overrides.json missing - junk generics will return" -ForegroundColor Yellow
}
Run "extract_identity.py" $idArgs

}   # end SkipPrep

Step "3." "Load"
Run "load_corpus.py" @("--dsn", $Dsn, "--sections", "cmi_sections.jsonl",
                       "--medlist", "medlist_enriched.json", "--index", "medsafe_index.json",
                       "--reset", "--seed-draft-answers")

Step "3b." "Dose form"
Run "formulation.py" @("--dsn", $Dsn, "--index", "medsafe_index.json")

if (-not $SkipSlow) {
    Step "4." "Cross-document voting"
    Run "cluster_identity.py" @("--dsn", $Dsn, "--xlsx", $Xlsx, "--out", "cluster_votes.json")
}

Step "5." "Risk tiers"
Run "risk_tiers.py" @("--dsn", $Dsn)

Step "6." "Validate (GATE - stops on a canary failure)"
Run "validate_corpus.py" @("--dsn", $Dsn, "--xlsx", $Xlsx,
                           "--index", "medsafe_index.json", "--record")

if (-not $SkipSlow) {
    Step "7." "Test the tests (GATE - stops on a blind spot)"
    # About 20 minutes over all ten mutation classes. Use -SkipSlow on re-runs
    # where nothing about the checks themselves has changed.
    Run "mutate_test.py" @("--dsn", $Dsn, "--xlsx", $Xlsx, "--index", "medsafe_index.json",
                           "--n", "3")
}

Write-Host ""
Write-Host "Both gates passed. Generation is now allowed to run:" -ForegroundColor Green
Write-Host '  $env:OPENAI_API_KEY = "sk-proj-..."'
Write-Host '  python generate_answers.py --dsn $dsn --limit 20'
Write-Host ""
Write-Host "Then read those 20 before running the rest:"
Write-Host "  python validate_corpus.py --dsn `$dsn --xlsx $Xlsx --index medsafe_index.json --sample 20"
