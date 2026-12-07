import json

from copy import deepcopy
from unittest.mock import AsyncMock

import pytest

from app.agent.llm_client import LLMResult

from app.services.retry_policy import ProviderFailure

from app.services.backend_coaching.llm_response_generator import (
    CoachingResponseGenerator,
)

from app.services.backend_coaching.llm_prompt_builder import (
    build_coaching_prompt,
)

from app.services.backend_coaching.personalized_policy import (
    build_advice_catalog,
    required_advice_refs,
)

from scripts.posture_correction_cases import (
    CASES,
    TOOL,
    build_payload,
    verify_correction,
)


@pytest.mark.parametrize(
    "case_id",
    list(CASES),
)
@pytest.mark.asyncio
async def test_actual_posture_pipeline(case_id):

    payload = await build_payload(case_id)

    base_answer = payload["answer"]

    verify_correction(
        case_id,
        base_answer,
    )

    original = deepcopy(payload)

    client = AsyncMock()

    client.generate.return_value = LLMResult(
        text=json.dumps({
            "adviceRefs": [
                "TRACK_NEXT_WORKOUT",
            ],
            "closingRef": "NONE",
        }),
    )

    result = await CoachingResponseGenerator(
        client,
        personalized=True,
    ).generate(
        TOOL,
        payload,
        base_answer,
    )

    assert result.mode == "generated"

    # 실제 서비스 기준 답변 및 교정 내용 보존
    assert result.answer.startswith(base_answer)

    assert payload == original

    verify_correction(
        case_id,
        result.answer,
    )

    client.generate.assert_awaited_once()

    arguments = client.generate.call_args.kwargs

    assert arguments["tools"] is None

    # 원본 Backend 답변은 모델에 전달하지 않음
    assert base_answer not in str(arguments)

    for key in CASES[case_id]["keys"]:

        assert key[2] not in str(arguments)

    prompt = build_coaching_prompt(
        TOOL,
        payload,
    )

    data = json.loads(
        prompt.data_message
    )["data"]

    catalog = build_advice_catalog(
        TOOL,
        data,
    )

    # 모델 선택 여부와 무관하게 필수 조언 보존
    for ref in required_advice_refs(catalog):

        assert catalog[ref] in result.answer


@pytest.mark.parametrize(
    "case_id",
    ["C01", "C02", "C04"],
)
@pytest.mark.parametrize(
    "failure",
    [
        "provider_failure",
        "timeout",
        "invalid_output",
        "unknown_reference",
    ],
)
@pytest.mark.asyncio
async def test_correction_survives_model_failure(
    case_id,
    failure,
):

    payload = await build_payload(case_id)

    base_answer = payload["answer"]

    verify_correction(
        case_id,
        base_answer,
    )

    client = AsyncMock()

    if failure == "provider_failure":

        client.generate.side_effect = ProviderFailure(
            "provider_unavailable"
        )

    elif failure == "timeout":

        client.generate.side_effect = TimeoutError(
            "PRIVATE_PROVIDER_TIMEOUT"
        )

    elif failure == "invalid_output":

        client.generate.return_value = LLMResult(
            text='{"postureScore":100,"planSaved":true}',
        )

    else:

        client.generate.return_value = LLMResult(
            text=json.dumps({
                "adviceRefs": ["UNSUPPORTED_CORRECTION"],
                "closingRef": "NONE",
            }),
        )

    result = await CoachingResponseGenerator(
        client,
        personalized=True,
    ).generate(
        TOOL,
        payload,
        base_answer,
    )

    assert result.mode == "fallback"

    assert result.answer == base_answer

    verify_correction(
        case_id,
        result.answer,
    )

    assert (
        "PRIVATE_PROVIDER_TIMEOUT"
        not in result.answer
    )

    client.generate.assert_awaited_once()


@pytest.mark.asyncio
async def test_different_exercises_not_grouped():

    payload = await build_payload("C06")

    # 푸시업과 플랭크의 hip은 다른 평가 항목
    assert payload["repeatedWarningItems"] == []

    verify_correction(
        "C06",
        payload["answer"],
    )


@pytest.mark.asyncio
async def test_unknown_version_generic_warning_preserved():

    payload = await build_payload("C07")

    assert len(
        payload["repeatedWarningItems"]
    ) == 1

    assert "반복" in payload["answer"]

    verify_correction(
        "C07",
        payload["answer"],
    )


@pytest.mark.asyncio
async def test_unsupported_item_no_specific_advice():

    payload = await build_payload("C08")

    verify_correction(
        "C08",
        payload["answer"],
    )

    assert (
        "lumbar_neutral"
        not in payload["answer"]
    )
