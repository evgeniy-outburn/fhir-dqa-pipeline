param(
    [string]$PatientFile,
    [switch]$Strict
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path (
    Join-Path $PSScriptRoot "../.."
)

$ExitCode = 1

Push-Location $ProjectRoot

try {
    $DockerArgs = @(
        "compose"
        "exec"
        "-T"
        "airflow-scheduler"
        "python"
        "/opt/airflow/project/tests/integration/smoke_transform_validate.py"
    )

    if ($PatientFile) {
        $DockerArgs += @(
            "--patient-file"
            $PatientFile
        )
    }

    if ($Strict) {
        $DockerArgs += "--strict"
    }

    Write-Host "Running integration smoke test..." `
        -ForegroundColor Cyan

    & docker @DockerArgs

    $ExitCode = $LASTEXITCODE

    switch ($ExitCode) {
        0 {
            Write-Host "Integration test completed successfully." `
                -ForegroundColor Green
        }
        2 {
            Write-Host "FHIR conformance validation failed." `
                -ForegroundColor Yellow
        }
        default {
            Write-Host "Integration test failed." `
                -ForegroundColor Red
        }
    }
}
finally {
    Pop-Location
}

exit $ExitCode