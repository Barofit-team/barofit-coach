import asyncio

import pytest

from app.agent.authenticated_agent import (
    classify_exception,
    failure_result,
)

from app.clients.exceptions import (
    BarofitConnectionError,
    BarofitAuthenticationError,
    BarofitPermissionError,
    BarofitResponseError,
    BarofitNotFoundError,
)

from app.agent.tool_registry import ToolExecutionError


@pytest.mark.parametrize(
    "error_type,expected",
    [
        (
            BarofitConnectionError,
            "backend_unavailable",
        ),
        (
            BarofitAuthenticationError,
            "authentication_failed",
        ),
        (
            BarofitPermissionError,
            "permission_denied",
        ),
        (
            BarofitResponseError,
            "invalid_backend_response",
        ),
        (
            BarofitNotFoundError,
            "resource_unavailable",
        ),
        (
            ToolExecutionError,
            "tool_execution_failed",
        ),
        (
            TimeoutError,
            "request_timeout",
        ),
    ],
)
def test_grouped_error_classification(
    error_type,
    expected,
):

    group = ExceptionGroup(
        "MCP execution failure",
        [error_type("private exception")],
    )

    assert classify_exception(group) == expected


def test_nested_exception_group():

    group = ExceptionGroup(
        "outer group",
        [
            ExceptionGroup(
                "inner group",
                [
                    BarofitConnectionError(
                        "private backend failure"
                    )
                ],
            )
        ],
    )

    assert classify_exception(group) == (
        "backend_unavailable"
    )


def test_multiple_same_type_errors():

    group = ExceptionGroup(
        "multiple failures",
        [
            BarofitConnectionError("failure a"),
            BarofitConnectionError("failure b"),
        ],
    )

    assert classify_exception(group) == (
        "backend_unavailable"
    )


def test_mixed_exception_group():

    group = ExceptionGroup(
        "mixed failures",
        [
            BarofitConnectionError("backend failure"),
            RuntimeError("internal failure"),
        ],
    )

    assert classify_exception(group) == "internal_error"


def test_unknown_exception_group():

    group = ExceptionGroup(
        "unknown failure",
        [RuntimeError("internal exception")],
    )

    assert classify_exception(group) == "internal_error"


def test_group_error_message_sanitized():

    group = ExceptionGroup(
        "private group message",
        [
            BarofitConnectionError(
                "private-token-value"
            )
        ],
    )

    result = failure_result(
        classify_exception(group)
    )

    assert result.success is False

    assert result.error == "backend_unavailable"

    assert "private-token-value" not in result.answer

    assert "private group message" not in result.answer


def test_cancellation_group_not_caught_as_exception():

    # 취소 예외를 일반 ExceptionGroup으로 처리하지 않음
    group = BaseExceptionGroup(
        "cancelled task",
        [asyncio.CancelledError()],
    )

    assert not isinstance(group, ExceptionGroup)

    assert not isinstance(group, Exception)
