
import pytest

from fhir_dqa_pipeline.reporting.metrics import (
    calculate_metrics,
    calculate_rate,
)
from fhir_dqa_pipeline.reporting.models import (
    ResourceCounts,
)


@pytest.mark.parametrize(
    "numerator, denominator, expected",
    [
        (100, 100, 100.0),
        (90, 100, 90.0),
        (1, 3, 33.33),
        (0, 100, 0.0),
        (0, 0, None),
    ],
)
def test_calculate_rate(
    numerator,
    denominator,
    expected,
):

    assert calculate_rate(
        numerator,
        denominator,
    ) == expected


@pytest.mark.parametrize(
    "numerator, denominator",
    [
        (-1, 100),
        (1, -100),
        (101, 100),
    ],
)
def test_invalid_rate(
    numerator,
    denominator,
):

    with pytest.raises(ValueError):

        calculate_rate(
            numerator,
            denominator,
        )


def test_complete_pipeline_success():

    counts = ResourceCounts(
        generated=100,
        transformation_input=100,
        transformed=100,
        validation_input=100,
        validated=100,
        valid=100,
    )

    metrics = calculate_metrics(counts)

    assert metrics.transformation_success_rate == 100
    assert metrics.validation_execution_rate == 100
    assert metrics.validation_coverage == 100
    assert metrics.fhir_conformance_rate == 100
    assert metrics.end_to_end_conformant_yield == 100


def test_partial_pipeline_success():

    counts = ResourceCounts(
        generated=100,
        transformation_input=100,
        transformed=98,
        transformation_failed=2,
        validation_input=98,
        validated=96,
        validation_failed=2,
        valid=90,
        invalid=6,
    )

    metrics = calculate_metrics(counts)

    assert metrics.transformation_success_rate == 98
    assert metrics.validation_execution_rate == 97.96
    assert metrics.validation_coverage == 97.96
    assert metrics.fhir_conformance_rate == 93.75
    assert metrics.end_to_end_conformant_yield == 90


def test_validation_disabled():

    counts = ResourceCounts(
        generated=100,
        transformation_input=100,
        transformed=100,
        validation_input=100,
        validation_skipped=100,
    )

    metrics = calculate_metrics(counts)

    assert metrics.transformation_success_rate == 100
    assert metrics.validation_execution_rate is None
    assert metrics.validation_coverage == 0
    assert metrics.fhir_conformance_rate is None
    assert metrics.end_to_end_conformant_yield is None


def test_empty_pipeline():

    metrics = calculate_metrics(
        ResourceCounts()
    )

    assert all(
        value is None
        for value in metrics.model_dump().values()
    )


def test_all_patients_invalid():

    counts = ResourceCounts(
        generated=100,
        transformation_input=100,
        transformed=100,
        validation_input=100,
        validated=100,
        invalid=100,
    )

    metrics = calculate_metrics(counts)

    assert metrics.validation_execution_rate == 100
    assert metrics.validation_coverage == 100
    assert metrics.fhir_conformance_rate == 0
    assert metrics.end_to_end_conformant_yield == 0


def test_validation_complete_technical_failure():

    counts = ResourceCounts(
        generated=100,
        transformation_input=100,
        transformed=100,
        validation_input=100,
        validation_failed=100,
    )

    metrics = calculate_metrics(counts)

    assert metrics.validation_execution_rate == 0
    assert metrics.validation_coverage == 0
    assert metrics.fhir_conformance_rate is None
    assert metrics.end_to_end_conformant_yield is None
