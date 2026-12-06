from types import SimpleNamespace

import pytest

from app.agent.tool_registry import ToolExecutionError

from app.clients.exceptions import (
    BarofitAuthenticationError,
    BarofitConnectionError,
    BarofitNotFoundError,
    BarofitResponseError,
)

from services.mcp.authenticated_client import (
    decode_mcp_result,
    MAX_MCP_RESULT_BYTES,
)


def response(
    text=None,
    *,
    structured=None,
    is_error=False,
):

    return SimpleNamespace(
        is_error=is_error,
        structured_content=structured,
        content=[
            SimpleNamespace(
                type="text",
                text=text,
            )
        ],
    )


def test_text_result():

    result = decode_mcp_result(
        response(
            '{"ok":true,"data":{"score":80}}'
        )
    )

    assert result == {"score": 80}


def test_structured_result():

    result = decode_mcp_result(
        response(
            structured={
                "ok": True,
                "data": {"score": 80},
            }
        )
    )

    assert result == {"score": 80}


def test_list_result():

    result = decode_mcp_result(
        response(
            '{"ok":true,"data":[]}'
        )
    )

    assert result == []


def test_protocol_error():

    with pytest.raises(ToolExecutionError):

        decode_mcp_result(
            response(
                "untrusted protocol error",
                is_error=True,
            )
        )


@pytest.mark.parametrize(
    "text",
    [
        "invalid-json",
        "null",
        "[]",
        '{"ok":"true","data":{}}',
        '{"ok":true}',
        '{"ok":true,"data":"invalid"}',
        '{"ok":true,"data":{},"extra":"invalid"}',
        '{"ok":true,"ok":false,"data":{}}',
        '{"ok":true,"data":{"score":NaN}}',
        '{"ok":false}',
        '{"ok":false,"error":123}',
    ],
)
def test_invalid_response(text):

    with pytest.raises(BarofitResponseError):

        decode_mcp_result(response(text))


@pytest.mark.parametrize(
    "code,expected",
    [
        (
            "AUTHORIZATION_FAILED",
            BarofitAuthenticationError,
        ),
        (
            "INVALID_TOOL_ARGUMENTS",
            ToolExecutionError,
        ),
        (
            "RESOURCE_UNAVAILABLE",
            BarofitNotFoundError,
        ),
        (
            "BACKEND_UNAVAILABLE",
            BarofitConnectionError,
        ),
        (
            "BACKEND_REQUEST_FAILED",
            BarofitResponseError,
        ),
        (
            "INTERNAL_TOOL_ERROR",
            BarofitResponseError,
        ),
    ],
)
def test_error_mapping(code, expected):

    with pytest.raises(expected):

        decode_mcp_result(
            response(
                '{"ok":false,"error":"' + code + '"}'
            )
        )


def test_error_message_sanitized():

    with pytest.raises(BarofitResponseError) as captured:

        decode_mcp_result(
            response(
                '{"ok":false,"error":"private-token"}'
            )
        )

    assert "private-token" not in str(captured.value)


def test_large_result_rejected():

    text = (
        '{"ok":true,"data":{"text":"'
        + "a" * MAX_MCP_RESULT_BYTES
        + '"}}'
    )

    with pytest.raises(BarofitResponseError):

        decode_mcp_result(response(text))


def test_invalid_content_type():

    result = SimpleNamespace(
        is_error=False,
        structured_content=None,
        content=[
            SimpleNamespace(
                type="image",
                text="invalid",
            )
        ],
    )

    with pytest.raises(BarofitResponseError):

        decode_mcp_result(result)
