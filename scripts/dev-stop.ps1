# Stops the TruthLens AI service and Java backend started by dev-start.ps1 (or by hand). Run from the repo root:
#   powershell -ExecutionPolicy Bypass -File scripts\dev-stop.ps1
# Only processes that are listening on the TruthLens ports, or are this project's uvicorn / spring-boot runs, are stopped.
$ErrorActionPreference = "SilentlyContinue"

$envFile = Join-Path (Split-Path -Parent $PSScriptRoot) ".env"
$backendPort = if ($env:BACKEND_PORT) { $env:BACKEND_PORT } else { "8080" }
if (-not $env:BACKEND_PORT -and (Test-Path $envFile)) {
    $line = Get-Content $envFile | Where-Object { $_ -match '^\s*BACKEND_PORT=' } | Select-Object -First 1
    if ($line) { $backendPort = ($line -split '=', 2)[1].Trim() }
}

$stopped = 0
foreach ($port in @($backendPort, "8000")) {
    Get-NetTCPConnection -LocalPort $port -State Listen | ForEach-Object {
        Stop-Process -Id $_.OwningProcess -Force
        Write-Host "Stopped process $($_.OwningProcess) listening on port $port"
        $stopped++
    }
}
# uvicorn started through the venv launcher leaves a parent process behind; stop it too.
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match "uvicorn app\.main:app" } | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force
    Write-Host "Stopped AI service process $($_.ProcessId)"
    $stopped++
}
if ($stopped -eq 0) { Write-Host "Nothing was running." } else { Write-Host "Done." }
