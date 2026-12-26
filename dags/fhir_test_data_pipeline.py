
from datetime import datetime, timedelta, timezone

from airflow.sdk import (
    dag,
    task,
    Param,
    get_current_context,
)
from airflow.providers.docker.operators.docker import (
    DockerOperator,
)
from docker.types import Mount

import os


@dag(
    dag_id="fhir_test_data_pipeline",
    schedule=None,
    start_date=datetime(
        2025, 1, 1,
        tzinfo=timezone.utc,
    ),
    catchup=False,
    max_active_runs=1,
    params={
        "population": Param(
            10,
            type="integer",
            minimum=1,
            maximum=1000,
        ),
        "seed": Param(
            42,
            type="integer",
            minimum=0,
            maximum=2147483647,
        ),
        "reference_date": Param(
            "2025-01-01",
            type="string",
            format="date",
        ),
        "validation_mode": Param(
            "default",
            type="string",
            enum=[
                "default",
                "off",
                "report",
                "strict",
            ],
            description=(
                "FHIR validation mode. "
                "Default uses pipeline.yaml."
            ),
        ),
    },
    tags=[
        "fhir",
        "synthea",
        "fume",
        "validation",
    ],
)
def pipeline():

    # ==========================================
    # Stage 1: Initialize pipeline run
    # ==========================================

    @task
    def initialize_run() -> str:

        import hashlib
        from pathlib import Path

        ctx = get_current_context()

        run_key = (
            "synthea-"
            + hashlib.sha256(
                ctx["run_id"].encode()
            ).hexdigest()[:24]
        )

        Path(
            "/data/runs",
            run_key,
        ).mkdir(
            parents=True,
            exist_ok=True,
        )

        return run_key

    run = initialize_run()

    # ==========================================
    # Stage 2: Generate Synthea FHIR resources
    # ==========================================

    generate = DockerOperator(
        task_id="generate_fhir",
        image="fhir-dqa-synthea:3.3.0",
        docker_url="unix://var/run/docker.sock",
        api_version="auto",
        mount_tmp_dir=False,
        auto_remove="success",
        network_mode="none",
        mounts=[
            Mount(
                source=os.getenv(
                    "SYNTHEA_VOLUME",
                    "fhir-dqa-pipeline_synthea-output",
                ),
                target="/output",
                type="volume",
            )
        ],
        command=[
            "-p",
            "{{ params.population }}",
            "-s",
            "{{ params.seed }}",
            "-cs",
            "{{ params.seed }}",
            "-r",
            "{{ params.reference_date | replace('-', '') }}",
            "--exporter.baseDirectory=/output/{{ ti.xcom_pull(task_ids='initialize_run') }}/",
            "--exporter.fhir.export=true",
            "--exporter.fhir.use_us_core_ig=false",
            "--exporter.fhir.bulk_data=false",
            "--exporter.fhir.transaction_bundle=true",
            "--exporter.use_uuid_filenames=true",
            "--exporter.ccda.export=false",
            "--exporter.csv.export=false",
            "--exporter.fhir_stu3.export=false",
            "--exporter.fhir_dstu2.export=false",
            "--exporter.hospital.fhir.export=false",
            "--exporter.practitioner.fhir.export=false",
            "Massachusetts",
        ],
        mem_limit="3g",
        execution_timeout=timedelta(minutes=60),
        retries=0,
        do_xcom_push=False,
    )

    # ==========================================
    # Stage 3: Publish raw Patient resources
    # ==========================================

    @task(retries=0)
    def publish_raw(run_key: str) -> str:

        import json
        import re
        from pathlib import Path

        from fhir_dqa_pipeline.core.storage import (
            write_json_atomic,
        )

        ctx = get_current_context()

        source = Path(
            "/synthea-output",
            run_key,
            "fhir",
        )

        target = Path(
            "/data/runs",
            run_key,
            "01-raw",
        )

        patients = target / "patients"

        patients.mkdir(
            parents=True,
            exist_ok=True,
        )

        files = sorted(
            source.rglob("*.json")
        )

        if not files:

            raise ValueError(
                f"No FHIR JSON files in {source}"
            )

        records = {}
        occurrences = 0

        for file in files:

            doc = json.loads(
                file.read_text(
                    encoding="utf-8"
                )
            )

            if doc.get("resourceType") != "Bundle":

                raise ValueError(
                    f"Expected Bundle: {file}"
                )

            for entry in doc.get("entry", []):

                resource = entry.get(
                    "resource",
                    {},
                )

                if resource.get(
                    "resourceType"
                ) != "Patient":

                    continue

                occurrences += 1

                patient_id = resource.get(
                    "id",
                    "",
                )

                if (
                    not re.fullmatch(
                        r"[A-Za-z0-9.-]{1,64}",
                        patient_id,
                    )
                    or patient_id in {".", ".."}
                ):

                    raise ValueError(
                        f"Invalid Patient id: "
                        f"{patient_id!r}"
                    )

                if (
                    patient_id in records
                    and records[patient_id] != resource
                ):

                    raise ValueError(
                        f"Conflicting Patient records: "
                        f"{patient_id}"
                    )

                records[patient_id] = resource

        if not records:

            raise ValueError(
                "No Patient resources generated"
            )

        if (target / "bundles").exists():

            raise ValueError(
                "Existing full-bundle output; "
                "start a new DAG run"
            )

        for patient_id, resource in sorted(
            records.items()
        ):

            write_json_atomic(
                path=patients / f"{patient_id}.json",
                data=resource,
            )

        manifest = {
            "run_id": ctx["run_id"],
            "run_key": run_key,
            "phase": "generation",
            "status": "success",
            "synthea_version": "3.3.0",
            "parameters": dict(ctx["params"]),
            "source_bundle_count": len(files),
            "patient_occurrences": occurrences,
            "patient_count": len(records),
            "resource_occurrences": len(records),
            "by_resource_type": {
                "Patient": len(records)
            },
        }

        path = target / "manifest.json"

        write_json_atomic(
            path=path,
            data=manifest,
        )

        return str(path)

    # ==========================================
    # Stage 4: Transform Patients using FUME
    # ==========================================

    @task(
        task_id="transform_patients",
        retries=0,
        multiple_outputs=False,
    )
    def transform(run_key: str) -> dict:

        import logging
        from pathlib import Path

        import yaml

        from fhir_dqa_pipeline.core.connections import (
            resolve_base_url,
        )
        from fhir_dqa_pipeline.core.mapping_registry import (
            load_mapping_registry,
            resolve_mapping,
        )
        from fhir_dqa_pipeline.core.storage import (
            RunStorage,
            Stage,
        )
        from fhir_dqa_pipeline.tasks.transform_patients import (
            TransformationConfig,
            transform_patients,
        )

        logger = logging.getLogger(__name__)

        config_file = Path(
            "/opt/airflow/project/config/pipeline.yaml"
        )

        with config_file.open(
            encoding="utf-8"
        ) as file:

            pipeline_config = yaml.safe_load(file)

        config = TransformationConfig.model_validate(
            pipeline_config["transformation"]
        )

        if not config.enabled:

            raise ValueError(
                "Transformation must be enabled "
                "for this DAG"
            )

        registry = load_mapping_registry()

        mapping = resolve_mapping("Patient")

        mapping_id = mapping["fume_id"]

        base_url = resolve_base_url(
            registry["connection_id"]
        )

        storage = RunStorage(
            base_path=pipeline_config[
                "storage"
            ]["base_path"],
            run_key=run_key,
        )

        logger.info(
            "Starting transformation: "
            "run_key=%s, mapping=%s",
            run_key,
            mapping_id,
        )

        manifest = transform_patients(
            storage=storage,
            base_url=base_url,
            mapping_id=mapping_id,
            config=config,
        )

        return {
            "run_key": run_key,
            "stage": Stage.TRANSFORMED.value,
            "status": manifest.status.value,
            "manifest_path": str(
                storage.manifest_path(
                    Stage.TRANSFORMED
                )
            ),
            "input_count": manifest.input_count,
            "success_count": manifest.success_count,
            "failure_count": manifest.failure_count,
            "skipped_count": manifest.skipped_count,
        }

    # ==========================================
    # Stage 5: Validate transformed Patients
    # ==========================================

    @task(
        task_id="validate_patients",
        retries=0,
        multiple_outputs=False,
    )
    def validate(
        transformation_result: dict,
    ) -> dict:

        import logging
        from pathlib import Path

        import yaml

        from fhir_dqa_pipeline.core.connections import (
            resolve_base_url,
        )
        from fhir_dqa_pipeline.core.storage import (
            RunStorage,
            Stage,
        )
        from fhir_dqa_pipeline.tasks.validate_patients import (
            ValidationConfig,
            ValidationMode,
            validate_patients,
        )

        logger = logging.getLogger(__name__)

        ctx = get_current_context()

        run_key = transformation_result["run_key"]

        config_file = Path(
            "/opt/airflow/project/config/pipeline.yaml"
        )

        with config_file.open(
            encoding="utf-8"
        ) as file:

            pipeline_config = yaml.safe_load(file)

        config_data = dict(
            pipeline_config["validation"]
        )

        requested_mode = ctx["params"][
            "validation_mode"
        ]

        if requested_mode != "default":

            config_data["mode"] = requested_mode

        config = ValidationConfig.model_validate(
            config_data
        )

        base_url = None

        if config.mode != ValidationMode.OFF:

            base_url = resolve_base_url(
                config.connection_id
            )

        storage = RunStorage(
            base_path=pipeline_config[
                "storage"
            ]["base_path"],
            run_key=run_key,
        )

        logger.info(
            "Starting validation: "
            "run_key=%s, mode=%s",
            run_key,
            config.mode.value,
        )

        manifest = validate_patients(
            storage=storage,
            base_url=base_url,
            config=config,
        )

        return {
            "run_key": run_key,
            "stage": Stage.VALIDATED.value,
            "status": manifest.status.value,
            "manifest_path": str(
                storage.manifest_path(
                    Stage.VALIDATED
                )
            ),
            "validation_mode": config.mode.value,
            "input_count": manifest.input_count,
            "success_count": manifest.success_count,
            "failure_count": manifest.failure_count,
            "skipped_count": manifest.skipped_count,
        }


    @task(
        task_id="load_patients",
        retries=0,
        multiple_outputs=False,
    )
    def load(validation_result: dict) -> dict:

        from pathlib import Path

        import yaml
        from airflow.sdk import Connection

        from fhir_dqa_pipeline.clients.iris import (
            IrisFhirClient,
        )
        from fhir_dqa_pipeline.core.storage import (
            RunStorage,
            Stage,
        )
        from fhir_dqa_pipeline.tasks.load_patients import (
            load_patients,
        )

        config_path = Path(
            "/opt/airflow/project/config/pipeline.yaml"
        )

        config = yaml.safe_load(
            config_path.read_text(encoding="utf-8")
        )

        loading_config = config["loading"]

        connection = Connection.get(
            loading_config["connection_id"]
        )

        if not connection.login or not connection.password:
            raise ValueError(
                "IRIS connection credentials are missing"
            )

        base_path = connection.extra_dejson["base_path"]

        base_url = (
            f"{connection.schema}://"
            f"{connection.host}:"
            f"{connection.port}"
            f"{base_path}"
        )

        run_key = validation_result["run_key"]

        storage = RunStorage(
            base_path=config["storage"]["base_path"],
            run_key=run_key,
        )

        with IrisFhirClient(
            base_url=base_url,
            username=connection.login,
            password=connection.password,
            timeout=loading_config["timeout_seconds"],
        ) as client:

            manifest = load_patients(
                storage=storage,
                client=client,
            )

        return {
            "run_key": run_key,
            "stage": Stage.LOADED.value,
            "status": manifest.status.value,
            "manifest_path": str(
                storage.manifest_path(Stage.LOADED)
            ),
            "input_count": manifest.input_count,
            "success_count": manifest.success_count,
            "failure_count": manifest.failure_count,
            "skipped_count": manifest.skipped_count,
        }


    # ==========================================
    # DAG dependencies
    # ==========================================

    raw = publish_raw(run)

    transformed = transform(run)

    validated = validate(transformed)

    loaded = load(validated)

    run >> generate >> raw >> transformed >> validated >> loaded


pipeline()
