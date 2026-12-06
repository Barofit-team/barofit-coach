from types import SimpleNamespace

import pytest

from app.agent.llm_client import LLMResult

from app.agent.gemini_client import (
    GeminiLLMClient,
    extract_usage_metadata,
)


def test_extract_usage_metadata():

    response = SimpleNamespace(
        usage_metadata=SimpleNamespace(
            prompt_token_count=500,
            candidates_token_count=20,
            thoughts_token_count=100,
            total_token_count=620,
            cached_content_token_count=0,
        ),
    )

    assert extract_usage_metadata(response) == {
        "input_tokens": 500,
        "output_tokens": 20,
        "thinking_tokens": 100,
        "total_tokens": 620,
        "cached_tokens": 0,
    }


def test_missing_metadata():

    response = SimpleNamespace()

    assert extract_usage_metadata(response) == {}


def test_null_metadata():

    response = SimpleNamespace(
        usage_metadata=None,
    )

    assert extract_usage_metadata(response) == {}


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        False,
        -1,
        1.5,
        "100",
        [],
        {},
    ],
)
def test_invalid_token_count(value):

    response = SimpleNamespace(
        usage_metadata=SimpleNamespace(
            prompt_token_count=value,
        ),
    )

    assert extract_usage_metadata(response) == {}


def test_partial_metadata():

    response = SimpleNamespace(
        usage_metadata=SimpleNamespace(
            prompt_token_count=200,
            total_token_count=250,
        ),
    )

    assert extract_usage_metadata(response) == {
        "input_tokens": 200,
        "total_tokens": 250,
    }


def test_zero_token_count():

    response = SimpleNamespace(
        usage_metadata=SimpleNamespace(
            cached_content_token_count=0,
        ),
    )

    assert extract_usage_metadata(response) == {
        "cached_tokens": 0,
    }


def test_llm_result_default_usage():

    result = LLMResult(text="테스트")

    assert result.usage == {}


def test_llm_result_usage_isolated():

    first = LLMResult()
    second = LLMResult()

    first.usage["input_tokens"] = 100

    assert second.usage == {}


def test_parse_response_includes_usage():

    response = SimpleNamespace(
        candidates=[
            SimpleNamespace(
                finish_reason="STOP",
                content=SimpleNamespace(
                    parts=[
                        SimpleNamespace(
                            function_call=None,
                            text='{"closingRef":"NONE"}',
                            thought=False,
                        ),
                    ],
                ),
            ),
        ],
        usage_metadata=SimpleNamespace(
            prompt_token_count=100,
            candidates_token_count=10,
            total_token_count=110,
        ),
    )

    result = GeminiLLMClient.parse_response(response)

    assert result.text == '{"closingRef":"NONE"}'
    assert result.tool_calls == []
    assert result.usage == {
        "input_tokens": 100,
        "output_tokens": 10,
        "total_tokens": 110,
    }
