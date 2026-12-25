
import pytest

from fhir_dqa_pipeline.core.manifest import (
    StageStatus,
    StageTracker,
)

from fhir_dqa_pipeline.core.storage import (
    RunStorage,
    Stage,
)


@pytest.fixture
def storage(tmp_path):

    return RunStorage(
        base_path=tmp_path,
        run_key="test-run",
    )


def create_tracker(storage, input_count):

    return StageTracker(
        storage=storage,
        stage=Stage.TRANSFORMED,
        resource_type="Patient",
        input_count=input_count,
    )


def test_initial_status(storage):

    tracker = create_tracker(storage, 10)

    assert (
        tracker.manifest.status
        == StageStatus.RUNNING
    )

    assert tracker.manifest.input_count == 10
    assert tracker.manifest.processed_count == 0
    assert tracker.manifest.remaining_count == 10


def test_successful_stage(storage):

    tracker = create_tracker(storage, 2)

    tracker.record_success()
    tracker.record_success()

    manifest = tracker.finalize()

    assert manifest.status == StageStatus.SUCCESS
    assert manifest.success_count == 2
    assert manifest.failure_count == 0
    assert manifest.remaining_count == 0
    assert manifest.execution_success_rate == 100


def test_partial_success(storage):

    tracker = create_tracker(storage, 3)

    tracker.record_success()
    tracker.record_success()
    tracker.record_failure("HTTP_422")

    manifest = tracker.finalize()

    assert (
        manifest.status
        == StageStatus.PARTIAL_SUCCESS
    )

    assert manifest.success_count == 2
    assert manifest.failure_count == 1

    assert manifest.errors_by_type == {
        "HTTP_422": 1
    }

    assert manifest.execution_success_rate == 66.67


def test_failed_stage(storage):

    tracker = create_tracker(storage, 2)

    tracker.record_failure("TIMEOUT")
    tracker.record_failure("TIMEOUT")

    manifest = tracker.finalize()

    assert manifest.status == StageStatus.FAILED

    assert manifest.errors_by_type == {
        "TIMEOUT": 2
    }


def test_skipped_stage(storage):

    tracker = create_tracker(storage, 2)

    tracker.record_skipped()
    tracker.record_skipped()

    manifest = tracker.finalize()

    assert manifest.status == StageStatus.SKIPPED
    assert manifest.skipped_count == 2

    assert (
        manifest.execution_success_rate
        is None
    )


def test_empty_stage(storage):

    tracker = create_tracker(storage, 0)

    manifest = tracker.finalize()

    assert manifest.status == StageStatus.SUCCESS
    assert manifest.processed_count == 0


def test_incomplete_stage(storage):

    tracker = create_tracker(storage, 3)

    tracker.record_success()

    with pytest.raises(RuntimeError):

        tracker.finalize()


def test_counter_overflow(storage):

    tracker = create_tracker(storage, 1)

    tracker.record_success()

    with pytest.raises(RuntimeError):

        tracker.record_success()


def test_abort_stage(storage):

    tracker = create_tracker(storage, 10)

    tracker.record_success()

    manifest = tracker.abort(
        "Configuration error"
    )

    assert manifest.status == StageStatus.FAILED
    assert manifest.success_count == 1
    assert manifest.remaining_count == 9

    assert manifest.metadata[
        "abort_reason"
    ] == "Configuration error"


def test_manifest_persistence(storage):

    tracker = create_tracker(storage, 1)

    tracker.set_metadata(
        "mapping_id",
        "PatientBaseSyntheaMapping",
    )

    tracker.record_success()
    tracker.finalize()

    manifest = storage.read_manifest(
        Stage.TRANSFORMED
    )

    assert manifest["status"] == "SUCCESS"
    assert manifest["success_count"] == 1

    assert manifest["metadata"][
        "mapping_id"
    ] == "PatientBaseSyntheaMapping"


def test_finalized_stage_is_immutable_via_tracker(
    storage,
):

    tracker = create_tracker(storage, 1)

    tracker.record_success()
    tracker.finalize()

    with pytest.raises(RuntimeError):

        tracker.record_failure("TIMEOUT")
