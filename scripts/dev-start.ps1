# Starts the AI service and Java backend natively (no Docker). Run from the repo root:
#   powershell -ExecutionPolicy Bypass -File scripts\dev-start.ps1
# Requires: py -3.11, JDK 21+, Maven on PATH (or set $env:MVN to mvn.cmd).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$mvn = if ($env:MVN) { $env:MVN } else { "mvn" }

# Load KEY=VALUE pairs from the repo-root .env (git-ignored) into this process.
$envFile = Join-Path $root ".env"
if (Test-Path $envFile) {
    Get-Content $envFile | Where-Object { $_ -match '^\s*[A-Za-z_][A-Za-z0-9_]*=' } | ForEach-Object {
        $k, $v = $_ -split '=', 2
        [Environment]::SetEnvironmentVariable($k.Trim(), $v.Trim(), "Process")
    }
}

$venvPy = Join-Path $root "ai-service\.venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    py -3.11 -m venv (Join-Path $root "ai-service\.venv")
    & $venvPy -m pip install -r (Join-Path $root "ai-service\requirements.txt")
}

Start-Process -WorkingDirectory (Join-Path $root "ai-service") -FilePath $venvPy `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--port", "8000"
Start-Process -WorkingDirectory (Join-Path $root "backend-java") -FilePath $mvn `
    -ArgumentList "spring-boot:run"

Write-Host "AI service: http://localhost:8000/health"
$port = if ($env:BACKEND_PORT) { $env:BACKEND_PORT } else { "8080" }
Write-Host "Backend:    http://localhost:$port/api/v1/health (allow ~40s: both services load, the model takes longest)"
