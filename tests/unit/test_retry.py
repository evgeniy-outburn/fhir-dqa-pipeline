
from unittest.mock import Mock

import httpx
import pytest

from fhir_dqa_pipeline.core.retry import (
    RetryPolicy,
    calculate_delay,
    execute_with_retry,
    extract_fume_error_code,
    get_retry_after,
    is_retryable,
)


@pytest.fixture
def policy():

    return RetryPolicy(
        max_retries=3,
        base_delay_seconds=2,
        max_delay_seconds=30,
        jitter=False,
    )


def create_http_error(
    status_code,
    body=None,
    headers=None,
):

    request = httpx.Request(
        "POST",
        "http://test-service/Mapping/Patient",
    )

    response = httpx.Response(
        status_code=status_code,
        json=body or {},
        headers=headers,
        request=request,
    )

    return httpx.HTTPStatusError(
        message=f"HTTP {status_code}",
        request=request,
        response=response,
    )


def test_success_without_retry(policy):

    operation = Mock(
        return_value={"resourceType": "Patient"}
    )

    sleep = Mock()

    result = execute_with_retry(
        operation,
        policy,
        sleep=sleep,
    )

    assert result == {
        "resourceType": "Patient"
    }

    assert operation.call_count == 1

    sleep.assert_not_called()


def test_success_after_retry(policy):

    operation = Mock(
        side_effect=[
            httpx.ConnectError(
                "Connection refused"
            ),
            {"resourceType": "Patient"},
        ]
    )

    sleep = Mock()

    result = execute_with_retry(
        operation,
        policy,
        sleep=sleep,
    )

    assert result["resourceType"] == "Patient"

    assert operation.call_count == 2

    sleep.assert_called_once_with(2)


def test_retry_exhausted(policy):

    operation = Mock(
        side_effect=httpx.ConnectError(
            "Connection refused"
        )
    )

    sleep = Mock()

    with pytest.raises(httpx.ConnectError):

        execute_with_retry(
            operation,
            policy,
            sleep=sleep,
        )

    assert operation.call_count == 4
    assert sleep.call_count == 3

    delays = [
        call.args[0]
        for call in sleep.call_args_list
    ]

    assert delays == [2, 4, 8]


@pytest.mark.parametrize(
    "status_code",
    [400, 401, 403, 404, 422],
)
def test_permanent_http_errors(
    policy,
    status_code,
):

    error = create_http_error(
        status_code
    )

    assert not is_retryable(
        error,
        policy,
    )


@pytest.mark.parametrize(
    "status_code",
    [429, 503],
)
def test_retryable_http_errors(
    policy,
    status_code,
):

    error = create_http_error(
        status_code
    )

    assert is_retryable(
        error,
        policy,
    )


@pytest.mark.parametrize(
    "status_code",
    [500, 502, 504],
)
def test_ambiguous_http_errors(
    policy,
    status_code,
):

    error = create_http_error(
        status_code
    )

    assert not is_retryable(
        error,
        policy,
    )

    relaxed_policy = policy.model_copy(
        update={
            "retry_ambiguous_requests": True
        }
    )

    assert is_retryable(
        error,
        relaxed_policy,
    )


def test_fume_evaluation_error(policy):

    error = create_http_error(
        422,
        {
            "code": "F5111",
            "message": "Invalid dateTime",
        },
    )

    assert extract_fume_error_code(
        error
    ) == "F5111"

    assert not is_retryable(
        error,
        policy,
    )


def test_fume_syntax_error():

    policy = RetryPolicy(
        retry_ambiguous_requests=True
    )

    error = create_http_error(
        500,
        {
            "message": {
                "code": "F1011",
                "message": "Invalid FLASH syntax",
            }
        },
    )

    assert extract_fume_error_code(
        error
    ) == "F1011"

    assert not is_retryable(
        error,
        policy,
    )


def test_permanent_error_not_retried(policy):

    operation = Mock(
        side_effect=create_http_error(
            422,
            {"code": "F5111"},
        )
    )

    sleep = Mock()

    with pytest.raises(httpx.HTTPStatusError):

        execute_with_retry(
            operation,
            policy,
            sleep=sleep,
        )

    assert operation.call_count == 1

    sleep.assert_not_called()


def test_exponential_backoff(policy):

    assert [
        calculate_delay(i, policy)
        for i in range(1, 6)
    ] == [2, 4, 8, 16, 30]


def test_jitter():

    policy = RetryPolicy(
        jitter=True,
        base_delay_seconds=2,
    )

    for _ in range(100):

        delay = calculate_delay(
            2,
            policy,
        )

        assert 2 <= delay <= 4


def test_retry_after(policy):

    error = create_http_error(
        429,
        headers={"Retry-After": "10"},
    )

    assert get_retry_after(error) == 10

    operation = Mock(
        side_effect=[error, "success"]
    )

    sleep = Mock()

    assert execute_with_retry(
        operation,
        policy,
        sleep=sleep,
    ) == "success"

    sleep.assert_called_once_with(10)


def test_retry_after_exceeds_limit(policy):

    error = create_http_error(
        429,
        headers={"Retry-After": "120"},
    )

    operation = Mock(
        side_effect=error
    )

    sleep = Mock()

    with pytest.raises(httpx.HTTPStatusError):

        execute_with_retry(
            operation,
            policy,
            sleep=sleep,
        )

    assert operation.call_count == 1

    sleep.assert_not_called()


def test_read_timeout_conservative(policy):

    assert not is_retryable(
        httpx.ReadTimeout("Timeout"),
        policy,
    )


def test_read_timeout_relaxed():

    policy = RetryPolicy(
        retry_ambiguous_requests=True
    )

    assert is_retryable(
        httpx.ReadTimeout("Timeout"),
        policy,
    )


def test_non_http_exception_not_retried(policy):

    operation = Mock(
        side_effect=ValueError(
            "Invalid JSON response"
        )
    )

    sleep = Mock()

    with pytest.raises(ValueError):

        execute_with_retry(
            operation,
            policy,
            sleep=sleep,
        )

    assert operation.call_count == 1

    sleep.assert_not_called()


def test_zero_retries():

    policy = RetryPolicy(
        max_retries=0
    )

    operation = Mock(
        side_effect=httpx.ConnectError(
            "Connection refused"
        )
    )

    with pytest.raises(httpx.ConnectError):

        execute_with_retry(
            operation,
            policy,
        )

    assert operation.call_count == 1


def test_invalid_retry_policy():

    with pytest.raises(ValueError):

        RetryPolicy(
            base_delay_seconds=10,
            max_delay_seconds=5,
        )
