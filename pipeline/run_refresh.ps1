# run_refresh.ps1 - what the "PillAI Medsafe refresh" scheduled task runs.
# Secrets come from the Windows user environment (PILLAI_DB_PASSWORD,
# OPENAI_API_KEY); refresh_scheduled.py reads them itself and never logs them.
# Exit code 3 (network / database / crash) is retried once after an hour;
# a gate (2) or a canary rollback (1) is not, because a retry would do the same.
Set-Location $PSScriptRoot
$py = 'C:\Users\romme\AppData\Local\Programs\Python\Python312\python.exe'
$log = Join-Path $PSScriptRoot 'refresh-reports\scheduler.log'
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
for ($attempt = 1; $attempt -le 2; $attempt++) {
    Add-Content $log "$(Get-Date -Format 'yyyy-MM-dd HH:mm') attempt $attempt start"
    & $py -u refresh_scheduled.py *> (Join-Path $PSScriptRoot 'refresh-reports\last-run-console.txt')
    $code = $LASTEXITCODE
    Add-Content $log "$(Get-Date -Format 'yyyy-MM-dd HH:mm') attempt $attempt exit $code"
    if ($code -ne 3 -or $attempt -eq 2) { break }
    Start-Sleep -Seconds 3600
}
exit $code

