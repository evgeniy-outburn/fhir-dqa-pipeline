param(
    [Parameter(Mandatory = $true)]
    [string]$RunKey
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path (
    Join-Path $PSScriptRoot "../.."
)

$ExitCode = 1

Push-Location $ProjectRoot

try {
    Write-Host "Running batch transformation..." `
        -ForegroundColor Cyan

    Write-Host "Run key: $RunKey"

    docker compose exec -T airflow-scheduler `
        python `
        /opt/airflow/project/tests/integration/run_transformation.py `
        --run-key $RunKey

    $ExitCode = $LASTEXITCODE

    if ($ExitCode -eq 0) {
        Write-Host "Transformation completed. Review manifest." `
            -ForegroundColor Green
    }
    else {
        Write-Host "Transformation failed." `
            -ForegroundColor Red
    }
}
finally {
    Pop-Location
}

exit $ExitCode