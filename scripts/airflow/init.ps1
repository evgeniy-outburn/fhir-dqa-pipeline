. (Join-Path (Split-Path -Parent $PSScriptRoot) 'common.ps1')
Invoke-Compose up --build airflow-init
