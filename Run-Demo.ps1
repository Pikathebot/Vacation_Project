param(
    [ValidateRange(1024, 65535)][int]$Port = 8765,
    [switch]$Reseed
)

$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        throw 'Create .venv and install requirements.txt first. See README.md.'
    }
    $seedAction = if ($Reseed) { '--seed' } else { '--seed-if-needed' }
    & $python -m airfare.cli $seedAction
    if ($LASTEXITCODE -ne 0) { throw 'Fixture collection failed. Check Chromium setup and collector output.' }
    Write-Host "APIx demo at http://127.0.0.1:$Port/"
    & $python -m uvicorn airfare.web:app --host 127.0.0.1 --port $Port
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
