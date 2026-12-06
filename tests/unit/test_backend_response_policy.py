import httpx
import pytest

from app.clients.backend_response_policy import (
    validate_response_headers,
    read_bounded_response,
    decode_backend_json,
)

from app.clients.exceptions import (
    BarofitResponseError,
)


ENDPOINT = "user_profile"
LIMIT = 1024


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Content-Encoding": "identity"},
        {"Content-Encoding": "IDENTITY"},
        {"Content-Length": "10"},
    ],
)
def test_valid_response_headers(headers):

    validate_response_headers(
        httpx.Headers(headers),
        LIMIT,
        ENDPOINT,
    )


@pytest.mark.parametrize(
    "encoding",
    [
        "gzip",
        "deflate",
        "br",
        "zstd",
        "gzip, identity",
        "",
    ],
)
def test_compressed_response_rejected(encoding):

    headers = httpx.Headers({
        "Content-Encoding": encoding,
    })

    with pytest.raises(BarofitResponseError):

        validate_response_headers(
            headers,
            LIMIT,
            ENDPOINT,
        )


def test_duplicate_encoding_rejected():

    headers = httpx.Headers([
        ("Content-Encoding", "identity"),
        ("Content-Encoding", "identity"),
    ])

    with pytest.raises(BarofitResponseError):

        validate_response_headers(
            headers,
            LIMIT,
            ENDPOINT,
        )


@pytest.mark.parametrize(
    "length",
    [
        "-1",
        "+1",
        "1.5",
        "abc",
        "1, 1",
        "",
        "999999999999999999999999",
    ],
)
def test_invalid_content_length(length):

    headers = httpx.Headers({
        "Content-Length": length,
    })

    with pytest.raises(BarofitResponseError):

        validate_response_headers(
            headers,
            LIMIT,
            ENDPOINT,
        )


def test_duplicate_content_length():

    headers = httpx.Headers([
        ("Content-Length", "10"),
        ("Content-Length", "10"),
    ])

    with pytest.raises(BarofitResponseError):

        validate_response_headers(
            headers,
            LIMIT,
            ENDPOINT,
        )


def test_declared_size_limit():

    headers = httpx.Headers({
        "Content-Length": str(LIMIT + 1),
    })

    with pytest.raises(BarofitResponseError):

        validate_response_headers(
            headers,
            LIMIT,
            ENDPOINT,
        )


def test_conflicting_framing_headers():

    headers = httpx.Headers({
        "Content-Length": "10",
        "Transfer-Encoding": "chunked",
    })

    with pytest.raises(BarofitResponseError):

        validate_response_headers(
            headers,
            LIMIT,
            ENDPOINT,
        )


class MockResponseStream(httpx.AsyncByteStream):

    def __init__(self, chunks):

        self.chunks = chunks
        self.read_count = 0
        self.closed = False

    async def __aiter__(self):

        for chunk in self.chunks:

            self.read_count += 1

            yield chunk

    async def aclose(self):

        self.closed = True


@pytest.mark.asyncio
async def test_raw_stream_response():

    stream = MockResponseStream([
        b'{"score":',
        b'80}',
    ])

    response = httpx.Response(
        200,
        stream=stream,
    )

    try:

        result = await read_bounded_response(
            response,
            LIMIT,
            ENDPOINT,
        )

        assert result == b'{"score":80}'

    finally:

        await response.aclose()

    assert stream.closed


@pytest.mark.asyncio
async def test_stream_size_limit():

    stream = MockResponseStream([
        b"a" * 600,
        b"a" * 600,
        b"a" * 600,
    ])

    response = httpx.Response(
        200,
        stream=stream,
    )

    try:

        with pytest.raises(BarofitResponseError):

            await read_bounded_response(
                response,
                LIMIT,
                ENDPOINT,
            )

    finally:

        await response.aclose()

    # 초과한 시점에서 이후 응답 읽기 중단
    assert stream.read_count == 2
    assert stream.closed


@pytest.mark.asyncio
async def test_compression_rejected_before_reading():

    stream = MockResponseStream([
        b"compressed-data",
    ])

    response = httpx.Response(
        200,
        headers={
            "Content-Encoding": "gzip",
        },
        stream=stream,
    )

    try:

        with pytest.raises(BarofitResponseError):

            await read_bounded_response(
                response,
                LIMIT,
                ENDPOINT,
            )

    finally:

        await response.aclose()

    assert stream.read_count == 0
    assert stream.closed


@pytest.mark.asyncio
async def test_declared_size_rejected_before_reading():

    stream = MockResponseStream([b"data"])

    response = httpx.Response(
        200,
        headers={
            "Content-Length": str(LIMIT + 1),
        },
        stream=stream,
    )

    try:

        with pytest.raises(BarofitResponseError):

            await read_bounded_response(
                response,
                LIMIT,
                ENDPOINT,
            )

    finally:

        await response.aclose()

    assert stream.read_count == 0


@pytest.mark.asyncio
async def test_content_length_mismatch():

    response = httpx.Response(
        200,
        headers={
            "Content-Length": "100",
        },
        stream=MockResponseStream([
            b"{}",
        ]),
    )

    try:

        with pytest.raises(BarofitResponseError):

            await read_bounded_response(
                response,
                LIMIT,
                ENDPOINT,
            )

    finally:

        await response.aclose()


@pytest.mark.asyncio
async def test_preloaded_response():

    response = httpx.Response(
        200,
        content=b'{"score":80}',
    )

    try:

        data = await read_bounded_response(
            response,
            LIMIT,
            ENDPOINT,
        )

        assert data == b'{"score":80}'

    finally:

        await response.aclose()


@pytest.mark.parametrize(
    "body",
    [
        b'{"value":NaN}',
        b'{"value":Infinity}',
        b'{"value":-Infinity}',
        b'{"value":1e999}',
        b'{"value":-1e999}',
        b'{"value":1,"value":2}',
        b'{"data":{"value":1,"value":2}}',
        b'{"value":"\xff"}',
        b'{"invalid":',
        b'null',
        b'[]',
    ],
)
def test_invalid_backend_json(body):

    with pytest.raises(BarofitResponseError):

        decode_backend_json(
            body,
            dict,
            ENDPOINT,
        )


def test_valid_backend_json():

    result = decode_backend_json(
        b'{"score":80.0,"missing":null}',
        dict,
        ENDPOINT,
    )

    assert result["score"] == 80.0
    assert result["missing"] is None


def test_backend_list_response():

    result = decode_backend_json(
        b'[]',
        list,
        ENDPOINT,
    )

    assert result == []


def test_backend_error_message_sanitized():

    with pytest.raises(BarofitResponseError) as captured:

        decode_backend_json(
            b'{"private-token":invalid}',
            dict,
            ENDPOINT,
        )

    assert "private-token" not in str(captured.value)
