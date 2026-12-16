param([int]$Port = 8000, [switch]$SkipBuild, [switch]$NoModel, [switch]$NoRouter, [string]$ExpandedAtlas, [string]$Neo4jReceipt)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $vmgPython = Join-Path (Get-Location) '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $vmgPython)) {
        throw 'Create .venv and install .[app] from the repository root.'
    }
    if (-not $SkipBuild) {
        & npm.cmd --prefix app/frontend ci
        if ($LASTEXITCODE -ne 0) { throw 'npm ci failed.' }
        & npm.cmd --prefix app/frontend run build
        if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
    }
    $previousModel = $env:VMG_APP_MODEL
    $previousRouterModel = $env:VMG_APP_9ROUTER_MODEL
    $previousAtlas = $env:VMG_APP_EXPANDED_ATLAS
    $previousReceipt = $env:VMG_APP_NEO4J_PRIMARY_RECEIPT
    try {
        if ($NoModel) { $env:VMG_APP_MODEL = '' }
        elseif (-not $env:VMG_APP_MODEL) { $env:VMG_APP_MODEL = 'auto' }
        if ($NoRouter) { $env:VMG_APP_9ROUTER_MODEL = '' }
        if ($ExpandedAtlas) { $env:VMG_APP_EXPANDED_ATLAS = (Resolve-Path -LiteralPath $ExpandedAtlas).Path }
        if ($Neo4jReceipt) { $env:VMG_APP_NEO4J_PRIMARY_RECEIPT = (Resolve-Path -LiteralPath $Neo4jReceipt).Path }
        if ($env:VMG_APP_NEO4J_PRIMARY_RECEIPT -and
            (!$env:VMG_APP_EXPANDED_ATLAS -or !$env:NEO4J_USERNAME -or !$env:NEO4J_PASSWORD)) {
            throw 'Neo4j primary requires -ExpandedAtlas and local NEO4J_USERNAME/NEO4J_PASSWORD.'
        }
        $uvicornArgs = @('app.backend.main:app', '--host', '127.0.0.1', '--port', $Port)
        if ($env:VMG_APP_EXPANDED_ATLAS) { $uvicornArgs += @('--no-access-log', '--no-proxy-headers') }
        & $vmgPython -m uvicorn @uvicornArgs
    } finally {
        $env:VMG_APP_MODEL = $previousModel
        $env:VMG_APP_9ROUTER_MODEL = $previousRouterModel
        $env:VMG_APP_EXPANDED_ATLAS = $previousAtlas
        $env:VMG_APP_NEO4J_PRIMARY_RECEIPT = $previousReceipt
    }
    if ($LASTEXITCODE -ne 0) { throw 'Uvicorn failed.' }
} finally {
    Pop-Location
}
