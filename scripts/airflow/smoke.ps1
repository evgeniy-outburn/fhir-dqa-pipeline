. (Join-Path (Split-Path -Parent $PSScriptRoot) 'common.ps1')
Invoke-Compose exec airflow-scheduler airflow dags unpause phase01_smoke
Invoke-Compose exec airflow-scheduler airflow dags trigger phase01_smoke
