import asyncio
import json

from copy import deepcopy
from unittest.mock import AsyncMock

import pytest

from app.agent.llm_client import (
    LLMResult,
    ToolCall,
)

from app.services.retry_policy import (
    ProviderFailure,
)

from app.services.backend_coaching.llm_response_generator import (
    CoachingResponseGenerator,
)

from tests.unit.test_llm_projection import (
    TOMORROW,
    POSTURE,
    WEEKLY,
    PRIVATE,
    tomorrow_payload,
    posture_payload,
    weekly_payload,
)


BASE_ANSWER = "검증된 운동 코칭 답변입니다."


@pytest.fixture
def llm():

    client = AsyncMock()

    client.generate.return_value = LLMResult(
        text='{"closingRef":"ENCOURAGING"}',
    )

    return client


@pytest.mark.parametrize(
    "tool,factory",
    [
        (TOMORROW, tomorrow_payload),
        (POSTURE, posture_payload),
        (WEEKLY, weekly_payload),
    ],
)
@pytest.mark.asyncio
async def test_generate_coaching(
    llm,
    tool,
    factory,
):

    payload = factory()

    original = deepcopy(payload)

    generator = CoachingResponseGenerator(llm)

    result = await generator.generate(
        tool,
        payload,
        BASE_ANSWER,
    )

    assert result.mode == "generated"

    assert result.fallback_reason is None

    assert result.answer.startswith(BASE_ANSWER)

    assert "꾸준히 유지" in result.answer

    assert payload == original

    llm.generate.assert_awaited_once()

    arguments = llm.generate.call_args.kwargs

    assert arguments["tools"] is None

    # 모델에는 Projection 메시지 하나만 전달
    assert len(arguments["input_items"]) == 1

    message = arguments["input_items"][0]

    assert message["role"] == "user"

    projected = json.loads(
        message["content"]
    )

    assert projected["task"] == tool

    assert PRIVATE not in message["content"]

    assert BASE_ANSWER not in message["content"]

    assert "closingRef" in arguments["instructions"]


@pytest.mark.asyncio
async def test_no_additional_message(llm):

    llm.generate.return_value = LLMResult(
        text='{"closingRef":"NONE"}',
    )

    result = await CoachingResponseGenerator(
        llm
    ).generate(
        TOMORROW,
        tomorrow_payload(),
        BASE_ANSWER,
    )

    assert result.mode == "generated"

    assert result.answer == BASE_ANSWER


@pytest.mark.parametrize(
    "tool",
    [TOMORROW, WEEKLY],
)
@pytest.mark.asyncio
async def test_not_onboarded_skips_model(
    llm,
    tool,
):

    payload = {
        "dataSource": "backend_contract",
        "isOnboarded": False,
        "date": "2026-12-08",
        "profile": None,
        "answer": PRIVATE,
    }

    result = await CoachingResponseGenerator(
        llm
    ).generate(
        tool,
        payload,
        BASE_ANSWER,
    )

    assert result.mode == "skipped"

    assert result.answer == BASE_ANSWER

    llm.generate.assert_not_awaited()


@pytest.mark.asyncio
async def test_existing_plan_skips_model(llm):

    payload = tomorrow_payload()

    payload["existingPlan"]["hasPlan"] = True

    result = await CoachingResponseGenerator(
        llm
    ).generate(
        TOMORROW,
        payload,
        BASE_ANSWER,
    )

    assert result.mode == "skipped"

    llm.generate.assert_not_awaited()


@pytest.mark.asyncio
async def test_empty_candidates_skip_model(llm):

    payload = tomorrow_payload()

    payload["recommendations"] = []

    result = await CoachingResponseGenerator(
        llm
    ).generate(
        TOMORROW,
        payload,
        BASE_ANSWER,
    )

    assert result.mode == "skipped"

    llm.generate.assert_not_awaited()


@pytest.mark.asyncio
async def test_unscored_posture_skips_model(llm):

    payload = posture_payload()

    for evaluation in payload["evaluations"]:

        evaluation["postureScore"] = None

    payload["lowestObservedScore"] = None

    result = await CoachingResponseGenerator(
        llm
    ).generate(
        POSTURE,
        payload,
        BASE_ANSWER,
    )

    assert result.mode == "skipped"

    llm.generate.assert_not_awaited()


@pytest.mark.parametrize(
    "case",
    [
        "goal_mismatch",
        "dates_mismatch",
        "goal_achieved",
        "no_suggestions",
    ],
)
@pytest.mark.asyncio
async def test_weekly_skip_conditions(
    llm,
    case,
):

    payload = weekly_payload()

    payload["suggestedDates"] = []

    if case == "goal_mismatch":

        payload["profile"]["weeklyWorkoutDays"] = 3

    elif case == "dates_mismatch":

        payload["completedDatesConsistent"] = False

    elif case == "goal_achieved":

        payload["completedCount"] = (
            payload["weeklyGoal"]
        )

        payload["remainingGoal"] = 0

        payload["remainingUnscheduledDays"] = 0

    result = await CoachingResponseGenerator(
        llm
    ).generate(
        WEEKLY,
        payload,
        BASE_ANSWER,
    )

    assert result.mode == "skipped"

    assert result.answer == BASE_ANSWER

    llm.generate.assert_not_awaited()


@pytest.mark.asyncio
async def test_invalid_projection_never_sent(llm):

    payload = tomorrow_payload()

    payload["profile"]["goal"] = (
        "PRIVATE_INVALID_VALUE"
    )

    result = await CoachingResponseGenerator(
        llm
    ).generate(
        TOMORROW,
        payload,
        BASE_ANSWER,
    )

    assert result.mode == "fallback"

    assert result.fallback_reason == (
        "invalid_projection"
    )

    assert result.answer == BASE_ANSWER

    llm.generate.assert_not_awaited()


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "자세 점수가 100점입니다.",
        '{"closingRef":"NONE","planSaved":true}',
        '{"closingRef":"UNKNOWN"}',
        '{"closingRef":"NONE","closingRef":"CAUTIOUS"}',
    ],
)
@pytest.mark.asyncio
async def test_invalid_model_output_fallback(
    llm,
    raw,
):

    llm.generate.return_value = LLMResult(
        text=raw,
    )

    result = await CoachingResponseGenerator(
        llm
    ).generate(
        TOMORROW,
        tomorrow_payload(),
        BASE_ANSWER,
    )

    assert result.mode == "fallback"

    assert result.answer == BASE_ANSWER

    assert result.fallback_reason == (
        "invalid_model_output"
    )


@pytest.mark.asyncio
async def test_unexpected_tool_call_rejected(llm):

    llm.generate.return_value = LLMResult(
        text='{"closingRef":"NONE"}',
        tool_calls=[
            ToolCall(
                call_id="test-call",
                name="get_user_profile",
                arguments="{}",
            ),
        ],
    )

    result = await CoachingResponseGenerator(
        llm
    ).generate(
        TOMORROW,
        tomorrow_payload(),
        BASE_ANSWER,
    )

    assert result.mode == "fallback"

    assert result.fallback_reason == (
        "invalid_model_output"
    )

    llm.generate.assert_awaited_once()


@pytest.mark.asyncio
async def test_unexpected_output_items_rejected(llm):

    llm.generate.return_value = LLMResult(
        text='{"closingRef":"NONE"}',
        output_items=[
            {"type": "unexpected_item"},
        ],
    )

    result = await CoachingResponseGenerator(
        llm
    ).generate(
        TOMORROW,
        tomorrow_payload(),
        BASE_ANSWER,
    )

    assert result.mode == "fallback"

    assert result.fallback_reason == (
        "invalid_model_output"
    )


@pytest.mark.asyncio
async def test_provider_failure_fallback(llm):

    llm.generate.side_effect = ProviderFailure(
        "provider_unavailable"
    )

    result = await CoachingResponseGenerator(
        llm
    ).generate(
        TOMORROW,
        tomorrow_payload(),
        BASE_ANSWER,
    )

    assert result.answer == BASE_ANSWER

    assert result.mode == "fallback"

    assert result.fallback_reason == (
        "provider_failure"
    )


@pytest.mark.asyncio
async def test_unknown_failure_sanitized(llm):

    llm.generate.side_effect = RuntimeError(
        "PRIVATE_PROVIDER_SECRET"
    )

    result = await CoachingResponseGenerator(
        llm
    ).generate(
        TOMORROW,
        tomorrow_payload(),
        BASE_ANSWER,
    )

    assert result.mode == "fallback"

    assert result.fallback_reason == (
        "generation_failed"
    )

    assert "PRIVATE_PROVIDER_SECRET" not in (
        result.answer
    )


@pytest.mark.asyncio
async def test_generation_timeout(llm):

    async def delayed(**kwargs):

        await asyncio.sleep(10)

    llm.generate.side_effect = delayed

    result = await CoachingResponseGenerator(
        llm,
        timeout=0.01,
    ).generate(
        TOMORROW,
        tomorrow_payload(),
        BASE_ANSWER,
    )

    assert result.mode == "fallback"

    assert result.fallback_reason == (
        "provider_timeout"
    )


@pytest.mark.asyncio
async def test_cancellation_propagated(llm):

    llm.generate.side_effect = (
        asyncio.CancelledError()
    )

    with pytest.raises(asyncio.CancelledError):

        await CoachingResponseGenerator(
            llm
        ).generate(
            TOMORROW,
            tomorrow_payload(),
            BASE_ANSWER,
        )


@pytest.mark.asyncio
async def test_final_answer_length_limit(llm):

    base_answer = "a" * 8000

    result = await CoachingResponseGenerator(
        llm
    ).generate(
        TOMORROW,
        tomorrow_payload(),
        base_answer,
    )

    assert result.mode == "fallback"

    assert result.answer == base_answer
