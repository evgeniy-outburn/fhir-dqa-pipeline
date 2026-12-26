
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
    write_json_atomic,
)

from fhir_dqa_pipeline.tasks.transform_patients import (
    TransformationConfig,
    TransformationStageError,
    transform_patients,
)


PROFILE = (
    "http://hdp.fhir.health.gov.il/"
    "StructureDefinition/il-hdp-patient"
)

MAPPING_ID = "PatientBaseSyntheaMapping"

CLIENT_PATH = (
    "fhir_dqa_pipeline.tasks."
    "transform_patients.FumeClient"
)


@pytest.fixture
def storage(tmp_path):

    result = RunStorage(
        base_path=tmp_path,
        run_key="test-run",
    )

    result.area_dir(
        Stage.RAW,
        StorageArea.PATIENTS,
    ).mkdir(parents=True)

    return result


@pytest.fixture
def config():

    return TransformationConfig(
        target_profile=PROFILE,
        retry={
            "max_retries": 0,
        },
    )


def create_source_patient(
    storage,
    patient_id,
):

    patient = {
        "resourceType": "Patient",
        "id": patient_id,
        "gender": "male",
        "birthDate": "1980-01-01",
    }

    path = storage.resource_path(
        Stage.RAW,
        StorageArea.PATIENTS,
        patient_id,
    )

    write_json_atomic(
        path,
        patient,
    )

    return patient


def create_transformed_patient(patient):

    return {
        **patient,
        "meta": {
            "profile": [
                f"{PROFILE}|0.6.0"
            ]
        },
    }


def create_http_error(
    status_code,
    code,
):

    request = httpx.Request(
        "POST",
        "http://fume/Mapping/Patient",
    )

    response = httpx.Response(
        status_code,
        request=request,
        json={
            "code": code,
            "message": "Test error",
        },
    )

    return httpx.HTTPStatusError(
        "FUME error",
        request=request,
        response=response,
    )


def execute_stage(storage, config):

    return transform_patients(
        storage=storage,
        base_url="http://fume",
        mapping_id=MAPPING_ID,
        config=config,
    )


def test_successful_transformation(
    storage,
    config,
):

    source = create_source_patient(
        storage,
        "patient-001",
    )

    expected = create_transformed_patient(
        source
    )

    with patch(CLIENT_PATH) as client_class:

        client = (
            client_class.return_value
            .__enter__.return_value
        )

        client.transform.return_value = (
            expected
        )

        manifest = execute_stage(
            storage,
            config,
        )

    assert manifest.status == StageStatus.SUCCESS

    assert manifest.input_count == 1
    assert manifest.success_count == 1

    actual = storage.read_resource(
        Stage.TRANSFORMED,
        StorageArea.PATIENTS,
        "patient-001",
    )

    assert actual == expected

    assert storage.read_resource(
        Stage.RAW,
        StorageArea.PATIENTS,
        "patient-001",
    ) == source


def test_partial_success(
    storage,
    config,
):

    first = create_source_patient(
        storage,
        "patient-001",
    )

    create_source_patient(
        storage,
        "patient-002",
    )

    with patch(CLIENT_PATH) as client_class:

        client = (
            client_class.return_value
            .__enter__.return_value
        )

        client.transform.side_effect = [
            create_transformed_patient(first),
            create_http_error(422, "F5111"),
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

    assert manifest.errors_by_type == {
        "F5111": 1
    }

    error = storage.read_resource(
        Stage.TRANSFORMED,
        StorageArea.ERRORS,
        "patient-002",
    )

    assert error["error_type"] == "F5111"
    assert error["http_status"] == 422
    assert error["retryable"] is False


def test_missing_target_profile(
    storage,
    config,
):

    source = create_source_patient(
        storage,
        "patient-001",
    )

    with patch(CLIENT_PATH) as client_class:

        client = (
            client_class.return_value
            .__enter__.return_value
        )

        client.transform.return_value = source

        with pytest.raises(
            TransformationStageError
        ):

            execute_stage(
                storage,
                config,
            )

    error = storage.read_resource(
        Stage.TRANSFORMED,
        StorageArea.ERRORS,
        "patient-001",
    )

    assert error["error_type"] == (
        "INVALID_RESOURCE"
    )


def test_changed_patient_id(
    storage,
    config,
):

    source = create_source_patient(
        storage,
        "patient-001",
    )

    transformed = create_transformed_patient(
        source
    )

    transformed["id"] = "different-id"

    with patch(CLIENT_PATH) as client_class:

        client = (
            client_class.return_value
            .__enter__.return_value
        )

        client.transform.return_value = (
            transformed
        )

        with pytest.raises(
            TransformationStageError
        ):

            execute_stage(
                storage,
                config,
            )

    manifest = storage.read_manifest(
        Stage.TRANSFORMED
    )

    assert manifest["failure_count"] == 1


def test_critical_mapping_error(
    storage,
    config,
):

    for patient_id in (
        "patient-001",
        "patient-002",
        "patient-003",
    ):

        create_source_patient(
            storage,
            patient_id,
        )

    with patch(CLIENT_PATH) as client_class:

        client = (
            client_class.return_value
            .__enter__.return_value
        )

        client.transform.side_effect = (
            create_http_error(500, "F1011")
        )

        with pytest.raises(
            TransformationStageError
        ):

            execute_stage(
                storage,
                config,
            )

        assert client.transform.call_count == 1

    manifest = storage.read_manifest(
        Stage.TRANSFORMED
    )

    assert manifest["status"] == "FAILED"
    assert manifest["input_count"] == 3
    assert manifest["failure_count"] == 1


def test_disabled_transformation(
    storage,
    config,
):

    create_source_patient(
        storage,
        "patient-001",
    )

    config.enabled = False

    with patch(CLIENT_PATH) as client_class:

        manifest = execute_stage(
            storage,
            config,
        )

        client_class.assert_not_called()

    assert manifest.status == StageStatus.SKIPPED
    assert manifest.skipped_count == 1


def test_existing_stage_not_overwritten(
    storage,
    config,
):

    storage.prepare_stage(
        Stage.TRANSFORMED
    )

    with pytest.raises(
        TransformationStageError
    ):

        execute_stage(
            storage,
            config,
        )


def test_filesystem_failure_aborts_stage(
    storage,
    config,
):

    source = create_source_patient(
        storage,
        "patient-001",
    )

    with patch(CLIENT_PATH) as client_class:

        client = (
            client_class.return_value
            .__enter__.return_value
        )

        client.transform.return_value = (
            create_transformed_patient(source)
        )

        with patch.object(
            storage,
            "write_resource",
            side_effect=OSError("Disk full"),
        ):

            with pytest.raises(OSError):

                execute_stage(
                    storage,
                    config,
                )

    manifest = storage.read_manifest(
        Stage.TRANSFORMED
    )

    assert manifest["status"] == "FAILED"
    assert manifest["success_count"] == 0
