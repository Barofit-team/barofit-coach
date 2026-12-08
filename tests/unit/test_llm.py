import pytest

from app.agent.llm_client import (
    MockLLMClient,
    create_llm_client,
)

from app.agent.prompts import build_system_prompt


def test_mock_llm_creation():

    client = create_llm_client()

    assert isinstance(
        client,
        MockLLMClient,
    )


def test_system_prompt():

    prompt = build_system_prompt(
        mock_mode=True
    )

    assert "바로핏" in prompt
    assert "운동" in prompt
    assert "가상 테스트 데이터" in prompt
    assert "현재 한국 날짜" in prompt


def test_prompt_data_mode():

    prompt = build_system_prompt(
        mock_mode=False
    )

    assert "인증된 실제 사용자 데이터" in prompt


@pytest.mark.asyncio
async def test_mock_llm_response():

    client = MockLLMClient()

    result = await client.generate(
        instructions="바로핏 AI Coach",
        input_items=[
            {
                "role": "user",
                "content": "운동을 추천해 줘",
            }
        ],
    )

    assert result.text
    assert result.tool_calls == []


@pytest.mark.asyncio
async def test_mock_llm_multiple_requests():

    client = MockLLMClient()

    first = await client.generate(
        instructions="Test",
        input_items=[
            {
                "role": "user",
                "content": "오늘 운동 기록 알려줘",
            }
        ],
    )

    second = await client.generate(
        instructions="Test",
        input_items=[
            {
                "role": "user",
                "content": "내일 운동 추천해 줘",
            }
        ],
    )

    assert first.text
    assert second.text
