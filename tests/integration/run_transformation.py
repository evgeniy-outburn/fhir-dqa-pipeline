
from __future__ import annotations

import argparse
import logging

from pathlib import Path

import yaml

from airflow.models import Connection

from fhir_dqa_pipeline.core.mapping_registry import (
    load_mapping_registry,
    resolve_mapping,
)

from fhir_dqa_pipeline.core.storage import (
    RunStorage,
)

from fhir_dqa_pipeline.tasks.transform_patients import (
    TransformationConfig,
    transform_patients,
)


CONFIG_FILE = Path(
    "/opt/airflow/project/config/pipeline.yaml"
)


def parse_args():

    parser = argparse.ArgumentParser(
        description="Run batch FUME transformation"
    )

    parser.add_argument(
        "--run-key",
        required=True,
    )

    return parser.parse_args()


def resolve_test_base_url(
    connection_id: str,
) -> str:

    connection = (
        Connection.get_connection_from_secrets(
            connection_id
        )
    )

    if connection.schema not in {
        "http",
        "https",
    }:

        raise ValueError(
            "Unsupported connection schema"
        )

    if not connection.host:

        raise ValueError(
            "Connection host is missing"
        )

    url = (
        f"{connection.schema}://"
        f"{connection.host}"
    )

    if connection.port is not None:

        url = f"{url}:{connection.port}"

    return url


def main() -> int:

    args = parse_args()

    try:

        with CONFIG_FILE.open(
            encoding="utf-8"
        ) as file:

            pipeline_config = yaml.safe_load(
                file
            )

        config = (
            TransformationConfig.model_validate(
                pipeline_config["transformation"]
            )
        )

        registry = load_mapping_registry()

        mapping = resolve_mapping("Patient")

        mapping_id = mapping["fume_id"]

        base_url = resolve_test_base_url(
            registry["connection_id"]
        )

        storage = RunStorage(
            base_path=pipeline_config[
                "storage"
            ]["base_path"],
            run_key=args.run_key,
        )

        manifest = transform_patients(
            storage=storage,
            base_url=base_url,
            mapping_id=mapping_id,
            config=config,
        )

        print(
            manifest.model_dump_json(
                indent=2
            )
        )

        return 0

    except Exception:

        logging.exception(
            "Batch transformation failed"
        )

        return 1


if __name__ == "__main__":

    raise SystemExit(main())
