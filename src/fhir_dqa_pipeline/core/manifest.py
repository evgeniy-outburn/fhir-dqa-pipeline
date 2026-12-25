
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from enum import StrEnum
from time import perf_counter
from typing import Any

from pydantic import BaseModel, Field

from fhir_dqa_pipeline.core.storage import (
    RunStorage,
    Stage,
)


class StageStatus(StrEnum):

    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    PARTIAL_SUCCESS = "PARTIAL_SUCCESS"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class StageManifest(BaseModel):

    schema_version: str = "1.0"

    run_key: str
    stage: Stage
    resource_type: str

    status: StageStatus = StageStatus.RUNNING

    started_at: datetime
    completed_at: datetime | None = None

    duration_seconds: float = Field(
        default=0,
        ge=0,
    )

    input_count: int = Field(
        default=0,
        ge=0,
    )

    success_count: int = Field(
        default=0,
        ge=0,
    )

    failure_count: int = Field(
        default=0,
        ge=0,
    )

    skipped_count: int = Field(
        default=0,
        ge=0,
    )

    errors_by_type: dict[str, int] = Field(
        default_factory=dict
    )

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )

    @property
    def processed_count(self) -> int:

        return (
            self.success_count
            + self.failure_count
            + self.skipped_count
        )

    @property
    def remaining_count(self) -> int:

        return (
            self.input_count
            - self.processed_count
        )

    @property
    def execution_success_rate(
        self,
    ) -> float | None:

        attempted_count = (
            self.success_count
            + self.failure_count
        )

        if attempted_count == 0:
            return None

        return round(
            self.success_count
            / attempted_count
            * 100,
            2,
        )


class StageTracker:

    def __init__(
        self,
        storage: RunStorage,
        stage: Stage,
        resource_type: str,
        input_count: int,
    ) -> None:

        self._storage = storage
        self._started = perf_counter()
        self._errors: Counter[str] = Counter()

        self.manifest = StageManifest(
            run_key=storage.run_key,
            stage=stage,
            resource_type=resource_type,
            started_at=datetime.now(
                timezone.utc
            ),
            input_count=input_count,
        )

    def _ensure_running(self) -> None:

        if (
            self.manifest.status
            != StageStatus.RUNNING
        ):
            raise RuntimeError(
                "Stage is already finalized"
            )

    def _ensure_remaining(self) -> None:

        self._ensure_running()

        if self.manifest.remaining_count <= 0:
            raise RuntimeError(
                "All input resources "
                "are already accounted for"
            )

    def record_success(self) -> None:

        self._ensure_remaining()

        self.manifest.success_count += 1

    def record_failure(
        self,
        error_type: str,
    ) -> None:

        self._ensure_remaining()

        if not error_type:
            raise ValueError(
                "Error type cannot be empty"
            )

        self.manifest.failure_count += 1

        self._errors[error_type] += 1

    def record_skipped(self) -> None:

        self._ensure_remaining()

        self.manifest.skipped_count += 1

    def set_metadata(
        self,
        key: str,
        value: Any,
    ) -> None:

        self._ensure_running()

        self.manifest.metadata[key] = value

    def _resolve_status(self) -> StageStatus:

        manifest = self.manifest

        if manifest.failure_count > 0:

            if manifest.success_count > 0:
                return StageStatus.PARTIAL_SUCCESS

            return StageStatus.FAILED

        if (
            manifest.input_count > 0
            and manifest.skipped_count
            == manifest.input_count
        ):
            return StageStatus.SKIPPED

        return StageStatus.SUCCESS

    def save(self) -> StageManifest:

        self.manifest.errors_by_type = dict(
            self._errors
        )

        self.manifest.duration_seconds = round(
            perf_counter() - self._started,
            3,
        )

        self._storage.write_manifest(
            manifest=self.manifest.model_dump(
                mode="json"
            ),
            stage=self.manifest.stage,
        )

        return self.manifest

    def finalize(self) -> StageManifest:

        self._ensure_running()

        if self.manifest.remaining_count != 0:

            raise RuntimeError(
                "Cannot finalize stage: "
                f"{self.manifest.remaining_count} "
                "resources are unaccounted for"
            )

        self.manifest.status = (
            self._resolve_status()
        )

        self.manifest.completed_at = (
            datetime.now(timezone.utc)
        )

        return self.save()

    def abort(
        self,
        reason: str,
    ) -> StageManifest:

        self._ensure_running()

        self.manifest.status = StageStatus.FAILED

        self.manifest.completed_at = (
            datetime.now(timezone.utc)
        )

        self.manifest.metadata[
            "abort_reason"
        ] = reason

        return self.save()
