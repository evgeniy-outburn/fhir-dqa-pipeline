param(
    [switch]$Build
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path (
    Join-Path $PSScriptRoot "../.."
)

Push-Location $ProjectRoot

try {
    if ($Build) {
        Write-Host "Building FUME deployment image..." `
            -ForegroundColor Cyan

        docker compose build fume-init

        if ($LASTEXITCODE -ne 0) {
            throw "FUME deployment image build failed."
        }
    }

    Write-Host "Deploying FUME mappings..." `
        -ForegroundColor Cyan

    docker compose run --rm --no-deps fume-init

    if ($LASTEXITCODE -ne 0) {
        throw "FUME mapping deployment failed."
    }

    Write-Host "FUME mappings deployed and verified." `
        -ForegroundColor Green
}
finally {
    Pop-Location
}