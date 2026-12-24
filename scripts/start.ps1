. (Join-Path $PSScriptRoot 'common.ps1')
Invoke-Compose up -d --build --wait --wait-timeout 600
