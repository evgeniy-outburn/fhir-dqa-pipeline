
import argparse
import json
import logging
from pathlib import Path
from time import perf_counter

import yaml

from airflow.models import Connection

from fhir_dqa_pipeline.clients.fume import FumeClient
from fhir_dqa_pipeline.clients.validator import ValidatorClient
from fhir_dqa_pipeline.core.mapping_registry import (
    load_mapping_registry,
    resolve_mapping,
)
from fhir_dqa_pipeline.validation.outcome import (
    classify_outcome,
)


# ---------------------------------------------------------
# Configuration
# ---------------------------------------------------------

RUNS_DIR = Path("/data/runs")

CONFIG_FILE = Path(
    "/opt/airflow/project/config/pipeline.yaml"
)


# ---------------------------------------------------------
# Logging
# ---------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# Command-line arguments
# ---------------------------------------------------------

def parse_args() -> argparse.Namespace:

    parser = argparse.ArgumentParser(
        description="FHIR transformation and validation smoke test"
    )

    parser.add_argument(
        "--patient-file",
        type=Path,
        default=None,
        help="Path to a specific raw Patient JSON file",
    )

    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return exit code 2 for FHIR validation failures",
    )

    return parser.parse_args()


# ---------------------------------------------------------
# Configuration loading
# ---------------------------------------------------------

def load_pipeline_config() -> dict:

    with CONFIG_FILE.open(encoding="utf-8") as file:
        return yaml.safe_load(file)


def resolve_test_base_url(connection_id: str) -> str:
    """Resolve connections outside Airflow task execution."""

    connection = Connection.get_connection_from_secrets(
        connection_id
    )

    schema = connection.schema
    host = connection.host
    port = connection.port

    if schema not in ("http", "https"):
        raise ValueError(f"Unsupported schema: {schema}")

    if not host:
        raise ValueError(
            f"Missing host: {connection_id}"
        )

    url = f"{schema}://{host}"

    if port is not None:
        url = f"{url}:{port}"

    return url


# ---------------------------------------------------------
# Patient loading
# ---------------------------------------------------------

def find_patient_file() -> Path:
    """Select a Patient from existing Synthea runs."""

    files = list(
        RUNS_DIR.glob("*/01-raw/patients/*.json")
    )

    if not files:
        raise FileNotFoundError(
            f"No raw Patient files found in {RUNS_DIR}"
        )

    return max(
        files,
        key=lambda path: path.stat().st_mtime,
    )


def load_patient(patient_file: Path) -> dict:

    if not patient_file.is_file():
        raise FileNotFoundError(patient_file)

    with patient_file.open(encoding="utf-8") as file:
        patient = json.load(file)

    if not isinstance(patient, dict):
        raise ValueError("Expected a JSON object")

    if patient.get("resourceType") != "Patient":
        raise ValueError("Expected FHIR Patient")

    if not patient.get("id"):
        raise ValueError("Patient ID is missing")

    return patient


# ---------------------------------------------------------
# Integration test
# ---------------------------------------------------------

def run_smoke_test(
    patient_file: Path | None = None,
) -> dict:

    started_at = perf_counter()

    config = load_pipeline_config()
    registry = load_mapping_registry()

    # Step 1: Load raw Patient.

    patient_file = patient_file or find_patient_file()

    patient = load_patient(patient_file)

    source_id = patient["id"]

    logger.info("Source file: %s", patient_file)
    logger.info("Source Patient ID: %s", source_id)

    # Step 2: Resolve FUME mapping and connection.

    mapping = resolve_mapping("Patient")

    fume_id = mapping["fume_id"]

    fume_url = resolve_test_base_url(
        registry["connection_id"]
    )

    logger.info("FUME URL: %s", fume_url)
    logger.info("FUME mapping: %s", fume_id)

    # Step 3: Transform Patient.

    transformation_started = perf_counter()

    with FumeClient(
        base_url=fume_url,
        timeout=config["transformation"]["timeout_seconds"],
    ) as client:

        transformed = client.transform(
            fume_id=fume_id,
            resource=patient,
        )

    transformation_duration = (
        perf_counter() - transformation_started
    )

    target_id = transformed.get("id")

    logger.info(
        "Transformation completed in %.3f seconds",
        transformation_duration,
    )

    logger.info("Target Patient ID: %s", target_id)

    # Our mapping must preserve the source Patient ID.

    if target_id != source_id:
        raise ValueError(
            f"Patient ID changed: {source_id} -> {target_id}"
        )

    profiles = transformed.get("meta", {}).get(
        "profile",
        [],
    )

    logger.info("Target profiles: %s", profiles)

    # Step 4: Resolve validator connection.

    validation_config = config["validation"]

    validator_url = resolve_test_base_url(
        validation_config["connection_id"]
    )

    logger.info("Validator URL: %s", validator_url)

    # Step 5: Validate transformed Patient.

    validation_started = perf_counter()

    with ValidatorClient(
        base_url=validator_url,
        timeout=validation_config["timeout_seconds"],
    ) as client:

        outcome = client.validate(transformed)

    validation_duration = (
        perf_counter() - validation_started
    )

    # Step 6: Classify OperationOutcome.

    result = classify_outcome(outcome)

    logger.info(
        "Validation completed in %.3f seconds",
        validation_duration,
    )

    logger.info(
        "Validation status: %s",
        result.status,
    )

    # Step 7: Build integration report.

    return {
        "execution_status": "SUCCESS",
        "source_file": str(patient_file),
        "source_patient_id": source_id,
        "target_patient_id": target_id,
        "mapping_id": fume_id,
        "target_profiles": profiles,
        "transformation": {
            "status": "SUCCESS",
            "duration_seconds": round(
                transformation_duration, 3
            ),
        },
        "validation": {
            **result.model_dump(mode="json"),
            "duration_seconds": round(
                validation_duration, 3
            ),
        },
        "operation_outcome": outcome,
        "total_duration_seconds": round(
            perf_counter() - started_at, 3
        ),
    }


# ---------------------------------------------------------
# Entry point
# ---------------------------------------------------------

def main() -> int:

    args = parse_args()

    try:
        report = run_smoke_test(
            patient_file=args.patient_file
        )

        print(
            json.dumps(
                report,
                indent=2,
                ensure_ascii=False,
            )
        )

        if (
            args.strict
            and report["validation"]["valid"] is not True
        ):
            return 2

        return 0

    except Exception:
        logger.exception(
            "Integration smoke test failed"
        )

        return 1


if __name__ == "__main__":
    raise SystemExit(main())
