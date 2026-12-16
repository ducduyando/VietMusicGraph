param([int]$Port = 8000, [switch]$SkipBuild, [switch]$NoModel, [string]$ExpandedAtlas)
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
    $previousAtlas = $env:VMG_APP_EXPANDED_ATLAS
    try {
        if ($NoModel) { $env:VMG_APP_MODEL = '' }
        elseif (-not $env:VMG_APP_MODEL) { $env:VMG_APP_MODEL = 'auto' }
        if ($ExpandedAtlas) { $env:VMG_APP_EXPANDED_ATLAS = (Resolve-Path -LiteralPath $ExpandedAtlas).Path }
        $uvicornArgs = @('app.backend.main:app', '--host', '127.0.0.1', '--port', $Port)
        if ($env:VMG_APP_EXPANDED_ATLAS) { $uvicornArgs += @('--no-access-log', '--no-proxy-headers') }
        & $vmgPython -m uvicorn @uvicornArgs
    } finally {
        $env:VMG_APP_MODEL = $previousModel
        $env:VMG_APP_EXPANDED_ATLAS = $previousAtlas
    }
    if ($LASTEXITCODE -ne 0) { throw 'Uvicorn failed.' }
} finally {
    Pop-Location
}
