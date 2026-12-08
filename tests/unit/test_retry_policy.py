import asyncio

import pytest

from app.services.retry_policy import (
    RetryPolicy,
    ProviderFailure,
    classify_provider_error,
    run_with_retry,
)


class FakeProviderError(Exception):

    def __init__(self, status):
        self.code = status


def fast_policy(attempts=3):

    return RetryPolicy(
        max_attempts=attempts,
        total_timeout=1.0,
        attempt_timeout=0.1,
        initial_delay=0,
        max_delay=0,
        jitter=0,
    )


@pytest.mark.parametrize(
    "status, code, retry",
    [
        (400, "provider_invalid_request", False),
        (401, "provider_auth_failed", False),
        (403, "provider_auth_failed", False),
        (404, "provider_invalid_request", False),
        (429, "provider_rate_limited", False),
        (500, "provider_unavailable", True),
        (502, "provider_unavailable", True),
        (503, "provider_unavailable", True),
        (504, "provider_unavailable", True),
    ],
)
def test_status_classification(status, code, retry):

    failure = classify_provider_error(
        FakeProviderError(status)
    )

    assert failure.code == code
    assert failure.automatic_retry is retry


def test_timeout_classification():

    result = classify_provider_error(
        TimeoutError()
    )

    assert result.code == "provider_timeout"
    assert result.automatic_retry is True


def test_connection_classification():

    result = classify_provider_error(
        ConnectionError()
    )

    assert result.code == "provider_connection_failed"
    assert result.automatic_retry is True


def test_unknown_error_is_not_retryable():

    result = classify_provider_error(
        ValueError("private provider error")
    )

    assert result.code == "provider_invalid_response"
    assert result.automatic_retry is False

    assert "private provider error" not in str(result)


@pytest.mark.asyncio
async def test_success_without_retry():

    calls = 0

    async def operation():

        nonlocal calls

        calls += 1

        return "success"

    result = await run_with_retry(
        operation,
        fast_policy(),
    )

    assert result == "success"
    assert calls == 1


@pytest.mark.asyncio
async def test_transient_failure_recovers():

    calls = 0

    async def operation():

        nonlocal calls

        calls += 1

        if calls < 3:
            raise FakeProviderError(503)

        return "success"

    result = await run_with_retry(
        operation,
        fast_policy(),
    )

    assert result == "success"
    assert calls == 3


@pytest.mark.asyncio
async def test_auth_failure_not_retried():

    calls = 0

    async def operation():

        nonlocal calls

        calls += 1
        raise FakeProviderError(401)

    with pytest.raises(ProviderFailure) as error:

        await run_with_retry(
            operation,
            fast_policy(),
        )

    assert error.value.code == "provider_auth_failed"
    assert calls == 1


@pytest.mark.asyncio
async def test_rate_limit_not_retried():

    calls = 0

    async def operation():

        nonlocal calls

        calls += 1
        raise FakeProviderError(429)

    with pytest.raises(ProviderFailure):

        await run_with_retry(
            operation,
            fast_policy(),
        )

    assert calls == 1


@pytest.mark.asyncio
async def test_retry_limit():

    calls = 0

    async def operation():

        nonlocal calls

        calls += 1
        raise FakeProviderError(503)

    with pytest.raises(ProviderFailure):

        await run_with_retry(
            operation,
            fast_policy(),
        )

    assert calls == 3


@pytest.mark.asyncio
async def test_total_timeout():

    async def operation():
        await asyncio.sleep(5)

    with pytest.raises(ProviderFailure) as error:

        await run_with_retry(
            operation,
            RetryPolicy(
                total_timeout=0.02,
                attempt_timeout=0.02,
                initial_delay=0,
                max_delay=0,
                jitter=0,
            ),
        )

    assert error.value.code == "provider_timeout"


@pytest.mark.asyncio
async def test_cancelled_request_not_retried():

    calls = 0

    async def operation():

        nonlocal calls

        calls += 1

        raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):

        await run_with_retry(
            operation,
            fast_policy(),
        )

    assert calls == 1


def test_exponential_backoff():

    policy = RetryPolicy(
        initial_delay=1,
        max_delay=4,
        jitter=0,
    )

    assert policy.delay(1) == 1
    assert policy.delay(2) == 2
    assert policy.delay(3) == 4
    assert policy.delay(4) == 4


def test_invalid_retry_policy():

    with pytest.raises(ValueError):

        RetryPolicy(max_attempts=100)
