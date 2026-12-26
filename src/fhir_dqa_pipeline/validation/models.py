from enum import StrEnum

from pydantic import BaseModel, Field


class ValidationStatus(StrEnum):

    PASS = "PASS"
    PASS_WITH_INFORMATION = "PASS_WITH_INFORMATION"
    PASS_WITH_WARNINGS = "PASS_WITH_WARNINGS"
    FAIL = "FAIL"
    ERROR = "ERROR"
    SKIPPED = "SKIPPED"


class IssueCounts(BaseModel):

    fatal: int = Field(default=0, ge=0)
    error: int = Field(default=0, ge=0)
    warning: int = Field(default=0, ge=0)
    information: int = Field(default=0, ge=0)
    all_ok: int = Field(default=0, ge=0)

    @property
    def total(self) -> int:
        return (
            self.fatal
            + self.error
            + self.warning
            + self.information
        )

    @property
    def actionable_information(self) -> int:
        return self.information - self.all_ok


class ValidationResult(BaseModel):

    status: ValidationStatus

    valid: bool | None = None

    issues: IssueCounts = Field(
        default_factory=IssueCounts
    )