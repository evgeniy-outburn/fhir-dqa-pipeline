
. (Join-Path $PSScriptRoot '../common.ps1')

Write-Host "Initializing IRIS FHIR repository..." `
    -ForegroundColor Cyan

Invoke-Compose config --quiet

Invoke-Compose up -d --wait --wait-timeout 900 iris

Invoke-Compose ps -a iris-volume-init iris

Write-Host "IRIS initialization completed." `
    -ForegroundColor Green
