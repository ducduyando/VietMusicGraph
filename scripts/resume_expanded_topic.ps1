param(
    [Parameter(Mandatory)][string]$SourceRoot,
    [string]$Python = '.venv/Scripts/python.exe',
    [int[]]$WaitForProcess = @(),
    [ValidateRange(1, 100)][int]$Batches = 4
)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
foreach ($idToWait in $WaitForProcess) {
    $running = Get-Process -Id $idToWait -ErrorAction SilentlyContinue
    if ($running) { $running.WaitForExit() }
}
$localSource = Join-Path (Get-Location).Path 'src/vietmusicgraph/configs/graph_schema.yaml'
if (Test-Path -LiteralPath $localSource) { $env:PYTHONPATH = (Resolve-Path src).Path }
for ($batch = 0; $batch -lt $Batches; $batch++) {
    & $Python -m vietmusicgraph.cli career-relations --source-root $SourceRoot --output results/career-relations-expanded --infer-budget 96
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
