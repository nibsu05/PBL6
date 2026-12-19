param([int]$WaitPid = 0)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root '.venv\Scripts\python.exe'
$out = Join-Path $root 'data\operational\regional_5seed_2026_12_18'
Set-Location -LiteralPath $root
$env:OPENBLAS_NUM_THREADS = "2"
$env:MKL_NUM_THREADS = "2"
$env:PYTHONIOENCODING = 'utf-8'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
if ($WaitPid -gt 0) {
    Write-Output "Waiting for training process $WaitPid"
    Wait-Process -Id $WaitPid -ErrorAction SilentlyContinue
} elseif (-not (Test-Path "$out\freeze.json")) {
    if (Test-Path "$out\pause.flag") { throw "Paused by pause.flag" }
    & $py -X utf8 -B -u scripts/train_regional_5seed.py
    if ($LASTEXITCODE -ne 0) { throw "Training failed" }
}
if (-not (Test-Path "$out\freeze.json")) {
    if (Test-Path "$out\pause.flag") {
        Write-Output "Training paused after a saved checkpoint. Resume with TIEP_TUC.cmd."
        exit 0
    }
    throw "Training stopped before freeze. Check run.err and pause.flag, then rerun this script without -WaitPid."
}
& $py -X utf8 -B -u scripts/evaluate_regional_5seed.py
if ($LASTEXITCODE -ne 0) { throw "Evaluation failed" }
Write-Output "Scored and verified."
