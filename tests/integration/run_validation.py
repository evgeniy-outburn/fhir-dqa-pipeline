
from __future__ import annotations

import argparse
import logging

from pathlib import Path

import yaml

from airflow.models import Connection

from fhir_dqa_pipeline.core.storage import (
    RunStorage,
)
from fhir_dqa_pipeline.tasks.validate_patients import (
    ValidationConfig,
    ValidationMode,
    validate_patients,
)


CONFIG_FILE = Path(
    "/opt/airflow/project/config/pipeline.yaml"
)


def parse_args():

    parser = argparse.ArgumentParser(
        description="Run batch FHIR validation"
    )

    parser.add_argument(
        "--run-key",
        required=True,
    )

    parser.add_argument(
        "--mode",
        choices=[
            mode.value
            for mode in ValidationMode
        ],
        default=None,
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

    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s "
            "%(levelname)s "
            "%(name)s - %(message)s"
        ),
    )

    args = parse_args()

    try:

        with CONFIG_FILE.open(
            encoding="utf-8"
        ) as file:

            pipeline_config = yaml.safe_load(
                file
            )

        config_data = dict(
            pipeline_config["validation"]
        )

        if args.mode is not None:

            config_data["mode"] = args.mode

        config = ValidationConfig.model_validate(
            config_data
        )

        base_url = None

        if config.mode != ValidationMode.OFF:

            base_url = resolve_test_base_url(
                config.connection_id
            )

        storage = RunStorage(
            base_path=pipeline_config[
                "storage"
            ]["base_path"],
            run_key=args.run_key,
        )

        manifest = validate_patients(
            storage=storage,
            base_url=base_url,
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
            "Batch validation failed"
        )

        return 1


if __name__ == "__main__":

    raise SystemExit(main())
