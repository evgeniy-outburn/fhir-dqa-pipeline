
from __future__ import annotations

import logging

from pathlib import Path
from typing import Any

import httpx

from pydantic import BaseModel, Field

from fhir_dqa_pipeline.clients.fume import (
    FumeClient,
)

from fhir_dqa_pipeline.core.errors import (
    ResourceProcessingError,
    build_error_record,
    classify_error,
)

from fhir_dqa_pipeline.core.manifest import (
    StageManifest,
    StageStatus,
    StageTracker,
)

from fhir_dqa_pipeline.core.retry import (
    RetryPolicy,
    execute_with_retry,
)

from fhir_dqa_pipeline.core.storage import (
    RunStorage,
    Stage,
    StorageArea,
    read_json,
)


logger = logging.getLogger(__name__)


class TransformationConfig(BaseModel):

    enabled: bool = True

    timeout_seconds: float = Field(
        default=60,
        gt=0,
    )

    concurrency: int = Field(
        default=1,
        ge=1,
        le=1,
    )

    target_profile: str

    preserve_resource_id: bool = True

    retry: RetryPolicy = Field(
        default_factory=RetryPolicy
    )


class TransformationStageError(RuntimeError):
    """Critical transformation stage failure."""


def validate_source_patient(
    patient: dict[str, Any],
    source_patient_id: str,
) -> None:

    if patient.get("resourceType") != "Patient":

        raise ResourceProcessingError(
            "Source resource must be Patient"
        )

    if patient.get("id") != source_patient_id:

        raise ResourceProcessingError(
            "Source Patient ID does not "
            "match filename"
        )


def validate_transformed_patient(
    patient: dict[str, Any],
    source_patient_id: str,
    config: TransformationConfig,
) -> None:

    if patient.get("resourceType") != "Patient":

        raise ResourceProcessingError(
            "Transformed resource must be Patient"
        )

    target_id = patient.get("id")

    if not isinstance(target_id, str) or not target_id:

        raise ResourceProcessingError(
            "Transformed Patient has no ID"
        )

    if (
        config.preserve_resource_id
        and target_id != source_patient_id
    ):

        raise ResourceProcessingError(
            "Transformed Patient ID differs "
            "from source Patient ID"
        )

    meta = patient.get("meta")

    if not isinstance(meta, dict):

        raise ResourceProcessingError(
            "Transformed Patient has no meta"
        )

    profiles = meta.get("profile", [])

    if not isinstance(profiles, list):

        raise ResourceProcessingError(
            "meta.profile must be an array"
        )

    declared_profiles = {
        profile.split("|", 1)[0]
        for profile in profiles
        if isinstance(profile, str)
    }

    expected_profile = (
        config.target_profile.split("|", 1)[0]
    )

    if expected_profile not in declared_profiles:

        raise ResourceProcessingError(
            "Transformed Patient does not declare "
            f"target profile: {expected_profile}"
        )


def is_critical_error(
    exception: Exception,
) -> bool:

    error_type = classify_error(exception)

    if error_type == "F1011":
        return True

    if isinstance(
        exception,
        httpx.HTTPStatusError,
    ):

        return (
            exception.response.status_code
            in {401, 403, 404}
        )

    return False


def transform_single_patient(
    source_file: Path,
    client: FumeClient,
    mapping_id: str,
    config: TransformationConfig,
) -> dict[str, Any]:

    source_patient_id = source_file.stem

    patient = read_json(source_file)

    validate_source_patient(
        patient,
        source_patient_id,
    )

    transformed = execute_with_retry(
        operation=lambda: client.transform(
            fume_id=mapping_id,
            resource=patient,
        ),
        policy=config.retry,
        operation_name="FUME transformation",
    )

    validate_transformed_patient(
        patient=transformed,
        source_patient_id=source_patient_id,
        config=config,
    )

    return transformed


def process_patient(
    storage: RunStorage,
    source_file: Path,
    client: FumeClient,
    mapping_id: str,
    config: TransformationConfig,
    tracker: StageTracker,
) -> None:

    source_patient_id = source_file.stem

    try:

        transformed = transform_single_patient(
            source_file=source_file,
            client=client,
            mapping_id=mapping_id,
            config=config,
        )

    except (httpx.HTTPError, ValueError) as exception:

        error = build_error_record(
            exception=exception,
            source_patient_id=source_patient_id,
            source_file=str(
                source_file.relative_to(
                    storage.run_dir
                )
            ),
            stage=Stage.TRANSFORMED,
            policy=config.retry,
        )

        storage.write_resource(
            stage=Stage.TRANSFORMED,
            area=StorageArea.ERRORS,
            resource_id=source_patient_id,
            resource=error.model_dump(
                mode="json"
            ),
        )

        tracker.record_failure(
            error.error_type
        )

        logger.warning(
            "Patient transformation failed: "
            "id=%s, error_type=%s",
            source_patient_id,
            error.error_type,
        )

        if is_critical_error(exception):

            raise TransformationStageError(
                "Critical FUME error: "
                f"{error.error_type}"
            ) from exception

        return

    storage.write_resource(
        stage=Stage.TRANSFORMED,
        area=StorageArea.PATIENTS,
        resource_id=source_patient_id,
        resource=transformed,
    )

    tracker.record_success()

    logger.info(
        "Patient transformed: %s",
        source_patient_id,
    )


def transform_patients(
    storage: RunStorage,
    base_url: str,
    mapping_id: str,
    config: TransformationConfig,
) -> StageManifest:

    source_files = storage.list_resources(
        stage=Stage.RAW,
        area=StorageArea.PATIENTS,
    )

    stage_path = storage.stage_dir(
        Stage.TRANSFORMED
    )

    if stage_path.exists():

        raise TransformationStageError(
            "Transformation stage already exists: "
            f"{stage_path}. "
            "Automatic overwrite is disabled."
        )

    storage.prepare_stage(
        Stage.TRANSFORMED
    )

    tracker = StageTracker(
        storage=storage,
        stage=Stage.TRANSFORMED,
        resource_type="Patient",
        input_count=len(source_files),
    )

    tracker.set_metadata(
        "mapping_id",
        mapping_id,
    )

    tracker.set_metadata(
        "target_profile",
        config.target_profile,
    )

    tracker.set_metadata(
        "preserve_resource_id",
        config.preserve_resource_id,
    )

    tracker.set_metadata(
        "enabled",
        config.enabled,
    )

    tracker.save()

    try:

        if not config.enabled:

            for _ in source_files:
                tracker.record_skipped()

        else:

            with FumeClient(
                base_url=base_url,
                timeout=config.timeout_seconds,
            ) as client:

                for source_file in source_files:

                    process_patient(
                        storage=storage,
                        source_file=source_file,
                        client=client,
                        mapping_id=mapping_id,
                        config=config,
                        tracker=tracker,
                    )

    except Exception as exception:

        tracker.abort(
            reason=type(exception).__name__
        )

        raise

    manifest = tracker.finalize()

    logger.info(
        "Transformation completed: "
        "status=%s, input=%d, success=%d, "
        "failed=%d, skipped=%d",
        manifest.status,
        manifest.input_count,
        manifest.success_count,
        manifest.failure_count,
        manifest.skipped_count,
    )

    if manifest.status == StageStatus.FAILED:

        raise TransformationStageError(
            "All attempted transformations failed"
        )

    return manifest