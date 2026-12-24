param([switch]$ConfirmReset)
. (Join-Path (Split-Path -Parent $PSScriptRoot) 'common.ps1')
if (!$ConfirmReset) { throw 'Pass -ConfirmReset to delete the Airflow metadata database.' }
Invoke-Compose down --volumes
