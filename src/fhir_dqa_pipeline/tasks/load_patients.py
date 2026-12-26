
import httpx

from fhir_dqa_pipeline.clients.iris import IrisFhirClient
from fhir_dqa_pipeline.core.manifest import (
    StageManifest,
    StageTracker,
)
from fhir_dqa_pipeline.core.storage import (
    RunStorage,
    Stage,
    StorageArea,
    read_json,
)


VALID_STATUSES = {
    "PASS",
    "PASS_WITH_INFORMATION",
    "PASS_WITH_WARNINGS",
}


def load_patients(
    storage: RunStorage,
    client: IrisFhirClient,
) -> StageManifest:

    patients = storage.list_resources(
        Stage.TRANSFORMED,
        StorageArea.PATIENTS,
    )

    client.verify_patient_support()

    if storage.stage_dir(Stage.LOADED).exists():
        raise RuntimeError("Loading stage already exists")

    storage.prepare_stage(Stage.LOADED)

    tracker = StageTracker(
        storage=storage,
        stage=Stage.LOADED,
        resource_type="Patient",
        input_count=len(patients),
    )

    tracker.save()

    try:
        for patient_file in patients:

            source_id = patient_file.stem

            result = {
                "source_patient_id": source_id,
                "resource_type": "Patient",
            }

            validation_path = storage.resource_path(
                Stage.VALIDATED,
                StorageArea.RESULTS,
                source_id,
            )

            if validation_path.exists():
                validation = read_json(validation_path)
            else:
                validation = {}

            validation_status = validation.get(
                "status",
                "MISSING",
            )

            result["validation_status"] = validation_status

            if (
                validation_status not in VALID_STATUSES
                or validation.get("valid") is not True
            ):
                result["status"] = "SKIPPED"
                result["reason"] = "Not successfully validated"

                storage.write_resource(
                    Stage.LOADED,
                    StorageArea.OUTCOMES,
                    source_id,
                    result,
                )

                tracker.record_skipped()
                continue

            try:
                patient = read_json(patient_file)

                response = client.upsert_patient(patient)

                result.update(response)
                result["status"] = "LOADED"

            except (httpx.HTTPError, ValueError) as exc:

                result["status"] = "ERROR"
                result["error_type"] = type(exc).__name__
                result["message"] = str(exc)

                if isinstance(exc, httpx.HTTPStatusError):
                    result["http_status"] = (
                        exc.response.status_code
                    )

                storage.write_resource(
                    Stage.LOADED,
                    StorageArea.ERRORS,
                    source_id,
                    result,
                )

                storage.write_resource(
                    Stage.LOADED,
                    StorageArea.OUTCOMES,
                    source_id,
                    result,
                )

                tracker.record_failure(type(exc).__name__)

                if result.get("http_status") in {
                    401, 403, 404, 405
                }:
                    raise

                continue

            storage.write_resource(
                Stage.LOADED,
                StorageArea.OUTCOMES,
                source_id,
                result,
            )

            tracker.record_success()

    except Exception as exc:
        tracker.abort(str(exc))
        raise

    manifest = tracker.finalize()

    if manifest.failure_count:
        raise RuntimeError(
            f"Loading failed for "
            f"{manifest.failure_count} Patients"
        )

    return manifest
