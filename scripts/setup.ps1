param([string]$Python = "python")
$ErrorActionPreference = "Stop"
Push-Location (Join-Path $PSScriptRoot "..")
try {
    if (-not (Test-Path ".venv/Scripts/python.exe")) {
        & $Python -m venv .venv
        if ($LASTEXITCODE) { throw "No se pudo crear el entorno de Python." }
    }
    $RaizPython = (Resolve-Path ".venv/Scripts/python.exe").Path
    & $RaizPython -m pip install -r backend/requirements-dev.txt
    if ($LASTEXITCODE) { throw "Falló la instalación de Python." }
    Push-Location backend
    try {
        foreach ($RaizStep in @("init-env", "migrate", "seed")) {
            if ($RaizStep -eq "migrate") { & $RaizPython -m alembic upgrade head }
            else { & $RaizPython -m app.cli $RaizStep }
            if ($LASTEXITCODE) { throw "Falló el paso $RaizStep." }
        }
    } finally { Pop-Location }
    Push-Location frontend
    try {
        npm.cmd ci
        if ($LASTEXITCODE) { throw "Falló la instalación de npm." }
    } finally { Pop-Location }
} finally { Pop-Location }

