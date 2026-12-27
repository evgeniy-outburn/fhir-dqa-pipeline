# Patient population generation

## 1. Prepare the environment

Run from PowerShell in the existing project directory. FUME and the Israel validator must also be running locally.

```powershell
Set-Location C:\dev\outburn\fhir-dqa-pipeline
docker compose up -d
docker compose ps
```

## 2. Generate a population

Each command triggers `fhir_test_data_pipeline` using the existing `scripts/synthea/trigger.ps1` script. Run one command at a time and wait until the DAG finishes before starting the next population.

### Smoke test: 1 Patient

```powershell
.\scripts\synthea\trigger.ps1 -Population 1 -Seed 42 -ReferenceDate '2025-01-01'
```

### Small population: 10 Patients

```powershell
.\scripts\synthea\trigger.ps1 -Population 10 -Seed 101 -ReferenceDate '2025-01-01'
```

### Development population: 100 Patients

```powershell
.\scripts\synthea\trigger.ps1 -Population 100 -Seed 102 -ReferenceDate '2025-01-01'
```

### Medium population: 500 Patients

```powershell
.\scripts\synthea\trigger.ps1 -Population 500 -Seed 103 -ReferenceDate '2025-01-01'
```

### Large population: 1,000 Patients

```powershell
.\scripts\synthea\trigger.ps1 -Population 1000 -Seed 104 -ReferenceDate '2025-01-01'
```

The configured population range is 1–1,000 per DAG run. The requested Synthea population is not a guarantee of the number of distinct Patients loaded into IRIS: generated records, validation failures and repeated IDs can change the final count.

## 3. Generate multiple batches for population DQA

Example: request 3,000 Patients in three independent runs. Execute each command after the preceding DAG has completed.

```powershell
.\scripts\synthea\trigger.ps1 -Population 1000 -Seed 201 -ReferenceDate '2025-01-01'
```

```powershell
.\scripts\synthea\trigger.ps1 -Population 1000 -Seed 202 -ReferenceDate '2025-01-01'
```

```powershell
.\scripts\synthea\trigger.ps1 -Population 1000 -Seed 203 -ReferenceDate '2025-01-01'
```

Use different seeds for new cohorts. Reusing a seed and parameters can generate the same resource IDs; an ID-preserving upsert into IRIS may update existing records rather than increase the population.

## 4. Monitor execution

```powershell
Start-Process 'http://localhost:8080'
docker compose logs --tail 100 airflow-scheduler
```

In the Airflow UI, open `fhir_test_data_pipeline`, select the current DAG run and check that generation, transformation, validation and IRIS ingestion all succeed.

## 5. Verify raw Patient counts by run

```powershell
Get-ChildItem .\data\runs -Directory | ForEach-Object {
    $raw = Join-Path $_.FullName '01-raw\patients'
    if (Test-Path $raw) {
        [PSCustomObject]@{
            Run = $_.Name
            RawPatients = @(Get-ChildItem $raw -File -Filter '*.json').Count
        }
    }
} | Format-Table -AutoSize
```

Inspect the manifest for the latest published raw run:

```powershell
$Run = Get-ChildItem .\data\runs -Directory |
    Where-Object { Test-Path (Join-Path $_.FullName '01-raw\manifest.json') } |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 1

if ($Run) {
    Get-Content (Join-Path $Run.FullName '01-raw\manifest.json') -Raw
}
```

## 6. Verify the population loaded into IRIS

Open the Management Portal:

```powershell
Start-Process 'http://localhost:52775/csp/sys/UtilHome.csp'
```

Navigate to **System Explorer > SQL**, select the `FHIRDEMO` namespace, and run:

```sql
SELECT COUNT(*) AS PatientCount
FROM HSFHIR_X0001_S.Patient;
```

Run this query before and after each batch to measure repository population growth. The table and namespace are the ones previously confirmed in this project.

## 7. Population DQA preparation

- Use the 1- and 10-Patient runs for integration smoke tests.
- Use 100–1,000 Patients for initial population DQA development.
- Use multiple independent batches for larger aggregate checks.
- For duplicate, missing-data and temporal DQA rules, add controlled synthetic anomalies and/or historical versions. A larger valid population by itself does not exercise those rules.
- Do not delete the IRIS Docker volume between batches if the goal is to accumulate Patients.
