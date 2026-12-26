
import json
import logging
import re
from pathlib import Path

import httpx
import yaml


# ---------------------------------------------------------
# Configuration
# ---------------------------------------------------------

PROJECT_ROOT = Path("/project")

CONFIG_DIR = PROJECT_ROOT / "config"

CONNECTIONS_FILE = CONFIG_DIR / "connections.json"

MAPPINGS_CONFIG_FILE = CONFIG_DIR / "fume_mappings.yaml"

FUME_ID_PATTERN = re.compile(r"[A-Za-z0-9]+")


# ---------------------------------------------------------
# Logging
# ---------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# Configuration loading
# ---------------------------------------------------------

def load_connections() -> dict:
    """Load external service connection definitions."""

    with CONNECTIONS_FILE.open(encoding="utf-8") as file:
        return json.load(file)


def load_mapping_config() -> dict:
    """Load FUME mapping deployment configuration."""

    with MAPPINGS_CONFIG_FILE.open(encoding="utf-8") as file:
        return yaml.safe_load(file)["fume"]


def resolve_connection(connection_id: str) -> dict:
    """Resolve a connection by its identifier."""

    connections = load_connections()

    if connection_id not in connections:
        raise ValueError(
            f"Connection not found: {connection_id}"
        )

    return connections[connection_id]


def build_base_url(connection: dict) -> str:
    """Build an HTTP base URL from a connection definition."""

    schema = connection["schema"]
    host = connection["host"]
    port = connection.get("port")

    if schema not in ("http", "https"):
        raise ValueError(
            f"Unsupported HTTP schema: {schema}"
        )

    if not isinstance(host, str) or not host.strip():
        raise ValueError("Connection host is empty")

    url = f"{schema}://{host}"

    if port is not None:
        url = f"{url}:{port}"

    return url


# ---------------------------------------------------------
# Mapping registry validation
# ---------------------------------------------------------

def validate_mappings(mappings: list[dict]) -> None:
    """Validate FUME mapping identifiers."""

    registered_ids: set[str] = set()

    for mapping in mappings:

        fume_id = mapping["fume_id"]

        if not isinstance(fume_id, str):
            raise ValueError(
                "FUME ID must be a string"
            )

        if not FUME_ID_PATTERN.fullmatch(fume_id):
            raise ValueError(
                f"Invalid FUME ID: {fume_id!r}. "
                "Only letters and digits are allowed."
            )

        if fume_id in registered_ids:
            raise ValueError(
                f"Duplicate FUME ID: {fume_id}"
            )

        registered_ids.add(fume_id)

    logger.info(
        "Mapping registry validated: %s mappings",
        len(registered_ids),
    )


# ---------------------------------------------------------
# Mapping file preparation
# ---------------------------------------------------------

def load_mapping_content(mapping: dict) -> bytes:
    """Read and validate a mapping source file."""

    fume_id = mapping["fume_id"]

    mapping_file = (
        PROJECT_ROOT / mapping["file"]
    ).resolve()

    mappings_root = (
        PROJECT_ROOT / "mappings"
    ).resolve()

    if not mapping_file.is_relative_to(mappings_root):
        raise ValueError(
            f"Invalid mapping file location: {mapping_file}"
        )

    if not mapping_file.is_file():
        raise FileNotFoundError(
            f"Mapping file not found [{fume_id}]: "
            f"{mapping_file}"
        )

    content = mapping_file.read_bytes()

    if not content.strip():
        raise ValueError(
            f"Mapping file is empty [{fume_id}]: "
            f"{mapping_file}"
        )

    # Ensure that the mapping contains valid UTF-8 text.
    content.decode("utf-8")

    return content


def prepare_mappings(
    mappings: list[dict],
) -> list[tuple[dict, bytes]]:
    """Prepare all enabled mappings before deployment."""

    prepared: list[tuple[dict, bytes]] = []

    for mapping in mappings:

        fume_id = mapping["fume_id"]
        description = mapping["description"]

        if not mapping.get("enabled", True):

            logger.info(
                "Skipping mapping [%s] %s",
                fume_id,
                description,
            )

            continue

        content = load_mapping_content(mapping)

        prepared.append((mapping, content))

        logger.info(
            "Mapping prepared [%s], size=%s bytes",
            fume_id,
            len(content),
        )

    return prepared


# ---------------------------------------------------------
# HTTP response handling
# ---------------------------------------------------------

def get_error_message(response: httpx.Response) -> str:
    """Extract an error message from a FUME response."""

    try:
        payload = response.json()

        if isinstance(payload, dict):
            message = payload.get("message")

            if isinstance(message, str) and message.strip():
                return message

    except ValueError:
        pass

    return response.text or response.reason_phrase


# ---------------------------------------------------------
# Mapping deployment
# ---------------------------------------------------------

def deploy_mapping(
    client: httpx.Client,
    mapping: dict,
    content: bytes,
    content_type: str,
) -> None:
    """Deploy a single mapping to FUME."""

    fume_id = mapping["fume_id"]
    description = mapping["description"]

    endpoint = f"/Mapping/{fume_id}"

    logger.info(
        "Deploying mapping [%s] %s",
        fume_id,
        description,
    )

    response = client.put(
        endpoint,
        content=content,
        headers={
            "Content-Type": content_type,
        },
    )

    if not response.is_success:

        message = get_error_message(response)

        raise RuntimeError(
            f"Deployment failed [{fume_id}]. "
            f"HTTP {response.status_code}: {message}"
        )

    logger.info(
        "Mapping deployed [%s], HTTP %s",
        fume_id,
        response.status_code,
    )


# ---------------------------------------------------------
# Deployment verification
# ---------------------------------------------------------

def verify_deployment(
    client: httpx.Client,
    fume_id: str,
) -> None:
    """Verify that a deployed mapping exists in FUME."""

    endpoint = f"/Mapping/{fume_id}"

    logger.info(
        "Verifying deployment [%s]",
        fume_id,
    )

    response = client.get(endpoint)

    if response.status_code == 404:

        message = get_error_message(response)

        raise RuntimeError(
            f"Deployment verification failed [{fume_id}]. "
            f"HTTP 404: {message}"
        )

    if response.status_code != 200:

        message = get_error_message(response)

        raise RuntimeError(
            f"Deployment verification failed [{fume_id}]. "
            f"HTTP {response.status_code}: {message}"
        )

    logger.info(
        "Deployment verified [%s], HTTP %s",
        fume_id,
        response.status_code,
    )


# ---------------------------------------------------------
# Deployment orchestration
# ---------------------------------------------------------

def deploy_mappings() -> None:
    """Load, validate, deploy and verify enabled mappings."""

    config = load_mapping_config()

    mappings = config["mappings"]

    # Validate the complete mapping registry.

    validate_mappings(mappings)

    # Prepare all enabled mapping files before HTTP requests.

    prepared_mappings = prepare_mappings(mappings)

    skipped = len(mappings) - len(prepared_mappings)

    if not prepared_mappings:

        logger.info(
            "No enabled mappings to deploy. "
            "Total=%s, Skipped=%s",
            len(mappings),
            skipped,
        )

        return

    # Resolve the FUME connection.

    connection = resolve_connection(
        config["connection_id"]
    )

    base_url = build_base_url(connection)

    timeout = config["timeout_seconds"]

    content_type = config["content_type"]

    logger.info("Starting FUME mapping deployment")

    logger.info(
        "Connection ID: %s",
        config["connection_id"],
    )

    logger.info("FUME URL: %s", base_url)

    logger.info(
        "Mappings to deploy: %s",
        len(prepared_mappings),
    )

    deployed = 0
    verified = 0

    with httpx.Client(
        base_url=base_url,
        timeout=timeout,
    ) as client:

        for mapping, content in prepared_mappings:

            fume_id = mapping["fume_id"]

            # Step 1: Deploy mapping using PUT.

            deploy_mapping(
                client=client,
                mapping=mapping,
                content=content,
                content_type=content_type,
            )

            deployed += 1

            # Step 2: Verify mapping using GET.

            verify_deployment(
                client=client,
                fume_id=fume_id,
            )

            verified += 1

    logger.info(
        "Deployment completed. "
        "Total=%s, Deployed=%s, Verified=%s, Skipped=%s",
        len(mappings),
        deployed,
        verified,
        skipped,
    )


# ---------------------------------------------------------
# Entry point
# ---------------------------------------------------------

def main() -> int:
    """Application entry point."""

    try:
        deploy_mappings()
        return 0

    except Exception:
        logger.exception(
            "FUME mapping deployment failed"
        )

        return 1


if __name__ == "__main__":
    raise SystemExit(main())
