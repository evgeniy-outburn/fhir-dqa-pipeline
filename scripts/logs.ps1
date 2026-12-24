param([string[]]$Services = @())
. (Join-Path $PSScriptRoot 'common.ps1')
Invoke-Compose logs --tail 100 -f @Services
