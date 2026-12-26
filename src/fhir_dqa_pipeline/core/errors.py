
from __future__ import annotations

from datetime import datetime, timezone

import httpx

from pydantic import BaseModel

from fhir_dqa_pipeline.core.retry import (
    RetryPolicy,
    extract_fume_error_code,
    is_retryable,
)

from fhir_dqa_pipeline.core.storage import Stage


class ResourceProcessingError(ValueError):
    """Invalid resource or transformation result."""


class ErrorRecord(BaseModel):

    source_patient_id: str
    stage: Stage

    status: str = "ERROR"

    error_type: str

    http_status: int | None = None

    message: str

    source_file: str

    retryable: bool = False

    timestamp: datetime


def classify_error(
    exception: Exception,
) -> str:

    if isinstance(
        exception,
        httpx.HTTPStatusError,
    ):

        fume_code = extract_fume_error_code(
            exception
        )

        if fume_code:
            return fume_code

        return (
            f"HTTP_{exception.response.status_code}"
        )

    if isinstance(
        exception,
        httpx.TimeoutException,
    ):
        return "TIMEOUT"

    if isinstance(
        exception,
        httpx.ConnectError,
    ):
        return "CONNECTION_ERROR"

    if isinstance(
        exception,
        httpx.RequestError,
    ):
        return "REQUEST_ERROR"

    if isinstance(
        exception,
        ValueError,
    ):
        return "INVALID_RESOURCE"

    return type(exception).__name__.upper()


def extract_error_message(
    exception: Exception,
) -> str:

    if isinstance(
        exception,
        httpx.HTTPStatusError,
    ):

        try:
            payload = exception.response.json()

        except ValueError:
            return str(exception)

        if isinstance(payload, dict):

            message = payload.get("message")

            if isinstance(message, str):
                return message

            if isinstance(message, dict):

                nested_message = message.get(
                    "message"
                )

                if isinstance(
                    nested_message,
                    str,
                ):
                    return nested_message

    return str(exception)


def build_error_record(
    exception: Exception,
    source_patient_id: str,
    source_file: str,
    stage: Stage,
    policy: RetryPolicy,
) -> ErrorRecord:

    http_status = None

    if isinstance(
        exception,
        httpx.HTTPStatusError,
    ):

        http_status = (
            exception.response.status_code
        )

    return ErrorRecord(
        source_patient_id=source_patient_id,
        stage=stage,
        error_type=classify_error(exception),
        http_status=http_status,
        message=extract_error_message(
            exception
        ),
        source_file=source_file,
        retryable=is_retryable(
            exception,
            policy,
        ),
        timestamp=datetime.now(
            timezone.utc
        ),
    )
