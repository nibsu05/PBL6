param([int]$WaitForTraining = 0)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '2'
$py = '.venv\Scripts\python.exe'
$out = 'data\operational\m5_vrain_2026_12_19'
if ($WaitForTraining -and (Get-Process -Id $WaitForTraining -ErrorAction SilentlyContinue)) {
    Wait-Process -Id $WaitForTraining
}
if (-not (Test-Path -LiteralPath "$out\frozen.json")) {
    throw 'Training incomplete. This command only evaluates the full 40-model ensemble.'
}
& $py -B -X utf8 -u scripts/evaluate_m5_vrain.py
if ($LASTEXITCODE -ne 0) { throw 'M5-Vrain evaluation failed.' }
& $py -B -X utf8 -m unittest tests.test_m5_vrain tests.test_station_nowcast_live
if ($LASTEXITCODE -ne 0) { throw 'Hourly forecast tests failed.' }
Write-Output 'Evaluation and tests completed. No public forecast or deployment setting was changed.'
