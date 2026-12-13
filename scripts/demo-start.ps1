# Starts TruthLens for a demo WITHOUT Maven, using the already-compiled backend and the libraries in ~/.m2.
#   powershell -ExecutionPolicy Bypass -File scripts\demo-start.ps1
# Two windows open (AI service and backend). Close them, or run scripts\dev-stop.ps1, when finished.
# After changing Java code, rebuild with Maven first (scripts\dev-start.ps1).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

Get-Content (Join-Path $root ".env") | Where-Object { $_ -match '^\s*[A-Za-z_][A-Za-z0-9_]*=' } | ForEach-Object {
    $k, $v = $_ -split '=', 2
    [Environment]::SetEnvironmentVariable($k.Trim(), $v.Trim(), "Process")
}

$backend = Join-Path $root "backend-java"
$repo = Join-Path $env:USERPROFILE ".m2\repository"
$jars = foreach ($line in Get-Content (Join-Path $backend "target\deps.txt")) {
    if ($line -match '^\s+([^:\s]+):([^:]+):jar:(?:([^:]+):)?([^:]+):(compile|runtime)') {
        $g, $a, $c, $v = $Matches[1], $Matches[2], $Matches[3], $Matches[4]
        $name = if ($c) { "$a-$v-$c.jar" } else { "$a-$v.jar" }
        $path = Join-Path $repo (($g -replace '\.', '\') + "\$a\$v\$name")
        if (-not (Test-Path $path)) { throw "Missing library: $path" }
        $path
    }
}
$env:CLASSPATH = (@(Join-Path $backend "target\classes") + $jars) -join ';'

$venvPy = Join-Path $root "ai-service\.venv\Scripts\python.exe"
Start-Process -WorkingDirectory (Join-Path $root "ai-service") -FilePath $venvPy -ArgumentList "-m", "uvicorn", "app.main:app", "--port", "8000"
Start-Process -WorkingDirectory $backend -FilePath "java" -ArgumentList "com.truthlens.TruthLensApplication"

$port = if ($env:BACKEND_PORT) { $env:BACKEND_PORT } else { "8080" }
Write-Host "Starting TruthLens... allow about a minute."
Write-Host "Check: http://localhost:$port/api/v1/health"
