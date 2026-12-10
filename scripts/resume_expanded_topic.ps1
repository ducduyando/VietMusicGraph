param(
    [Parameter(Mandatory)][string]$SourceRoot,
    [string]$Python = '.venv/Scripts/python.exe',
    [int[]]$WaitForProcess = @(),
    [ValidateRange(0, 100)][int]$Batches = 4,
    [ValidateRange(1, 500)][int]$WindowsPerBatch = 96,
    [string]$IntegratedOutput = 'results/career-relations-credit-enrichment',
    [string]$GeneralExtraction
)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
foreach ($idToWait in $WaitForProcess) {
    $running = Get-Process -Id $idToWait -ErrorAction SilentlyContinue
    if ($running) { $running.WaitForExit() }
}
$localSource = Join-Path (Get-Location).Path 'src/vietmusicgraph/configs/graph_schema.yaml'
if (Test-Path -LiteralPath $localSource) { $env:PYTHONPATH = (Resolve-Path src).Path }
$prepared = 'results/career-relations-expanded-history'
$previous = 'results/career-relations-expanded'
if (-not (Test-Path -LiteralPath "$prepared/snapshots/G2/manifest.json")) {
    throw "Missing the frozen topic snapshot at $prepared"
}
$general = @()
if ($GeneralExtraction) {
    $general = @('--general-extraction', $GeneralExtraction)
}
if (Test-Path -LiteralPath "$IntegratedOutput/snapshots/G2/manifest.json") {
    throw "The integrated output already exists. Supply a new run directory."
}
$transfer = @()
if (Test-Path -LiteralPath "$previous/topic_inference/identity.json") {
    $transfer = @('--previous-inference', $previous)
}
for ($batch = 0; $batch -lt $Batches; $batch++) {
    & $Python -m vietmusicgraph.cli career-relations --source-root $SourceRoot --output $prepared --infer-budget $WindowsPerBatch @transfer
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
$inference = Get-Content "$prepared/topic_inference/summary.json" -Encoding UTF8 -Raw | ConvertFrom-Json
if ($inference.attempted_windows -lt 384) {
    throw 'The initial 384 topic windows are incomplete.'
}
& $Python -m vietmusicgraph.cli career-relations --source-root $SourceRoot --output $IntegratedOutput --integrate-from $prepared --supplement results/career-source-expansion @general
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $Python -m vietmusicgraph.cli career-relations --source-root $SourceRoot --output $IntegratedOutput --evaluate
exit $LASTEXITCODE
