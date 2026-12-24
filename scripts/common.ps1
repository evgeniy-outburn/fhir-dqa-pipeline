$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
function Invoke-Compose {
    & docker compose --project-directory $ProjectRoot --env-file (Join-Path $ProjectRoot '.env') -f (Join-Path $ProjectRoot 'docker-compose.yaml') -f (Join-Path $ProjectRoot 'docker-compose.phase02.yaml') @args
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose failed (exit $LASTEXITCODE)" }
}
