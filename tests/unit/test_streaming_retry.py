import asyncio

import pytest

from app.agent.gemini_stream_client import (
    GeminiStreamingClient,
)

from app.services.retry_policy import ProviderFailure

from app.agent import gemini_stream_client


@pytest.fixture
def client(monkeypatch):

    # 실제 API Key 및 외부 API 호출 없이 테스트
    client = GeminiStreamingClient.__new__(
        GeminiStreamingClient
    )

    client.timeout = 5.0

    async def no_wait(delay):
        return None

    monkeypatch.setattr(
        gemini_stream_client.asyncio,
        "sleep",
        no_wait,
    )

    return client


@pytest.mark.asyncio
async def test_retry_before_first_chunk(
    client, monkeypatch
):

    calls = 0

    async def stream(*args, **kwargs):

        nonlocal calls

        calls += 1

        if calls == 1:
            raise ConnectionError()

        yield "정상 답변"

    monkeypatch.setattr(
        client,
        "_stream_once",
        stream,
    )

    result = [
        text
        async for text in client.stream_answer(
            "instructions",
            [],
        )
    ]

    assert result == ["정상 답변"]
    assert calls == 2


@pytest.mark.asyncio
async def test_no_retry_after_first_chunk(
    client, monkeypatch
):

    calls = 0
    received = []

    async def stream(*args, **kwargs):

        nonlocal calls

        calls += 1

        yield "부분 답변"

        raise ConnectionError()

    monkeypatch.setattr(
        client,
        "_stream_once",
        stream,
    )

    with pytest.raises(ProviderFailure) as error:

        async for text in client.stream_answer(
            "instructions",
            [],
        ):

            received.append(text)

    assert received == ["부분 답변"]
    assert calls == 1

    assert error.value.code == (
        "partial_stream_failed"
    )


@pytest.mark.asyncio
async def test_stream_cancelled_without_retry(
    client, monkeypatch
):

    calls = 0

    async def stream(*args, **kwargs):

        nonlocal calls

        calls += 1

        raise asyncio.CancelledError()

        yield "unreachable"

    monkeypatch.setattr(
        client,
        "_stream_once",
        stream,
    )

    with pytest.raises(asyncio.CancelledError):

        async for _ in client.stream_answer(
            "instructions",
            [],
        ):
            pass

    assert calls == 1


@pytest.mark.asyncio
async def test_invalid_stream_not_retried(
    client, monkeypatch
):

    calls = 0

    async def stream(*args, **kwargs):

        nonlocal calls

        calls += 1

        raise ValueError("Invalid response")

        yield "unreachable"

    monkeypatch.setattr(
        client,
        "_stream_once",
        stream,
    )

    with pytest.raises(ProviderFailure) as error:

        async for _ in client.stream_answer(
            "instructions",
            [],
        ):
            pass

    assert calls == 1

    assert error.value.code == (
        "provider_invalid_response"
    )


@pytest.mark.asyncio
async def test_stream_closes_after_consumer_exit(
    client, monkeypatch
):

    from contextlib import aclosing

    closed = False

    async def stream(*args, **kwargs):

        nonlocal closed

        try:

            yield "first"
            yield "second"

        finally:

            closed = True

    monkeypatch.setattr(
        client,
        "_stream_once",
        stream,
    )

    async with aclosing(
        client.stream_answer(
            "instructions",
            [],
        )
    ) as response:

        assert await anext(response) == "first"

    assert closed
