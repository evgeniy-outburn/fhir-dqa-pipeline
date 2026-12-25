
import pytest

from fhir_dqa_pipeline.core.storage import (
    RunStorage,
    Stage,
    StorageArea,
    read_json,
    write_json_atomic,
)


@pytest.fixture
def storage(tmp_path):
    return RunStorage(
        base_path=tmp_path,
        run_key="synthea-test-001",
    )


def test_run_directory(storage, tmp_path):

    assert storage.run_dir == (
        tmp_path / "synthea-test-001"
    )


def test_prepare_transformed_stage(storage):

    storage.prepare_stage(
        Stage.TRANSFORMED
    )

    assert storage.area_dir(
        Stage.TRANSFORMED,
        StorageArea.PATIENTS,
    ).is_dir()

    assert storage.area_dir(
        Stage.TRANSFORMED,
        StorageArea.ERRORS,
    ).is_dir()


def test_prepare_validated_stage(storage):

    storage.prepare_stage(
        Stage.VALIDATED
    )

    for area in (
        StorageArea.OUTCOMES,
        StorageArea.RESULTS,
        StorageArea.ERRORS,
    ):
        assert storage.area_dir(
            Stage.VALIDATED,
            area,
        ).is_dir()


def test_write_and_read_patient(storage):

    patient = {
        "resourceType": "Patient",
        "id": "patient-001",
        "name": [
            {
                "family": "כהן",
                "given": ["דוד"],
            }
        ],
    }

    path = storage.write_resource(
        Stage.TRANSFORMED,
        StorageArea.PATIENTS,
        "patient-001",
        patient,
    )

    assert path.is_file()

    actual = storage.read_resource(
        Stage.TRANSFORMED,
        StorageArea.PATIENTS,
        "patient-001",
    )

    assert actual == patient


def test_list_resources(storage):

    for resource_id in (
        "patient-002",
        "patient-001",
    ):
        storage.write_resource(
            Stage.TRANSFORMED,
            StorageArea.PATIENTS,
            resource_id,
            {
                "resourceType": "Patient",
                "id": resource_id,
            },
        )

    files = storage.list_resources(
        Stage.TRANSFORMED,
        StorageArea.PATIENTS,
    )

    assert [file.stem for file in files] == [
        "patient-001",
        "patient-002",
    ]


def test_missing_directory(storage):

    with pytest.raises(FileNotFoundError):

        storage.list_resources(
            Stage.RAW,
            StorageArea.PATIENTS,
        )


def test_invalid_storage_area(storage):

    with pytest.raises(ValueError):

        storage.area_dir(
            Stage.RAW,
            StorageArea.OUTCOMES,
        )


@pytest.mark.parametrize(
    "resource_id",
    [
        "../patient",
        "../../patient",
        "folder/patient",
        "folder\\patient",
        "..",
        "",
    ],
)
def test_invalid_resource_id(
    storage,
    resource_id,
):

    with pytest.raises(ValueError):

        storage.resource_path(
            Stage.TRANSFORMED,
            StorageArea.PATIENTS,
            resource_id,
        )


def test_raw_storage_is_read_only(storage):

    with pytest.raises(ValueError):

        storage.write_resource(
            Stage.RAW,
            StorageArea.PATIENTS,
            "patient-001",
            {"resourceType": "Patient"},
        )


def test_raw_manifest_is_read_only(storage):

    with pytest.raises(ValueError):

        storage.write_manifest(
            {"status": "SUCCESS"},
            Stage.RAW,
        )


def test_write_stage_manifest(storage):

    manifest = {
        "input_count": 10,
        "success_count": 9,
        "failure_count": 1,
    }

    storage.write_manifest(
        manifest,
        Stage.TRANSFORMED,
    )

    assert storage.read_manifest(
        Stage.TRANSFORMED
    ) == manifest


def test_write_run_report(storage):

    report = {
        "status": "SUCCESS",
        "patient_count": 10,
    }

    path = storage.write_report(report)

    assert read_json(path) == report


def test_atomic_replacement(tmp_path):

    path = tmp_path / "patient.json"

    write_json_atomic(
        path,
        {"version": 1},
    )

    write_json_atomic(
        path,
        {"version": 2},
    )

    assert read_json(path) == {
        "version": 2
    }

    assert not list(
        tmp_path.glob("*.tmp")
    )


def test_failed_write_preserves_original(tmp_path):

    path = tmp_path / "patient.json"

    write_json_atomic(
        path,
        {"version": 1},
    )

    with pytest.raises(TypeError):

        write_json_atomic(
            path,
            {"invalid": object()},
        )

    assert read_json(path) == {
        "version": 1
    }

    assert not list(
        tmp_path.glob("*.tmp")
    )
