
import logging

import httpx


logger = logging.getLogger(__name__)


class ValidatorClient:
    """REST client for the FHIR validation service."""

    def __init__(
        self,
        base_url: str,
        timeout: float = 120,
    ) -> None:

        self._client = httpx.Client(
            base_url=base_url,
            timeout=timeout,
            headers={
                "Accept": "application/json",
            },
        )

    def validate(
        self,
        resource: dict,
    ) -> dict:
        """Submit a FHIR resource for validation."""

        resource_type = resource.get("resourceType")
        resource_id = resource.get("id")

        logger.debug(
            "Validating %s/%s",
            resource_type,
            resource_id,
        )

        response = self._client.post(
            "/validate",
            json=resource,
        )

        # HTTP errors indicate API execution failures.
        response.raise_for_status()

        if response.status_code != 200:
            raise ValueError(
                f"Unexpected validator HTTP status: "
                f"{response.status_code}"
            )

        # HTTP 200 does not mean the resource is valid.
        outcome = response.json()

        if not isinstance(outcome, dict):
            raise ValueError(
                "Validator response must be a JSON object"
            )

        if outcome.get("resourceType") != "OperationOutcome":
            raise ValueError(
                "Expected FHIR OperationOutcome"
            )

        return outcome

    def close(self) -> None:
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
