
from __future__ import annotations

import logging
import random
import time

from collections.abc import Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import TypeVar

import httpx

from pydantic import BaseModel, Field, model_validator


logger = logging.getLogger(__name__)

T = TypeVar("T")


class RetryPolicy(BaseModel):

    max_retries: int = Field(default=3, ge=0, le=10)

    base_delay_seconds: float = Field(
        default=2,
        gt=0,
    )

    max_delay_seconds: float = Field(
        default=30,
        gt=0,
    )

    jitter: bool = True

    retry_ambiguous_requests: bool = False

    @model_validator(mode="after")
    def validate_delays(self) -> RetryPolicy:

        if self.max_delay_seconds < self.base_delay_seconds:
            raise ValueError(
                "Maximum delay cannot be smaller "
                "than base delay"
            )

        return self


PERMANENT_FUME_ERRORS = frozenset({
    "F1011",
    "F5111",
})

RETRYABLE_HTTP_STATUSES = frozenset({
    429,
    503,
})

AMBIGUOUS_HTTP_STATUSES = frozenset({
    500,
    502,
    504,
})


def extract_fume_error_code(
    exception: Exception,
) -> str | None:

    if not isinstance(
        exception,
        httpx.HTTPStatusError,
    ):
        return None

    try:
        payload = exception.response.json()

    except ValueError:
        return None

    if not isinstance(payload, dict):
        return None

    code = payload.get("code")

    if isinstance(code, str):
        return code

    message = payload.get("message")

    if isinstance(message, dict):

        code = message.get("code")

        if isinstance(code, str):
            return code

    return None


def is_retryable(
    exception: Exception,
    policy: RetryPolicy,
) -> bool:

    if isinstance(
        exception,
        httpx.HTTPStatusError,
    ):

        fume_code = extract_fume_error_code(
            exception
        )

        if fume_code in PERMANENT_FUME_ERRORS:
            return False

        status_code = (
            exception.response.status_code
        )

        if status_code in RETRYABLE_HTTP_STATUSES:
            return True

        if status_code in AMBIGUOUS_HTTP_STATUSES:

            return policy.retry_ambiguous_requests

        return False

    if isinstance(
        exception,
        (
            httpx.ConnectError,
            httpx.ConnectTimeout,
            httpx.PoolTimeout,
        ),
    ):
        return True

    if isinstance(
        exception,
        (
            httpx.ReadTimeout,
            httpx.WriteTimeout,
            httpx.ReadError,
            httpx.WriteError,
            httpx.RemoteProtocolError,
        ),
    ):
        return policy.retry_ambiguous_requests

    return False


def get_retry_after(
    exception: Exception,
) -> float | None:

    if not isinstance(
        exception,
        httpx.HTTPStatusError,
    ):
        return None

    value = exception.response.headers.get(
        "Retry-After"
    )

    if not value:
        return None

    value = value.strip()

    if value.isdigit():
        return float(value)

    try:
        retry_at = parsedate_to_datetime(value)

        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(
                tzinfo=timezone.utc
            )

        return max(
            0.0,
            (
                retry_at
                - datetime.now(timezone.utc)
            ).total_seconds(),
        )

    except (ValueError, TypeError, OverflowError):
        return None


def calculate_delay(
    retry_number: int,
    policy: RetryPolicy,
) -> float:

    if retry_number < 1:
        raise ValueError(
            "Retry number must be at least 1"
        )

    delay = min(
        policy.max_delay_seconds,
        policy.base_delay_seconds
        * 2 ** (retry_number - 1),
    )

    if policy.jitter:

        delay = random.uniform(
            delay / 2,
            delay,
        )

    return delay


def execute_with_retry(
    operation: Callable[[], T],
    policy: RetryPolicy,
    operation_name: str = "HTTP request",
    sleep: Callable[[float], None] = time.sleep,
) -> T:

    max_attempts = policy.max_retries + 1

    for attempt in range(
        1,
        max_attempts + 1,
    ):

        try:
            return operation()

        except httpx.HTTPError as exception:

            retryable = is_retryable(
                exception,
                policy,
            )

            if not retryable:
                raise

            if attempt >= max_attempts:
                raise

            delay = calculate_delay(
                retry_number=attempt,
                policy=policy,
            )

            retry_after = get_retry_after(
                exception
            )

            if retry_after is not None:

                if retry_after > policy.max_delay_seconds:

                    logger.warning(
                        "%s: Retry-After exceeds "
                        "configured maximum delay",
                        operation_name,
                    )

                    raise

                delay = max(delay, retry_after)

            logger.warning(
                "%s failed: %s. "
                "Attempt %d/%d. "
                "Retrying in %.2f seconds.",
                operation_name,
                type(exception).__name__,
                attempt,
                max_attempts,
                delay,
            )

            sleep(delay)

    raise RuntimeError(
        "Retry loop terminated unexpectedly"
    )
