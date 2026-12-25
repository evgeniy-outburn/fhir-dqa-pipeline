
from __future__ import annotations

import json
import os
import re
import tempfile

from enum import StrEnum
from pathlib import Path
from typing import Any


class Stage(StrEnum):
    RAW = "01-raw"
    TRANSFORMED = "02-transformed"
    VALIDATED = "03-validated"
    LOADED = "04-loaded"


class StorageArea(StrEnum):
    PATIENTS = "patients"
    ERRORS = "errors"
    OUTCOMES = "outcomes"
    RESULTS = "results"


STAGE_AREAS = {
    Stage.RAW: (
        StorageArea.PATIENTS,
    ),
    Stage.TRANSFORMED: (
        StorageArea.PATIENTS,
        StorageArea.ERRORS,
    ),
    Stage.VALIDATED: (
        StorageArea.OUTCOMES,
        StorageArea.RESULTS,
        StorageArea.ERRORS,
    ),
    Stage.LOADED: (
        StorageArea.OUTCOMES,
        StorageArea.ERRORS,
    ),
}


def validate_path_component(value: str) -> str:
    """Validate a single filesystem path component."""

    if not re.fullmatch(r"[A-Za-z0-9._-]+", value):
        raise ValueError(
            f"Invalid path component: {value!r}"
        )

    if value in {".", ".."}:
        raise ValueError(
            f"Invalid path component: {value!r}"
        )

    return value


def read_json(path: Path) -> dict[str, Any]:
    """Read a JSON object from disk."""

    with path.open(
        mode="r",
        encoding="utf-8",
    ) as file:

        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError(
            f"Expected JSON object in {path}"
        )

    return data


def write_json_atomic(
    path: Path,
    data: dict[str, Any],
) -> None:
    """Write a JSON object using atomic replacement."""

    if not isinstance(data, dict):
        raise TypeError("Expected a JSON object")

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path: Path | None = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:

            temporary_path = Path(file.name)

            json.dump(
                data,
                file,
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )

            file.write("\n")
            file.flush()

            os.fsync(file.fileno())

        os.replace(
            temporary_path,
            path,
        )

    finally:
        if temporary_path is not None:
            temporary_path.unlink(
                missing_ok=True
            )


class RunStorage:
    """Filesystem storage for a single pipeline run."""

    def __init__(
        self,
        base_path: str | Path,
        run_key: str,
    ) -> None:

        self.base_path = Path(base_path)

        self.run_key = validate_path_component(
            run_key
        )

        self.run_dir = (
            self.base_path / self.run_key
        )

    def stage_dir(
        self,
        stage: Stage,
    ) -> Path:

        return self.run_dir / stage.value

    def area_dir(
        self,
        stage: Stage,
        area: StorageArea,
    ) -> Path:

        if area not in STAGE_AREAS[stage]:
            raise ValueError(
                f"Area {area} is not supported "
                f"for stage {stage}"
            )

        return (
            self.stage_dir(stage)
            / area.value
        )

    def prepare_stage(
        self,
        stage: Stage,
    ) -> Path:

        if stage == Stage.RAW:
            raise ValueError(
                "Raw storage is managed by "
                "the generation stage"
            )

        stage_path = self.stage_dir(stage)

        stage_path.mkdir(
            parents=True,
            exist_ok=True,
        )

        for area in STAGE_AREAS[stage]:

            self.area_dir(
                stage,
                area,
            ).mkdir(
                parents=True,
                exist_ok=True,
            )

        return stage_path

    def resource_path(
        self,
        stage: Stage,
        area: StorageArea,
        resource_id: str,
    ) -> Path:

        resource_id = validate_path_component(
            resource_id
        )

        return (
            self.area_dir(stage, area)
            / f"{resource_id}.json"
        )

    def list_resources(
        self,
        stage: Stage,
        area: StorageArea,
    ) -> list[Path]:

        directory = self.area_dir(
            stage,
            area,
        )

        if not directory.is_dir():
            raise FileNotFoundError(
                f"Storage directory does not exist: "
                f"{directory}"
            )

        return sorted(
            path
            for path in directory.glob("*.json")
            if path.is_file()
        )

    def read_resource(
        self,
        stage: Stage,
        area: StorageArea,
        resource_id: str,
    ) -> dict[str, Any]:

        return read_json(
            self.resource_path(
                stage,
                area,
                resource_id,
            )
        )

    def write_resource(
        self,
        stage: Stage,
        area: StorageArea,
        resource_id: str,
        resource: dict[str, Any],
    ) -> Path:

        if stage == Stage.RAW:
            raise ValueError(
                "Raw resources are read-only"
            )

        path = self.resource_path(
            stage,
            area,
            resource_id,
        )

        write_json_atomic(
            path,
            resource,
        )

        return path

    def manifest_path(
        self,
        stage: Stage | None = None,
    ) -> Path:

        directory = (
            self.run_dir
            if stage is None
            else self.stage_dir(stage)
        )

        return directory / "manifest.json"

    def read_manifest(
        self,
        stage: Stage | None = None,
    ) -> dict[str, Any]:

        return read_json(
            self.manifest_path(stage)
        )

    def write_manifest(
        self,
        manifest: dict[str, Any],
        stage: Stage | None = None,
    ) -> Path:

        if stage == Stage.RAW:
            raise ValueError(
                "Raw manifest is read-only"
            )

        path = self.manifest_path(stage)

        write_json_atomic(
            path,
            manifest,
        )

        return path

    def write_report(
        self,
        report: dict[str, Any],
    ) -> Path:

        path = self.run_dir / "report.json"

        write_json_atomic(
            path,
            report,
        )

        return path
