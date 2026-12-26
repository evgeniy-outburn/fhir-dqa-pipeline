
from fhir_dqa_pipeline.validation.models import (
    IssueCounts,
    ValidationResult,
    ValidationStatus,
)


SUPPORTED_SEVERITIES = {
    "fatal",
    "error",
    "warning",
    "information",
}


def is_all_ok(issue: dict) -> bool:
    """Identify the standard validator success message."""

    return (
        issue.get("severity") == "information"
        and issue.get("code") == "informational"
        and issue.get("details", {}).get("text") == "All OK"
    )


def classify_outcome(
    outcome: dict,
) -> ValidationResult:
    """Classify a FHIR R4 OperationOutcome."""

    if not isinstance(outcome, dict):
        raise ValueError(
            "OperationOutcome must be a JSON object"
        )

    if outcome.get("resourceType") != "OperationOutcome":
        raise ValueError(
            "Expected FHIR OperationOutcome"
        )

    issues = outcome.get("issue")

    if not isinstance(issues, list) or not issues:
        raise ValueError(
            "OperationOutcome.issue must be a non-empty list"
        )

    counts = IssueCounts()

    for issue in issues:

        if not isinstance(issue, dict):
            raise ValueError(
                "OperationOutcome issue must be an object"
            )

        severity = issue.get("severity")

        if severity not in SUPPORTED_SEVERITIES:
            raise ValueError(
                f"Unsupported issue severity: {severity}"
            )

        match severity:

            case "fatal":
                counts.fatal += 1

            case "error":
                counts.error += 1

            case "warning":
                counts.warning += 1

            case "information":
                counts.information += 1

                if is_all_ok(issue):
                    counts.all_ok += 1

    if counts.fatal > 0 or counts.error > 0:

        status = ValidationStatus.FAIL
        valid = False

    elif counts.warning > 0:

        status = ValidationStatus.PASS_WITH_WARNINGS
        valid = True

    elif counts.actionable_information > 0:

        status = ValidationStatus.PASS_WITH_INFORMATION
        valid = True

    else:

        status = ValidationStatus.PASS
        valid = True

    return ValidationResult(
        status=status,
        valid=valid,
        issues=counts,
    )
