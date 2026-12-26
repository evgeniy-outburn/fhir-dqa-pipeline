import logging

import httpx

logger = logging.getLogger(__name__)


class FumeClient:

    def __init__(
        self,
        base_url: str,
        timeout: float = 60,
    ) -> None:

        self._client = httpx.Client(
            base_url=base_url,
            timeout=timeout,
            headers={
                "Accept": "application/json",
            },
        )

    def transform(
        self,
        fume_id: str,
        resource: dict,
    ) -> dict:

        logger.info(
            "Transforming %s/%s using mapping %s",
            resource.get("resourceType"),
            resource.get("id"),
            fume_id,
        )

        response = self._client.post(
            f"/Mapping/{fume_id}",
            json=resource,
        )

        if not response.is_success:

            logger.error(
                "FUME transformation failed. "
                "Mapping: %s, HTTP status: %s",
                fume_id,
                response.status_code,
            )

            logger.error(
                "FUME response: %s",
                response.text,
            )

            response.raise_for_status()

        result = response.json()

        if not isinstance(result, dict):
            raise ValueError(
                "FUME response must be a JSON object"
            )

        if result.get("resourceType") != resource.get(
            "resourceType"
        ):
            raise ValueError(
                "Unexpected FHIR resource type: "
                f"{result.get('resourceType')}"
            )

        return result

    def close(self) -> None:
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()