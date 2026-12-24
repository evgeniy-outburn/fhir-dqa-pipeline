param([ValidateRange(1,1000)][int]$Population=10, [ValidateRange(0,2147483647)][int]$Seed=42, [string]$ReferenceDate='2025-01-01')
. (Join-Path $PSScriptRoot '../common.ps1')
$conf = @{population=$Population;seed=$Seed;reference_date=$ReferenceDate} | ConvertTo-Json -Compress
$b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($conf))
Invoke-Compose exec -T airflow-scheduler python /opt/airflow/project/src/fhir_dqa_pipeline/tasks/trigger_synthea.py $b64
