from pathlib import Path

import yaml


CONFIG_FILE = Path(
    "/opt/airflow/project/config/fume_mappings.yaml"
)


def load_mapping_registry() -> dict:
    with CONFIG_FILE.open(encoding="utf-8") as file:
        return yaml.safe_load(file)["fume"]


def resolve_mapping(resource_type: str) -> dict:
    registry = load_mapping_registry()

    mappings = [
        mapping
        for mapping in registry["mappings"]
        if mapping["resource_type"] == resource_type
        and mapping.get("enabled", True)
    ]

    if not mappings:
        raise ValueError(
            f"No enabled mapping for {resource_type}"
        )

    if len(mappings) > 1:
        raise ValueError(
            f"Multiple enabled mappings for {resource_type}"
        )

    return mappings[0]