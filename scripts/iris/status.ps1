
. (Join-Path $PSScriptRoot '../common.ps1')

Write-Host "IRIS container status" -ForegroundColor Cyan

Invoke-Compose ps -a iris-volume-init iris

Write-Host "`nIRIS instance status" -ForegroundColor Cyan

Invoke-Compose exec -T iris iris list

Write-Host "`nFHIR initialization log" -ForegroundColor Cyan

Invoke-Compose exec -T iris cat /tmp/fhir-init.log
