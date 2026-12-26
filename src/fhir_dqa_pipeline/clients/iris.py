
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Self

import httpx


FHIR_ID_PATTERN = re.compile(r"[A-Za-z0-9.-]{1,64}")


@dataclass(frozen=True, slots=True)
class UpsertResult:
    resource_type: str
    resource_id: str
    http_status: int
    operation: str
    location: str | None
    etag: str | None


class IrisFhirClient:

    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        timeout_seconds: float = 120,
    ) -> None:

        self._client = httpx.Client(
            base_url=base_url.rstrip("/") + "/",
            auth=httpx.BasicAuth(username, password),
            timeout=timeout_seconds,
            headers={
                "Accept": "application/fhir+json",
                "Content-Type": "application/fhir+json",
                "Prefer": "return=minimal",
            },
        )

    def metadata(self) -> dict[str, Any]:

        response = self._client.get("metadata")
        response.raise_for_status()

        capability = response.json()

        if (
            not isinstance(capability, dict)
            or capability.get("resourceType")
            != "CapabilityStatement"
        ):
            raise ValueError(
                "IRIS returned an invalid CapabilityStatement"
            )

        return capability

    def verify_patient_support(self) -> None:

        capability = self.metadata()

        if capability.get("fhirVersion") != "4.0.1":
            raise ValueError(
                "IRIS endpoint does not support FHIR R4"
            )

        for rest in capability.get("rest", []):

            if rest.get("mode") != "server":
                continue

            for resource in rest.get("resource", []):

                if resource.get("type") != "Patient":
                    continue

                interactions = {
                    item["code"]
                    for item in resource.get("interaction", [])
                }

                if "update" not in interactions:
                    raise ValueError(
                        "IRIS does not support Patient update"
                    )

                if resource.get("updateCreate") is not True:
                    raise ValueError(
                        "IRIS does not support Patient update-as-create"
                    )

                return

        raise ValueError(
            "IRIS does not support Patient resources"
        )

    @staticmethod
    def _validate_resource_id(resource_id: Any) -> str:

        if (
            not isinstance(resource_id, str)
            or not FHIR_ID_PATTERN.fullmatch(resource_id)
            or resource_id in {".", ".."}
        ):
            raise ValueError(
                f"Invalid FHIR resource ID: {resource_id!r}"
            )

        return resource_id

    def upsert_patient(
        self,
        patient: dict[str, Any],
    ) -> UpsertResult:

        if patient.get("resourceType") != "Patient":
            raise ValueError(
                "Expected a FHIR Patient resource"
            )

        patient_id = self._validate_resource_id(
            patient.get("id")
        )

        response = self._client.put(
            f"Patient/{patient_id}",
            json=patient,
        )

        response.raise_for_status()

        if response.status_code not in {200, 201}:
            raise ValueError(
                "Unexpected IRIS response status: "
                f"{response.status_code}"
            )

        return UpsertResult(
            resource_type="Patient",
            resource_id=patient_id,
            http_status=response.status_code,
            operation=(
                "CREATE"
                if response.status_code == 201
                else "UPDATE"
            ),
            location=response.headers.get("Location"),
            etag=response.headers.get("ETag"),
        )

    def read_patient(
        self,
        patient_id: str,
    ) -> dict[str, Any]:

        patient_id = self._validate_resource_id(patient_id)

        response = self._client.get(
            f"Patient/{patient_id}"
        )

        response.raise_for_status()

        patient = response.json()

        if (
            not isinstance(patient, dict)
            or patient.get("resourceType") != "Patient"
            or patient.get("id") != patient_id
        ):
            raise ValueError(
                "IRIS returned an unexpected Patient resource"
            )

        return patient

    def count_patients(self) -> int:

        response = self._client.get(
            "Patient",
            params={"_summary": "count"},
        )

        response.raise_for_status()

        bundle = response.json()

        if (
            not isinstance(bundle, dict)
            or bundle.get("resourceType") != "Bundle"
            or bundle.get("type") != "searchset"
        ):
            raise ValueError(
                "IRIS returned an invalid search Bundle"
            )

        total = bundle.get("total")

        if type(total) is not int or total < 0:
            raise ValueError(
                "IRIS search Bundle has no valid total"
            )

        return total

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()
