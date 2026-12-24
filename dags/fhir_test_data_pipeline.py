from datetime import datetime, timedelta, timezone
from airflow.sdk import dag, task, Param, get_current_context
from airflow.providers.docker.operators.docker import DockerOperator
from docker.types import Mount
import os


@dag(dag_id="fhir_test_data_pipeline", schedule=None,
     start_date=datetime(2025, 1, 1, tzinfo=timezone.utc), catchup=False,
     max_active_runs=1, params={
         "population": Param(10, type="integer", minimum=1, maximum=1000),
         "seed": Param(42, type="integer", minimum=0, maximum=2147483647),
         "reference_date": Param("2025-01-01", type="string", format="date"),
     }, tags=["fhir", "synthea"])
def pipeline():
    @task
    def initialize_run():
        import hashlib
        from pathlib import Path
        ctx = get_current_context()
        run = "synthea-" + hashlib.sha256(ctx["run_id"].encode()).hexdigest()[:24]
        Path("/data/runs", run).mkdir(parents=True, exist_ok=True)
        return run

    run = initialize_run()
    generate = DockerOperator(
        task_id="generate_fhir", image="fhir-dqa-synthea:3.3.0",
        docker_url="unix://var/run/docker.sock", api_version="auto",
        mount_tmp_dir=False, auto_remove="success", network_mode="none",
        mounts=[Mount(source=os.getenv("SYNTHEA_VOLUME", "fhir-dqa-pipeline_synthea-output"), target="/output", type="volume")],
        command=["-p", "{{ params.population }}", "-s", "{{ params.seed }}",
                 "-cs", "{{ params.seed }}", "-r", "{{ params.reference_date | replace('-', '') }}",
                 "--exporter.baseDirectory=/output/{{ ti.xcom_pull(task_ids='initialize_run') }}/",
                 "--exporter.fhir.export=true", "--exporter.fhir.use_us_core_ig=false",
                 "--exporter.fhir.bulk_data=false", "--exporter.fhir.transaction_bundle=true",
                 "--exporter.use_uuid_filenames=true", "--exporter.ccda.export=false",
                 "--exporter.csv.export=false", "--exporter.fhir_stu3.export=false",
                 "--exporter.fhir_dstu2.export=false", "--exporter.hospital.fhir.export=false",
                 "--exporter.practitioner.fhir.export=false", "Massachusetts"],
        mem_limit="3g", execution_timeout=timedelta(minutes=60), retries=0,
        do_xcom_push=False,
    )

    @task
    def publish_raw(run_key: str):
        import json
        
        from pathlib import Path
        ctx = get_current_context()
        source = Path("/synthea-output", run_key, "fhir")
        target = Path("/data/runs", run_key, "01-raw")
        patients = target / "patients"
        patients.mkdir(parents=True, exist_ok=True)
        files = sorted(source.rglob("*.json"))
        if not files:
            raise ValueError(f"No FHIR JSON files in {source}")
        records = {}
        occurrences = 0
        import re
        for file in files:
            doc = json.loads(file.read_text(encoding="utf-8"))
            if doc.get("resourceType") != "Bundle":
                raise ValueError(f"Expected Bundle: {file}")
            for entry in doc.get("entry", []):
                resource = entry.get("resource", {})
                if resource.get("resourceType") != "Patient":
                    continue
                occurrences += 1
                patient_id = resource.get("id", "")
                if not re.fullmatch(r"[A-Za-z0-9.-]{1,64}", patient_id) or patient_id in {".", ".."}:
                    raise ValueError(f"Invalid Patient id: {patient_id!r}")
                if patient_id in records and records[patient_id] != resource:
                    raise ValueError(f"Conflicting Patient records: {patient_id}")
                records[patient_id] = resource
        if not records:
            raise ValueError("No Patient resources generated")
        if (target / "bundles").exists():
            raise ValueError("Existing full-bundle output; start a new DAG run")
        for patient_id, resource in sorted(records.items()):
            (patients / f"{patient_id}.json").write_text(
                json.dumps(resource, indent=2, ensure_ascii=False), encoding="utf-8"
            )
        manifest = {"run_id": ctx["run_id"], "run_key": run_key,
                    "phase": "generation", "status": "success", "synthea_version": "3.3.0",
                    "parameters": dict(ctx["params"]), "source_bundle_count": len(files),
                    "patient_occurrences": occurrences, "patient_count": len(records),
                    "resource_occurrences": len(records), "by_resource_type": {"Patient": len(records)}}
        path = target / "manifest.json"
        path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return str(path)

    run >> generate >> publish_raw(run)


pipeline()
