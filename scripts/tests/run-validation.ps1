
param(
    [Parameter(Mandatory = $true)]
    [string]$RunKey,

    [ValidateSet("off", "report", "strict")]
    [string]$Mode
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path (
    Join-Path $PSScriptRoot "../.."
)

$ExitCode = 1

Push-Location $ProjectRoot

try {
    $DockerArgs = @(
        "compose",
        "exec",
        "-T",
        "airflow-scheduler",
        "python",
        "/opt/airflow/project/tests/integration/run_validation.py",
        "--run-key",
        $RunKey
    )

    if ($Mode) {
        $DockerArgs += @("--mode", $Mode)
    }

    Write-Host "Running batch FHIR validation..." `
        -ForegroundColor Cyan

    Write-Host "Run key: $RunKey"

    & docker @DockerArgs

    $ExitCode = $LASTEXITCODE

    if ($ExitCode -eq 0) {
        Write-Host "Validation completed. Review manifest." `
            -ForegroundColor Green
    }
    else {
        Write-Host "Validation execution failed." `
            -ForegroundColor Red
    }
}
finally {
    Pop-Location
}

exit $ExitCode
