
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from fhir_dqa_pipeline.clients.iris import IrisFhirClient
from fhir_dqa_pipeline.core.manifest import (
    StageManifest,
    StageTracker,
)
from fhir_dqa_pipeline.core.storage import (
    RunStorage,
    Stage,
    StorageArea,
)


class LoadingConfig(BaseModel):
    enabled: bool = True
    connection_id: str = "iris_fhir_api"
    strategy: Literal["put"] = "put"
    timeout_seconds: float = Field(default=120, gt=0)
    concurrency: Literal[1] = 1
    require_validated: Literal[True] = True


ELIGIBLE_STATUSES = {
    "PASS",
    "PASS_WITH_INFORMATION",
    "PASS_WITH_WARNINGS",
}


CRITICAL_HTTP_STATUSES = {
    401,
    403,
    404,
    405,
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_eligible(
    validation: dict[str, Any],
) -> bool:

    return (
        validation.get("valid") is True
        and validation.get("status") in ELIGIBLE_STATUSES
    )


def read_validation_result(
    storage: RunStorage,
    source_id: str,
) -> dict[str, Any] | None:

    try:
        return storage.read_resource(
            Stage.VALIDATED,
            StorageArea.RESULTS,
            source_id,
        )

    except FileNotFoundError:
        return None


def write_outcome(
    storage: RunStorage,
    source_id: str,
    outcome: dict[str, Any],
) -> None:

    storage.write_resource(
        Stage.LOADED,
        StorageArea.OUTCOMES,
        source_id,
        outcome,
    )


def load_patients(
    storage: RunStorage,
    client: IrisFhirClient,
    config: LoadingConfig,
) -> StageManifest:

    if not config.enabled:
        raise ValueError("Patient loading is disabled")

    patient_files = storage.list_resources(
        Stage.TRANSFORMED,
        StorageArea.PATIENTS,
    )

    if storage.stage_dir(Stage.LOADED).exists():
        raise FileExistsError(
            "Loading stage already exists"
        )

    # Fail before creating a stage if IRIS is unavailable
    client.verify_patient_support()

    storage.prepare_stage(Stage.LOADED)

    tracker = StageTracker(
        storage=storage,
        stage=Stage.LOADED,
        resource_type="Patient",
        input_count=len(patient_files),
    )

    created_count = 0
    updated_count = 0

    try:
        for patient_file in patient_files:

            source_id = Path(patient_file).stem

            validation = read_validation_result(
                storage,
                source_id,
            )

            if validation is None or not is_eligible(validation):

                write_outcome(
                    storage,
                    source_id,
                    {
                        "source_patient_id": source_id,
                        "status": "SKIPPED",
                        "reason": (
                            "VALIDATION_RESULT_MISSING"
                            if validation is None
                            else "VALIDATION_NOT_PASSED"
                        ),
                        "validation_status": (
                            validation.get("status")
                            if validation is not None
                            else None
                        ),
                        "timestamp": utc_now(),
                    },
                )

                tracker.record_skipped()
                continue

            try:
                patient = storage.read_resource(
                    Stage.TRANSFORMED,
                    StorageArea.PATIENTS,
                    source_id,
                )

                result = client.upsert_patient(patient)

            except (httpx.HTTPError, ValueError) as exc:

                http_status = (
                    exc.response.status_code
                    if isinstance(exc, httpx.HTTPStatusError)
                    else None
                )

                error_type = type(exc).__name__

                error = {
                    "source_patient_id": source_id,
                    "stage": Stage.LOADED.value,
                    "status": "ERROR",
                    "error_type": error_type,
                    "http_status": http_status,
                    "message": str(exc),
                    "timestamp": utc_now(),
                }

                storage.write_resource(
                    Stage.LOADED,
                    StorageArea.ERRORS,
                    source_id,
                    error,
                )

                write_outcome(
                    storage,
                    source_id,
                    {
                        "source_patient_id": source_id,
                        "status": "ERROR",
                        "error_type": error_type,
                        "http_status": http_status,
                        "timestamp": utc_now(),
                    },
                )

                tracker.record_failure(error_type)

                if http_status in CRITICAL_HTTP_STATUSES:
                    raise

                continue

            write_outcome(
                storage,
                source_id,
                {
                    "source_patient_id": source_id,
                    "status": "LOADED",
                    "validation_status": validation["status"],
                    **asdict(result),
                    "timestamp": utc_now(),
                },
            )

            tracker.record_success()

            if result.operation == "CREATE":
                created_count += 1
            else:
                updated_count += 1

        tracker.set_metadata(
            "created_count",
            created_count,
        )

        tracker.set_metadata(
            "updated_count",
            updated_count,
        )

        manifest = tracker.finalize()

    except Exception as exc:
        tracker.abort(str(exc))
        raise

    if manifest.failure_count > 0:
        raise RuntimeError(
            f"IRIS loading failed for "
            f"{manifest.failure_count} Patient resources"
        )

    return manifest
