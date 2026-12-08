import json

import pytest

from google.genai import types

from app.agent.gemini_client import GeminiLLMClient
from app.agent.coaching_agent import CoachingRegistry


def make_response(parts):

    return types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(
                    role="model",
                    parts=parts,
                ),
                finish_reason="STOP",
            )
        ]
    )


def test_convert_tools():

    registry = CoachingRegistry()

    tools = GeminiLLMClient.convert_tools(
        registry.list_tools()
    )

    assert len(tools) == 1
    assert len(
        tools[0].function_declarations
    ) == 9


def test_convert_empty_tools():

    assert GeminiLLMClient.convert_tools([]) == []


def test_convert_message_roles():

    messages = [
        {"role": "user", "content": "안녕"},
        {"role": "assistant", "content": "안녕하세요"},
    ]

    result = GeminiLLMClient.convert_messages(
        messages
    )

    assert result[0].role == "user"
    assert result[1].role == "model"


def test_parse_text_response():

    response = make_response([
        types.Part(text="정상 응답"),
    ])

    result = GeminiLLMClient.parse_response(
        response
    )

    assert result.text == "정상 응답"
    assert result.tool_calls == []


def test_parse_function_call():

    response = make_response([
        types.Part(
            function_call=types.FunctionCall(
                name="get_weekly_progress",
                args={
                    "week_start": "2026-11-30"
                },
            )
        )
    ])

    result = GeminiLLMClient.parse_response(
        response
    )

    assert len(result.tool_calls) == 1

    call = result.tool_calls[0]

    assert call.name == "get_weekly_progress"

    assert json.loads(call.arguments) == {
        "week_start": "2026-11-30"
    }


def test_preserve_thought_signature():

    signature = b"test-signature"

    response = make_response([
        types.Part(
            function_call=types.FunctionCall(
                name="get_user_profile",
                args={},
            ),
            thought_signature=signature,
        )
    ])

    result = GeminiLLMClient.parse_response(
        response
    )

    call = result.tool_calls[0]

    items = [
        {
            "role": "user",
            "content": "프로필 알려줘",
        },
        *result.output_items,
        {
            "type": "function_call_output",
            "call_id": call.call_id,
            "output": json.dumps({
                "ok": True,
                "data": {"weeklyWorkoutDays": 3},
            }),
        },
    ]

    contents = GeminiLLMClient.convert_messages(
        items
    )

    # 원본 Gemini 응답 보존 검증
    assert (
        contents[1].parts[0].thought_signature
        == signature
    )

    function_response = (
        contents[2].parts[0].function_response
    )

    assert function_response.name == "get_user_profile"

    assert function_response.response["ok"] is True


def test_multiple_function_responses():

    response = make_response([
        types.Part(
            function_call=types.FunctionCall(
                name="get_user_profile",
                args={},
            )
        ),
        types.Part(
            function_call=types.FunctionCall(
                name="get_exercise_catalog",
                args={},
            )
        ),
    ])

    result = GeminiLLMClient.parse_response(
        response
    )

    assert len(result.tool_calls) == 2

    items = [
        {
            "role": "user",
            "content": "운동 추천해줘",
        },
        *result.output_items,
    ]

    for call in result.tool_calls:

        items.append({
            "type": "function_call_output",
            "call_id": call.call_id,
            "output": json.dumps({
                "ok": True,
                "data": [],
            }),
        })

    contents = GeminiLLMClient.convert_messages(
        items
    )

    assert len(contents) == 3

    # 다중 Tool 응답을 하나의 Content에 포함
    assert len(contents[-1].parts) == 2

    assert (
        contents[-1].parts[0]
        .function_response.name
        == "get_user_profile"
    )

    assert (
        contents[-1].parts[1]
        .function_response.name
        == "get_exercise_catalog"
    )


def test_preserve_provider_call_id():

    response = make_response([
        types.Part(
            function_call=types.FunctionCall(
                id="provider-call-001",
                name="get_user_profile",
                args={},
            )
        )
    ])

    result = GeminiLLMClient.parse_response(
        response
    )

    call = result.tool_calls[0]

    contents = GeminiLLMClient.convert_messages([
        {"role": "user", "content": "프로필 조회"},
        *result.output_items,
        {
            "type": "function_call_output",
            "call_id": call.call_id,
            "output": '{"ok": true, "data": {}}',
        },
    ])

    assert (
        contents[-1].parts[0]
        .function_response.id
        == "provider-call-001"
    )


def test_ignore_thought_text():

    response = make_response([
        types.Part(
            text="내부 추론",
            thought=True,
        ),
        types.Part(
            text="사용자 답변",
        ),
    ])

    result = GeminiLLMClient.parse_response(
        response
    )

    assert result.text == "사용자 답변"


def test_empty_response():

    response = types.GenerateContentResponse(
        candidates=[]
    )

    with pytest.raises(RuntimeError):

        GeminiLLMClient.parse_response(response)


def test_unknown_function_response():

    with pytest.raises(ValueError):

        GeminiLLMClient.convert_messages([
            {
                "type": "function_call_output",
                "call_id": "unknown",
                "output": "{}",
            }
        ])


def test_missing_function_response():

    response = make_response([
        types.Part(
            function_call=types.FunctionCall(
                name="get_user_profile",
                args={},
            )
        )
    ])

    result = GeminiLLMClient.parse_response(
        response
    )

    with pytest.raises(ValueError):

        GeminiLLMClient.convert_messages(
            result.output_items
        )
