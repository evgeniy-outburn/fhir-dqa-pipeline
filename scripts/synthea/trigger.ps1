
param(
    [ValidateRange(1, 1000)]
    [int]$Population = 10,

    [ValidateRange(0, 2147483647)]
    [int]$Seed = 42,

    [string]$ReferenceDate = '2025-01-01',

    [ValidateSet("default", "off", "report", "strict")]
    [string]$ValidationMode = "default"
)

. (Join-Path $PSScriptRoot '../common.ps1')

$conf = @{
    population      = $Population
    seed            = $Seed
    reference_date  = $ReferenceDate
    validation_mode = $ValidationMode
} | ConvertTo-Json -Compress

$b64 = [Convert]::ToBase64String(
    [Text.Encoding]::UTF8.GetBytes($conf)
)

Write-Host "Triggering FHIR data pipeline..." -ForegroundColor Cyan
Write-Host "Population:      $Population"
Write-Host "Seed:            $Seed"
Write-Host "Reference date:  $ReferenceDate"
Write-Host "Validation mode: $ValidationMode"

Invoke-Compose exec -T airflow-scheduler `
    python `
    /opt/airflow/project/src/fhir_dqa_pipeline/tasks/trigger_synthea.py `
    $b64
