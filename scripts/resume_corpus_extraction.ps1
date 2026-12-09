param([ValidateRange(1, 500)][int]$BatchSize = 96)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$cli = '.venv/Scripts/vietmusicgraph.exe'
$runId = 'corpus-enrichment-final'
$state = "data/runs/$runId/task_status.json"
$predictions = "results/$runId/extraction_validated/model_corpus_predictions"
$resume = @()
if (Test-Path $state) { $resume = @('--resume') }
$stalled = 0
while ($true) {
    $before = @(Get-ChildItem $predictions -File -Filter '*.json' -ErrorAction SilentlyContinue).Count
    & $cli research run --config configs/corpus_experiments.yaml --run-id $runId --task model_extraction --inference-budget $BatchSize @resume
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $resume = @('--resume')
    $task = (Get-Content $state -Raw | ConvertFrom-Json).model_extraction
    if ($task.status -eq 'PASS') { break }
    if ($task.status -ne 'PARTIAL') { throw "Extraction stopped at $($task.status): $($task.reason)" }
    if ($task.metrics.model_windows_remaining -le $task.metrics.model_terminal_transport_failures) { break }
    $after = @(Get-ChildItem $predictions -File -Filter '*.json' -ErrorAction SilentlyContinue).Count
    if ($after -le $before) { $stalled++ } else { $stalled = 0 }
    if ($stalled -ge 3) { throw 'Extraction made no checkpoint progress across three batches.' }
}
if ($task.status -eq 'PASS') {
    & $cli research run --config configs/corpus_experiments.yaml --run-id $runId --task graph_enrichment --task network_g2 --task network_projection_sensitivity --task enrichment_path_challenge --resume
}
exit $LASTEXITCODE
