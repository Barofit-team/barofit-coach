import json

from copy import deepcopy
from unittest.mock import AsyncMock

import pytest

from app.agent.llm_client import LLMResult

from app.services.backend_coaching.llm_projection import (
    project_for_llm,
)

from app.services.backend_coaching.llm_response_policy import (
    CoachingOutputError,
)

from app.services.backend_coaching.personalized_policy import (
    GOAL_ADVICE,
    EXPERIENCE_ADVICE,
    build_advice_catalog,
    validate_personalized_output,
    render_personalized_output,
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


BASE = "검증된 운동 코칭 답변입니다."


def project(tool, payload):

    return project_for_llm(
        tool,
        payload,
    )["data"]


def make_output(refs, closing="NONE"):

    return json.dumps({
        "adviceRefs": refs,
        "closingRef": closing,
    })


@pytest.mark.parametrize(
    "goal",
    list(GOAL_ADVICE),
)
def test_goal_personalization(goal):

    payload = tomorrow_payload()

    payload["profile"]["goal"] = goal

    data = project(TOMORROW, payload)

    catalog = build_advice_catalog(
        TOMORROW, data
    )

    assert catalog["GOAL"] == GOAL_ADVICE[goal]


@pytest.mark.parametrize(
    "experience",
    list(EXPERIENCE_ADVICE),
)
def test_experience_personalization(experience):

    payload = tomorrow_payload()

    payload["profile"][
        "experienceLevel"
    ] = experience

    data = project(TOMORROW, payload)

    catalog = build_advice_catalog(
        TOMORROW, data
    )

    assert catalog["EXPERIENCE"] == (
        EXPERIENCE_ADVICE[experience]
    )


@pytest.mark.parametrize(
    "style",
    ["FRIENDLY", "CALM", "SPARTA", "ANALYTICAL"],
)
def test_style_independent_personalization(style):

    payload = tomorrow_payload()

    payload["profile"]["coachingStyle"] = style

    data = project(TOMORROW, payload)

    catalog = build_advice_catalog(
        TOMORROW, data
    )

    answer = render_personalized_output(
        make_output(["GOAL"]),
        catalog,
        data,
    )

    assert "coachingStyle" not in data["profile"]

    reference = project(TOMORROW, tomorrow_payload())

    assert data == reference

    assert answer == render_personalized_output(
        make_output(["GOAL"]),
        build_advice_catalog(TOMORROW, reference),
        reference,
    )

    assert catalog["GOAL"] in answer


@pytest.mark.parametrize(
    "score",
    [0.0, 65.0, 93.0, 100.0],
)
def test_posture_score_grounding(score):

    data = project(
        POSTURE,
        posture_payload(score),
    )

    catalog = build_advice_catalog(
        POSTURE, data
    )

    # Fixture에는 입력 점수와 고정 90점이 존재
    expected_score = min(score, 90.0)

    assert data["lowestObservedScore"][
        "postureScore"
    ] == expected_score

    # 점수는 Projection에서 보존하되 조언에서 반복하지 않음
    assert f"{expected_score:g}점" not in (
        catalog["REVIEW_SCORE"]
    )

    assert "정확한 자세" in (
        catalog["REVIEW_SCORE"]
    )

    assert "GOAL" not in catalog

    assert "EXPERIENCE" not in catalog


def test_posture_repeated_warning():

    data = project(
        POSTURE,
        posture_payload(),
    )

    catalog = build_advice_catalog(
        POSTURE, data
    )

    assert "REPEATED_WARNING" in catalog


def test_posture_no_repeated_warning():

    payload = posture_payload()

    payload["repeatedWarningItems"] = []

    data = project(POSTURE, payload)

    catalog = build_advice_catalog(
        POSTURE, data
    )

    assert "REPEATED_WARNING" not in catalog


def test_weekly_remaining_grounding():

    data = project(
        WEEKLY,
        weekly_payload(),
    )

    catalog = build_advice_catalog(
        WEEKLY, data
    )

    remaining = data["remainingGoal"]

    assert f"{remaining}일" in (
        catalog["REMAINING_GOAL"]
    )

    assert "REVIEW_SCORE" not in catalog


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "일반 자유 텍스트",
        "[]",
        "{}",
        '{"closingRef":"NONE"}',
        '{"adviceRefs":[]}',
        '{"adviceRefs":"GOAL","closingRef":"NONE"}',
        '{"adviceRefs":[true],"closingRef":"NONE"}',
        '{"adviceRefs":[1],"closingRef":"NONE"}',
        '{"adviceRefs":[null],"closingRef":"NONE"}',
        '{"adviceRefs":[[]],"closingRef":"NONE"}',
        '{"adviceRefs":["UNKNOWN"],"closingRef":"NONE"}',
        '{"adviceRefs":["REVIEW_SCORE"],"closingRef":"NONE"}',
        '{"adviceRefs":["GOAL","GOAL"],"closingRef":"NONE"}',
        '{"adviceRefs":["GOAL","EXPERIENCE","GOAL"],"closingRef":"NONE"}',
        '{"adviceRefs":[],"closingRef":"UNKNOWN"}',
        '{"adviceRefs":[],"closingRef":true}',
        '{"adviceRefs":[],"closingRef":"NONE","score":100}',
        '{"adviceRefs":[],"closingRef":"NONE","planSaved":true}',
        '{"adviceRefs":[],"closingRef":"NONE","closingRef":"CAUTIOUS"}',
        "a" * 1025,
    ],
)
def test_invalid_personalized_output(raw):

    data = project(
        TOMORROW,
        tomorrow_payload(),
    )

    catalog = build_advice_catalog(
        TOMORROW, data
    )

    with pytest.raises(CoachingOutputError):

        validate_personalized_output(
            raw,
            catalog,
        )


def test_valid_reference_order():

    data = project(
        TOMORROW,
        tomorrow_payload(),
    )

    catalog = build_advice_catalog(
        TOMORROW, data
    )

    result = render_personalized_output(
        make_output([
            "EXPERIENCE",
            "GOAL",
        ]),
        catalog,
        data,
    )

    # 필수 운동 목표 조언이 모델 선택 순서보다 우선
    assert result.index(
        catalog["GOAL"]
    ) < result.index(catalog["EXPERIENCE"])


def test_empty_selection():

    result = render_personalized_output(
        make_output([]),
        {},
        {},
    )

    assert result == ""


@pytest.mark.parametrize(
    "tool,factory,refs",
    [
        (
            TOMORROW,
            tomorrow_payload,
            ["GOAL", "EXPERIENCE"],
        ),
        (
            POSTURE,
            posture_payload,
            [
                "REVIEW_SCORE",
                "REPEATED_WARNING",
            ],
        ),
        (
            WEEKLY,
            weekly_payload,
            [
                "REMAINING_GOAL",
                "FOLLOW_SUGGESTIONS",
            ],
        ),
    ],
)
@pytest.mark.asyncio
async def test_personalized_generation(
    tool,
    factory,
    refs,
):

    client = AsyncMock()

    client.generate.return_value = LLMResult(
        text=make_output(refs),
    )

    generator = CoachingResponseGenerator(
        client,
        personalized=True,
    )

    payload = factory()

    original = deepcopy(payload)

    result = await generator.generate(
        tool,
        payload,
        BASE,
    )

    assert result.mode == "generated"

    assert result.answer.startswith(BASE)

    assert payload == original

    data = project(tool, payload)

    catalog = build_advice_catalog(
        tool, data
    )

    # 질문 유형별 최종 조언 기대값
    expected_refs = {
        TOMORROW: ["GOAL", "EXPERIENCE"],
        POSTURE: ["REPEATED_WARNING", "REVIEW_SCORE"],
        WEEKLY: ["GOAL", "REMAINING_GOAL"],
    }[tool]

    # 최종 반영된 조언 검증
    for ref in expected_refs:

        assert catalog[ref] in result.answer

    # 우선순위 정책에서 제외된 조언 검증
    for ref in set(refs) - set(expected_refs):

        assert catalog[ref] not in result.answer

    # 필수 조언의 출력 순서 검증
    positions = [
        result.answer.index(catalog[ref])
        for ref in expected_refs
    ]

    assert positions == sorted(positions)

    arguments = client.generate.call_args.kwargs

    assert arguments["tools"] is None

    assert PRIVATE not in arguments["instructions"]

    assert PRIVATE not in str(
        arguments["input_items"]
    )

    assert "adviceRefs" in (
        arguments["instructions"]
    )


@pytest.mark.asyncio
async def test_unknown_reference_fallback():

    client = AsyncMock()

    client.generate.return_value = LLMResult(
        text=make_output([
            "REVIEW_SCORE"
        ]),
    )

    result = await CoachingResponseGenerator(
        client,
        personalized=True,
    ).generate(
        TOMORROW,
        tomorrow_payload(),
        BASE,
    )

    assert result.mode == "fallback"

    assert result.answer == BASE

    assert result.fallback_reason == (
        "invalid_model_output"
    )


@pytest.mark.asyncio
async def test_legacy_mode_preserved():

    client = AsyncMock()

    client.generate.return_value = LLMResult(
        text='{"closingRef":"NONE"}',
    )

    result = await CoachingResponseGenerator(
        client,
    ).generate(
        TOMORROW,
        tomorrow_payload(),
        BASE,
    )

    assert result.mode == "generated"

    assert result.answer == BASE


@pytest.mark.asyncio
async def test_personalized_mode_rejects_legacy_output():

    client = AsyncMock()

    client.generate.return_value = LLMResult(
        text='{"closingRef":"NONE"}',
    )

    result = await CoachingResponseGenerator(
        client,
        personalized=True,
    ).generate(
        TOMORROW,
        tomorrow_payload(),
        BASE,
    )

    assert result.mode == "fallback"

    assert result.answer == BASE


@pytest.mark.asyncio
async def test_personalized_no_data_skips():

    client = AsyncMock()

    payload = tomorrow_payload()

    payload["recommendations"] = []

    result = await CoachingResponseGenerator(
        client,
        personalized=True,
    ).generate(
        TOMORROW,
        payload,
        BASE,
    )

    assert result.mode == "skipped"

    assert result.answer == BASE

    client.generate.assert_not_awaited()


@pytest.mark.parametrize(
    "value",
    [None, 1, "true", []],
)
def test_invalid_personalized_setting(value):

    with pytest.raises(TypeError):

        CoachingResponseGenerator(
            AsyncMock(),
            personalized=value,
        )
