
from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class RunStatus(StrEnum):

    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    PARTIAL_SUCCESS = "PARTIAL_SUCCESS"
    FAILED = "FAILED"


class ResourceCounts(BaseModel):

    generated: int = Field(default=0, ge=0)

    transformation_input: int = Field(
        default=0, ge=0
    )

    transformed: int = Field(default=0, ge=0)

    transformation_failed: int = Field(
        default=0, ge=0
    )

    transformation_skipped: int = Field(
        default=0, ge=0
    )

    validation_input: int = Field(
        default=0, ge=0
    )

    validated: int = Field(default=0, ge=0)

    valid: int = Field(default=0, ge=0)

    invalid: int = Field(default=0, ge=0)

    validation_failed: int = Field(
        default=0, ge=0
    )

    validation_skipped: int = Field(
        default=0, ge=0
    )


class PipelineMetrics(BaseModel):

    transformation_success_rate: float | None = Field(
        default=None, ge=0, le=100
    )

    validation_execution_rate: float | None = Field(
        default=None, ge=0, le=100
    )

    validation_coverage: float | None = Field(
        default=None, ge=0, le=100
    )

    fhir_conformance_rate: float | None = Field(
        default=None, ge=0, le=100
    )

    end_to_end_conformant_yield: float | None = Field(
        default=None, ge=0, le=100
    )


class AccountingCheck(BaseModel):

    code: str

    description: str

    expected: int

    actual: int

    passed: bool


class StageSummary(BaseModel):

    stage: str

    status: str

    manifest_path: str

    input_count: int | None = Field(
        default=None, ge=0
    )

    success_count: int | None = Field(
        default=None, ge=0
    )

    failure_count: int | None = Field(
        default=None, ge=0
    )

    skipped_count: int | None = Field(
        default=None, ge=0
    )

    duration_seconds: float | None = Field(
        default=None, ge=0
    )

    errors_by_type: dict[str, int] = Field(
        default_factory=dict
    )


class RunReport(BaseModel):

    schema_version: str = "1.0"

    run_key: str

    run_id: str

    resource_type: str = "Patient"

    generated_at: datetime

    status: RunStatus

    validation_mode: str

    counts: ResourceCounts

    metrics: PipelineMetrics

    stages: list[StageSummary] = Field(
        default_factory=list
    )

    accounting_checks: list[AccountingCheck] = Field(
        default_factory=list
    )

    validation_status_counts: dict[str, int] = Field(
        default_factory=dict
    )

    validation_issue_counts: dict[str, int] = Field(
        default_factory=dict
    )
