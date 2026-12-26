
from unittest.mock import patch

import httpx
import pytest

from fhir_dqa_pipeline.core.manifest import (
    StageStatus,
)
from fhir_dqa_pipeline.core.storage import (
    RunStorage,
    Stage,
    StorageArea,
)
from fhir_dqa_pipeline.tasks.validate_patients import (
    ValidationConfig,
    ValidationMode,
    ValidationStageError,
    validate_patients,
)


CLIENT_PATH = (
    "fhir_dqa_pipeline.tasks."
    "validate_patients.ValidatorClient"
)


@pytest.fixture
def storage(tmp_path):

    result = RunStorage(
        base_path=tmp_path,
        run_key="test-run",
    )

    result.prepare_stage(
        Stage.TRANSFORMED
    )

    return result


@pytest.fixture
def config():

    return ValidationConfig(
        mode=ValidationMode.REPORT,
        retry={
            "max_retries": 0,
        },
    )


def create_patient(
    storage,
    patient_id,
):

    storage.write_resource(
        stage=Stage.TRANSFORMED,
        area=StorageArea.PATIENTS,
        resource_id=patient_id,
        resource={
            "resourceType": "Patient",
            "id": patient_id,
        },
    )


def create_outcome(
    severity="information",
    code="informational",
    message="All OK",
):

    return {
        "resourceType": "OperationOutcome",
        "issue": [
            {
                "severity": severity,
                "code": code,
                "details": {
                    "text": message,
                },
            }
        ],
    }


def execute_stage(
    storage,
    config,
):

    return validate_patients(
        storage=storage,
        base_url="http://validator",
        config=config,
    )


def test_successful_validation(
    storage,
    config,
):

    create_patient(
        storage,
        "patient-001",
    )

    outcome = create_outcome()

    with patch(CLIENT_PATH) as client_class:

        client = (
            client_class.return_value
            .__enter__.return_value
        )

        client.validate.return_value = outcome

        manifest = execute_stage(
            storage,
            config,
        )

    assert manifest.status == StageStatus.SUCCESS
    assert manifest.success_count == 1

    statistics = manifest.metadata["validation"]

    assert statistics["valid_count"] == 1
    assert statistics["conformance_rate"] == 100

    result = storage.read_resource(
        Stage.VALIDATED,
        StorageArea.RESULTS,
        "patient-001",
    )

    assert result["status"] == "PASS"
    assert result["valid"] is True

    actual_outcome = storage.read_resource(
        Stage.VALIDATED,
        StorageArea.OUTCOMES,
        "patient-001",
    )

    assert actual_outcome == outcome


def test_invalid_patient_is_execution_success(
    storage,
    config,
):

    create_patient(
        storage,
        "patient-001",
    )

    with patch(CLIENT_PATH) as client_class:

        client = (
            client_class.return_value
            .__enter__.return_value
        )

        client.validate.return_value = (
            create_outcome(
                severity="error",
                code="required",
                message="Missing mandatory field",
            )
        )

        manifest = execute_stage(
            storage,
            config,
        )

    assert manifest.status == StageStatus.SUCCESS
    assert manifest.success_count == 1
    assert manifest.failure_count == 0

    statistics = manifest.metadata["validation"]

    assert statistics["invalid_count"] == 1
    assert statistics["conformance_rate"] == 0


def test_validation_warning(
    storage,
    config,
):

    create_patient(
        storage,
        "patient-001",
    )

    with patch(CLIENT_PATH) as client_class:

        client = (
            client_class.return_value
            .__enter__.return_value
        )

        client.validate.return_value = (
            create_outcome(
                severity="warning",
                code="invariant",
                message="Missing narrative",
            )
        )

        manifest = execute_stage(
            storage,
            config,
        )

    statistics = manifest.metadata["validation"]

    assert statistics["valid_count"] == 1

    assert statistics["status_counts"][
        "PASS_WITH_WARNINGS"
    ] == 1

    assert statistics["issue_counts"][
        "warning"
    ] == 1


def test_partial_technical_failure(
    storage,
    config,
):

    create_patient(storage, "patient-001")
    create_patient(storage, "patient-002")

    with patch(CLIENT_PATH) as client_class:

        client = (
            client_class.return_value
            .__enter__.return_value
        )

        client.validate.side_effect = [
            create_outcome(),
            httpx.ReadTimeout("Timeout"),
        ]

        manifest = execute_stage(
            storage,
            config,
        )

    assert (
        manifest.status
        == StageStatus.PARTIAL_SUCCESS
    )

    assert manifest.success_count == 1
    assert manifest.failure_count == 1

    result = storage.read_resource(
        Stage.VALIDATED,
        StorageArea.RESULTS,
        "patient-002",
    )

    assert result["status"] == "ERROR"
    assert result["valid"] is None

    error = storage.read_resource(
        Stage.VALIDATED,
        StorageArea.ERRORS,
        "patient-002",
    )

    assert error["error_type"] == "TIMEOUT"


def test_validation_off(
    storage,
    config,
):

    create_patient(storage, "patient-001")

    config.mode = ValidationMode.OFF

    with patch(CLIENT_PATH) as client_class:

        manifest = validate_patients(
            storage=storage,
            base_url=None,
            config=config,
        )

        client_class.assert_not_called()

    assert manifest.status == StageStatus.SKIPPED
    assert manifest.skipped_count == 1

    result = storage.read_resource(
        Stage.VALIDATED,
        StorageArea.RESULTS,
        "patient-001",
    )

    assert result["status"] == "SKIPPED"
    assert result["valid"] is None

    assert manifest.metadata["validation"][
        "conformance_rate"
    ] is None


def test_strict_mode_collects_all_results(
    storage,
    config,
):

    create_patient(storage, "patient-001")
    create_patient(storage, "patient-002")

    config.mode = ValidationMode.STRICT

    with patch(CLIENT_PATH) as client_class:

        client = (
            client_class.return_value
            .__enter__.return_value
        )

        client.validate.side_effect = [
            create_outcome(
                severity="error",
                code="required",
                message="Missing field",
            ),
            create_outcome(),
        ]

        manifest = execute_stage(
            storage,
            config,
        )

        assert client.validate.call_count == 2

    assert manifest.status == StageStatus.SUCCESS

    statistics = manifest.metadata["validation"]

    assert statistics["valid_count"] == 1
    assert statistics["invalid_count"] == 1
    assert statistics["conformance_rate"] == 50


def test_complete_validator_failure(
    storage,
    config,
):

    create_patient(storage, "patient-001")

    with patch(CLIENT_PATH) as client_class:

        client = (
            client_class.return_value
            .__enter__.return_value
        )

        client.validate.side_effect = (
            httpx.ConnectError(
                "Connection refused"
            )
        )

        with pytest.raises(
            ValidationStageError
        ):

            execute_stage(
                storage,
                config,
            )

    manifest = storage.read_manifest(
        Stage.VALIDATED
    )

    assert manifest["status"] == "FAILED"
    assert manifest["failure_count"] == 1


def test_invalid_operation_outcome(
    storage,
    config,
):

    create_patient(storage, "patient-001")

    with patch(CLIENT_PATH) as client_class:

        client = (
            client_class.return_value
            .__enter__.return_value
        )

        client.validate.return_value = {
            "resourceType": "OperationOutcome",
            "issue": [],
        }

        with pytest.raises(
            ValidationStageError
        ):

            execute_stage(
                storage,
                config,
            )

    result = storage.read_resource(
        Stage.VALIDATED,
        StorageArea.RESULTS,
        "patient-001",
    )

    assert result["status"] == "ERROR"


def test_existing_stage_not_overwritten(
    storage,
    config,
):

    storage.prepare_stage(
        Stage.VALIDATED
    )

    with pytest.raises(
        ValidationStageError
    ):

        execute_stage(
            storage,
            config,
        )


def test_empty_input(
    storage,
    config,
):

    with patch(CLIENT_PATH):

        manifest = execute_stage(
            storage,
            config,
        )

    assert manifest.input_count == 0
    assert manifest.status == StageStatus.SUCCESS

    assert manifest.metadata["validation"][
        "conformance_rate"
    ] is None
