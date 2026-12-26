
from __future__ import annotations

from fhir_dqa_pipeline.reporting.models import (
    PipelineMetrics,
    ResourceCounts,
)


def calculate_rate(
    numerator: int,
    denominator: int,
) -> float | None:

    if numerator < 0 or denominator < 0:

        raise ValueError(
            "Resource counts cannot be negative"
        )

    if numerator > denominator:

        raise ValueError(
            "Numerator cannot exceed denominator"
        )

    if denominator == 0:

        return None

    return round(
        numerator / denominator * 100,
        2,
    )


def calculate_metrics(
    counts: ResourceCounts,
) -> PipelineMetrics:

    transformation_attempted = (
        counts.transformed
        + counts.transformation_failed
    )

    validation_attempted = (
        counts.validated
        + counts.validation_failed
    )

    return PipelineMetrics(

        transformation_success_rate=calculate_rate(
            numerator=counts.transformed,
            denominator=transformation_attempted,
        ),

        validation_execution_rate=calculate_rate(
            numerator=counts.validated,
            denominator=validation_attempted,
        ),

        validation_coverage=calculate_rate(
            numerator=counts.validated,
            denominator=counts.transformed,
        ),

        fhir_conformance_rate=calculate_rate(
            numerator=counts.valid,
            denominator=counts.validated,
        ),

        end_to_end_conformant_yield=(
            calculate_rate(
                numerator=counts.valid,
                denominator=counts.generated,
            )
            if counts.validated > 0
            else None
        ),
    )
