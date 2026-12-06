import re

import httpx

from app.clients.exceptions import (
    BarofitResponseError,
)

from app.security.json_safety import (
    strict_json_loads,
)


def response_error(message, endpoint):

    return BarofitResponseError(
        message,
        endpoint=endpoint,
    )


def validate_response_headers(
    headers,
    maximum_bytes,
    endpoint,
):

    encodings = headers.get_list(
        "content-encoding"
    )

    # 압축 응답 및 중복 인코딩 헤더 차단
    if encodings:

        if (
            len(encodings) != 1
            or encodings[0].strip().lower() != "identity"
        ):

            raise response_error(
                "Unsupported backend content encoding",
                endpoint,
            )

    lengths = headers.get_list(
        "content-length"
    )

    if not lengths:
        return None

    # 중복되거나 비정상적인 Content-Length 차단
    if len(lengths) != 1:

        raise response_error(
            "Invalid backend content length",
            endpoint,
        )

    raw = lengths[0].strip()

    if not re.fullmatch(r"[0-9]{1,20}", raw):

        raise response_error(
            "Invalid backend content length",
            endpoint,
        )

    declared_length = int(raw)

    if declared_length > maximum_bytes:

        raise response_error(
            "Backend response too large",
            endpoint,
        )

    if headers.get_list("transfer-encoding"):

        raise response_error(
            "Conflicting backend framing headers",
            endpoint,
        )

    return declared_length


async def read_bounded_response(
    response,
    maximum_bytes,
    endpoint,
):

    declared_length = validate_response_headers(
        response.headers,
        maximum_bytes,
        endpoint,
    )

    body = bytearray()

    def append_chunk(chunk):

        if len(body) + len(chunk) > maximum_bytes:

            raise response_error(
                "Backend response too large",
                endpoint,
            )

        body.extend(chunk)

    # MockTransport에서 이미 읽힌 응답도 동일 정책 적용
    if response.is_stream_consumed:

        append_chunk(response.content)

    else:

        # 압축 해제되지 않은 원시 응답 데이터 사용
        async for chunk in response.aiter_raw():

            append_chunk(chunk)

    if (
        declared_length is not None
        and len(body) != declared_length
    ):

        raise response_error(
            "Backend content length mismatch",
            endpoint,
        )

    return body


def decode_backend_json(
    body,
    expected_type,
    endpoint,
):

    try:

        # HTTP JSON 응답은 UTF-8로 제한
        text = body.decode("utf-8", errors="strict")

        data = strict_json_loads(text)

    except (
        ValueError,
        TypeError,
        UnicodeError,
        RecursionError,
    ):

        raise response_error(
            "Invalid backend JSON response",
            endpoint,
        ) from None

    if not isinstance(data, expected_type):

        raise response_error(
            "Unexpected backend response structure",
            endpoint,
        )

    return data
