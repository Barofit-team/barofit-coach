import json

from copy import deepcopy
from unittest.mock import AsyncMock

import pytest

from app.agent.llm_client import LLMResult

from app.services.backend_coaching.llm_response_generator import (
    CoachingResponseGenerator,
)

from app.services.backend_coaching.llm_prompt_builder import (
    build_coaching_prompt,
)

from app.services.backend_coaching.personalized_policy import (
    build_advice_catalog,
)

from scripts.posture_correction_cases import (
    CASES,
    TOOL,
    build_payload,
    verify_correction,
)


@pytest.mark.parametrize("case_id", list(CASES))
@pytest.mark.asyncio
async def test_posture_score_not_duplicated(case_id):

    payload = await build_payload(case_id)

    base = payload["answer"]

    original = deepcopy(payload)

    prompt = build_coaching_prompt(
        TOOL, payload
    )

    data = json.loads(prompt.data_message)["data"]

    catalog = build_advice_catalog(
        TOOL, data
    )

    references = ["REVIEW_SCORE"]

    if "REPEATED_WARNING" in catalog:
        references.append("REPEATED_WARNING")
    else:
        references.append("TRACK_NEXT_WORKOUT")

    client = AsyncMock()

    client.generate.return_value = LLMResult(
        text=json.dumps({
            "adviceRefs": references,
            "closingRef": "NONE",
        })
    )

    result = await CoachingResponseGenerator(
        client,
        personalized=True,
    ).generate(
        TOOL, payload, base
    )

    assert result.mode == "generated"

    assert result.answer.startswith(base)

    score = data["lowestObservedScore"]["postureScore"]

    # 실제 점수는 보존하고 중복 출력하지 않음
    marker = f"{score:g}점"

    assert base.count(marker) == 1
    assert result.answer.count(marker) == 1

    assert payload == original

    verify_correction(case_id, result.answer)


@pytest.mark.parametrize(
    "case_id",
    ["C01", "C02", "C03", "C04", "C05"],
)
@pytest.mark.asyncio
async def test_correction_newline_format(case_id):

    payload = await build_payload(case_id)

    answer = payload["answer"]

    assert "\n\n다음 운동에서 점검할 자세" in answer

    assert "\\" not in answer

    verify_correction(case_id, answer)


@pytest.mark.parametrize(
    "case_id",
    ["C01", "C02", "C03", "C04",
     "C05", "C07", "C08"],
)
@pytest.mark.asyncio
async def test_repeated_warning_action_only(case_id):

    payload = await build_payload(case_id)

    prompt = build_coaching_prompt(
        TOOL, payload
    )

    data = json.loads(prompt.data_message)["data"]

    catalog = build_advice_catalog(
        TOOL, data
    )

    advice = catalog["REPEATED_WARNING"]

    assert "개선 목표" in advice

    # 세션 집계 결과를 추가 조언에서 재설명하지 않음
    assert "개 세션" not in advice

    assert "경고가 확인됐어요" not in advice


@pytest.mark.parametrize(
    "case_id",
    ["C01", "C02", "C04"],
)
@pytest.mark.asyncio
async def test_quality_fallback_preserves_base(case_id):

    payload = await build_payload(case_id)

    base = payload["answer"]

    client = AsyncMock()

    client.generate.side_effect = TimeoutError()

    result = await CoachingResponseGenerator(
        client,
        personalized=True,
    ).generate(
        TOOL, payload, base
    )

    assert result.mode == "fallback"

    assert result.answer == base

    assert "\\" not in result.answer

    verify_correction(case_id, result.answer)
