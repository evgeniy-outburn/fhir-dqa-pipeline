
import re

import httpx


class IrisFhirClient:

    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        timeout: float = 120,
    ):
        self._client = httpx.Client(
            base_url=base_url.rstrip("/") + "/",
            auth=httpx.BasicAuth(username, password),
            timeout=timeout,
            headers={
                "Accept": "application/fhir+json",
                "Content-Type": "application/fhir+json",
                "Prefer": "return=minimal",
            },
        )

    def metadata(self) -> dict:
        response = self._client.get("metadata")
        response.raise_for_status()

        return response.json()

    def verify_patient_support(self) -> None:
        capability = self.metadata()

        if capability.get("resourceType") != "CapabilityStatement":
            raise ValueError("Invalid FHIR CapabilityStatement")

        if capability.get("fhirVersion") != "4.0.1":
            raise ValueError("Expected FHIR R4 version 4.0.1")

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

                if (
                    "update" in interactions
                    and resource.get("updateCreate") is True
                ):
                    return

        raise ValueError(
            "IRIS does not advertise Patient updateCreate support"
        )

    def upsert_patient(self, resource: dict) -> dict:
        if resource.get("resourceType") != "Patient":
            raise ValueError("Expected Patient resource")

        resource_id = resource.get("id")

        if (
            not isinstance(resource_id, str)
            or not re.fullmatch(r"[A-Za-z0-9.-]{1,64}", resource_id)
            or resource_id in {".", ".."}
        ):
            raise ValueError("Invalid Patient ID")

        response = self._client.put(
            f"Patient/{resource_id}",
            json=resource,
        )

        response.raise_for_status()

        if response.status_code not in (200, 201):
            raise ValueError(
                f"Unexpected HTTP status: {response.status_code}"
            )

        return {
            "target_patient_id": resource_id,
            "http_status": response.status_code,
            "operation": (
                "CREATE"
                if response.status_code == 201
                else "UPDATE"
            ),
            "location": response.headers.get("Location"),
            "etag": response.headers.get("ETag"),
        }

    def close(self) -> None:
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
