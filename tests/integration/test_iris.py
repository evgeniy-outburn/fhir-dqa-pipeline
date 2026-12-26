
import argparse
import json
from dataclasses import asdict
from pathlib import Path

from airflow.models import Connection

from fhir_dqa_pipeline.clients.iris import IrisFhirClient


def main() -> None:

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--patient-file",
        type=Path,
        required=True,
    )

    args = parser.parse_args()

    patient = json.loads(
        args.patient_file.read_text(encoding="utf-8")
    )

    connection = Connection.get_connection_from_secrets(
        "iris_fhir_api"
    )

    base_path = connection.extra_dejson["base_path"]

    base_url = (
        f"{connection.schema}://"
        f"{connection.host}:"
        f"{connection.port}"
        f"{base_path}"
    )

    if not connection.login or not connection.password:
        raise ValueError("IRIS credentials are missing")

    with IrisFhirClient(
        base_url=base_url,
        username=connection.login,
        password=connection.password,
    ) as client:

        client.verify_patient_support()

        print("FHIR capabilities: OK")

        count_before = client.count_patients()

        print("Patient count before:", count_before)

        first = client.upsert_patient(patient)

        print("First upsert:")
        print(json.dumps(asdict(first), indent=2))

        second = client.upsert_patient(patient)

        print("Second upsert:")
        print(json.dumps(asdict(second), indent=2))

        stored = client.read_patient(first.resource_id)

        assert stored["id"] == patient["id"]
        assert second.http_status == 200

        count_after = client.count_patients()

        print("Patient count after:", count_after)

        expected_count = (
            count_before + 1
            if first.http_status == 201
            else count_before
        )

        assert count_after == expected_count

        print("IRIS integration test PASSED")


if __name__ == "__main__":
    main()
