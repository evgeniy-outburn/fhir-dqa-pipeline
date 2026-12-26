
from __future__ import annotations

import logging
from collections import Counter
from enum import StrEnum
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

from fhir_dqa_pipeline.clients.validator import (
    ValidatorClient,
)
from fhir_dqa_pipeline.core.errors import (
    ResourceProcessingError,
    build_error_record,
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
from fhir_dqa_pipeline.validation.models import (
    ValidationResult,
    ValidationStatus,
)
from fhir_dqa_pipeline.validation.outcome import (
    classify_outcome,
)


logger = logging.getLogger(__name__)


class ValidationMode(StrEnum):

    OFF = "off"
    REPORT = "report"
    STRICT = "strict"


class ValidationConfig(BaseModel):

    mode: ValidationMode = ValidationMode.REPORT

    connection_id: str = "israel_validator_api"

    timeout_seconds: float = Field(
        default=120,
        gt=0,
    )

    concurrency: int = Field(
        default=1,
        ge=1,
        le=1,
    )

    retry: RetryPolicy = Field(
        default_factory=lambda: RetryPolicy(
            retry_ambiguous_requests=True
        )
    )


class ValidationStageError(RuntimeError):
    """Critical validation stage failure."""


class ValidationStatistics:

    def __init__(self) -> None:

        self.status_counts: Counter[str] = Counter({
            status.value: 0
            for status in ValidationStatus
        })

        self.issue_counts: Counter[str] = Counter({
            "fatal": 0,
            "error": 0,
            "warning": 0,
            "information": 0,
            "all_ok": 0,
        })

        self.valid_count = 0
        self.invalid_count = 0

    def record(
        self,
        result: ValidationResult,
    ) -> None:

        self.status_counts[
            result.status.value
        ] += 1

        if result.valid is True:

            self.valid_count += 1

        elif result.valid is False:

            self.invalid_count += 1

        self.issue_counts.update(
            result.issues.model_dump()
        )

    @property
    def validated_count(self) -> int:

        return (
            self.valid_count
            + self.invalid_count
        )

    @property
    def conformance_rate(self) -> float | None:

        if self.validated_count == 0:

            return None

        return round(
            self.valid_count
            / self.validated_count
            * 100,
            2,
        )

    def to_dict(self) -> dict:

        return {
            "validated_count": self.validated_count,
            "valid_count": self.valid_count,
            "invalid_count": self.invalid_count,
            "conformance_rate": self.conformance_rate,
            "status_counts": dict(
                self.status_counts
            ),
            "issue_counts": dict(
                self.issue_counts
            ),
            "actionable_information_count": (
                self.issue_counts["information"]
                - self.issue_counts["all_ok"]
            ),
        }


def persist_result(
    storage: RunStorage,
    source_patient_id: str,
    result: ValidationResult,
) -> None:

    payload = {
        "source_patient_id": source_patient_id,
        **result.model_dump(mode="json"),
    }

    storage.write_resource(
        stage=Stage.VALIDATED,
        area=StorageArea.RESULTS,
        resource_id=source_patient_id,
        resource=payload,
    )


def is_critical_validation_error(
    exception: Exception,
) -> bool:

    if isinstance(
        exception,
        httpx.HTTPStatusError,
    ):

        return (
            exception.response.status_code
            in {401, 403, 404}
        )

    return False


def process_patient(
    storage: RunStorage,
    source_file: Path,
    client: ValidatorClient,
    config: ValidationConfig,
    tracker: StageTracker,
    statistics: ValidationStatistics,
) -> None:

    source_patient_id = source_file.stem

    outcome = None

    try:

        patient = read_json(source_file)

        if patient.get("resourceType") != "Patient":

            raise ResourceProcessingError(
                "Expected Patient resource"
            )

        outcome = execute_with_retry(
            operation=lambda: client.validate(
                resource=patient,
            ),
            policy=config.retry,
            operation_name="FHIR validation",
        )

        result = classify_outcome(outcome)

    except (httpx.HTTPError, ValueError) as exception:

        error = build_error_record(
            exception=exception,
            source_patient_id=source_patient_id,
            source_file=str(
                source_file.relative_to(
                    storage.run_dir
                )
            ),
            stage=Stage.VALIDATED,
            policy=config.retry,
        )

        if isinstance(outcome, dict):

            storage.write_resource(
                stage=Stage.VALIDATED,
                area=StorageArea.OUTCOMES,
                resource_id=source_patient_id,
                resource=outcome,
            )

        storage.write_resource(
            stage=Stage.VALIDATED,
            area=StorageArea.ERRORS,
            resource_id=source_patient_id,
            resource=error.model_dump(
                mode="json"
            ),
        )

        result = ValidationResult(
            status=ValidationStatus.ERROR,
            valid=None,
        )

        persist_result(
            storage,
            source_patient_id,
            result,
        )

        statistics.record(result)

        tracker.record_failure(
            error.error_type
        )

        logger.warning(
            "Validation execution failed: "
            "id=%s, error_type=%s",
            source_patient_id,
            error.error_type,
        )

        if is_critical_validation_error(exception):

            raise ValidationStageError(
                "Critical validator error: "
                f"{error.error_type}"
            ) from exception

        return

    storage.write_resource(
        stage=Stage.VALIDATED,
        area=StorageArea.OUTCOMES,
        resource_id=source_patient_id,
        resource=outcome,
    )

    persist_result(
        storage,
        source_patient_id,
        result,
    )

    statistics.record(result)

    tracker.record_success()

    logger.info(
        "Patient validated: id=%s, status=%s",
        source_patient_id,
        result.status.value,
    )


def skip_patient(
    storage: RunStorage,
    source_file: Path,
    tracker: StageTracker,
    statistics: ValidationStatistics,
) -> None:

    result = ValidationResult(
        status=ValidationStatus.SKIPPED,
        valid=None,
    )

    persist_result(
        storage,
        source_file.stem,
        result,
    )

    statistics.record(result)

    tracker.record_skipped()


def validate_patients(
    storage: RunStorage,
    base_url: str | None,
    config: ValidationConfig,
) -> StageManifest:

    if (
        config.mode != ValidationMode.OFF
        and not base_url
    ):

        raise ValidationStageError(
            "Validator base URL is required"
        )

    source_files = storage.list_resources(
        stage=Stage.TRANSFORMED,
        area=StorageArea.PATIENTS,
    )

    stage_path = storage.stage_dir(
        Stage.VALIDATED
    )

    if stage_path.exists():

        raise ValidationStageError(
            "Validation stage already exists: "
            f"{stage_path}. "
            "Automatic overwrite is disabled."
        )

    storage.prepare_stage(
        Stage.VALIDATED
    )

    tracker = StageTracker(
        storage=storage,
        stage=Stage.VALIDATED,
        resource_type="Patient",
        input_count=len(source_files),
    )

    statistics = ValidationStatistics()

    tracker.set_metadata(
        "validation_mode",
        config.mode.value,
    )

    tracker.set_metadata(
        "validation",
        statistics.to_dict(),
    )

    tracker.save()

    try:

        if config.mode == ValidationMode.OFF:

            for source_file in source_files:

                skip_patient(
                    storage=storage,
                    source_file=source_file,
                    tracker=tracker,
                    statistics=statistics,
                )

        else:

            assert base_url is not None

            with ValidatorClient(
                base_url=base_url,
                timeout=config.timeout_seconds,
            ) as client:

                for source_file in source_files:

                    process_patient(
                        storage=storage,
                        source_file=source_file,
                        client=client,
                        config=config,
                        tracker=tracker,
                        statistics=statistics,
                    )

    except Exception as exception:

        tracker.set_metadata(
            "validation",
            statistics.to_dict(),
        )

        tracker.abort(
            reason=type(exception).__name__
        )

        raise

    tracker.set_metadata(
        "validation",
        statistics.to_dict(),
    )

    manifest = tracker.finalize()

    logger.info(
        "Validation completed: "
        "status=%s, input=%d, valid=%d, "
        "invalid=%d, technical_errors=%d",
        manifest.status,
        manifest.input_count,
        statistics.valid_count,
        statistics.invalid_count,
        manifest.failure_count,
    )

    if manifest.status == StageStatus.FAILED:

        raise ValidationStageError(
            "All attempted validations failed "
            "technically"
        )

    return manifest
