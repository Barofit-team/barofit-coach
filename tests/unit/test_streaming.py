import json

import pytest

from app.schemas.stream import encode_sse

from app.agent.streaming_agent import (
    normalize_question,
    StreamingCoachingAgent,
)


def test_sse_encoding():

    # SSE 이벤트 인코딩 검증
    result = encode_sse(
        "delta",
        {"text": "운동 추천"},
    )

    assert result.startswith("event: delta\n")
    assert result.endswith("\n\n")

    payload = result.split("data: ", 1)[1]

    assert json.loads(payload) == {
        "text": "운동 추천"
    }


def test_invalid_event():

    # 지원하지 않는 이벤트 차단
    with pytest.raises(ValueError):
        encode_sse("unknown", {})


def test_sse_newline_encoding():

    # 응답 내부 줄바꿈 처리 검증
    result = encode_sse(
        "delta",
        {"text": "첫 번째\n두 번째"},
    )

    assert len(result.strip().splitlines()) == 2


def test_question_normalization():

    # 질문 정규화 검증
    assert normalize_question(
        "이번 주 운동 계획 어떻게 해볼까?"
    ) == "이번 주 운동 계획 어떻게 해볼까"


@pytest.mark.asyncio
async def test_streaming_without_mcp(
    monkeypatch,
):

    from app.config import get_settings

    # MCP 비활성화 시 스트리밍 차단
    monkeypatch.setenv("USE_MCP_TOOLS", "false")

    get_settings.cache_clear()

    try:

        agent = StreamingCoachingAgent()

        events = [
            event
            async for event in agent.stream(
                "내일 운동 루틴 추천해줘"
            )
        ]

        assert events[0][0] == "error"

        assert events[0][1]["code"] == (
            "unsupported_environment"
        )

    finally:
        get_settings.cache_clear()
