param([int]$ExtractionProcessId = 0)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if ($ExtractionProcessId) {
    $active = Get-Process -Id $ExtractionProcessId -ErrorAction SilentlyContinue
    if ($active) { $active.WaitForExit() }
}
$cli = '.venv/Scripts/vietmusicgraph.exe'
$state = Get-Content 'data/runs/corpus-enrichment-final/task_status.json' -Raw | ConvertFrom-Json
if ($state.model_extraction.metrics.model_valid_windows -gt 0) {
    $run = if ($state.model_extraction.status -eq 'PASS') { 'consolidated-corpus' } else { 'consolidated-corpus-partial' }
    $resume = @()
    if (Test-Path "data/runs/$run/task_status.json") { $resume = @('--resume') }
    & $cli research run --config configs/consolidated_enrichment.yaml --run-id $run --task graph_enrichment --task network_g2 --task network_projection_sensitivity --task enrichment_path_challenge @resume
}
$run = 'corpus-graphrag-evaluation'
$resume = @()
if (Test-Path "data/runs/$run/task_status.json") { $resume = @('--resume') }
& $cli research run --config configs/corpus_experiments.yaml --run-id $run --task production_graphrag_benchmark --task graphrag_benchmark @resume
exit $LASTEXITCODE
