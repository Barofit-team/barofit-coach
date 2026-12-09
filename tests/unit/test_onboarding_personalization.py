from itertools import combinations, product

import pytest

from app.services.backend_coaching.onboarding_personalization import (
    GOAL_ADVICE,
    EXPERIENCE_ADVICE,
    DISCOMFORT_NAMES,
    QUESTION_ADVICE,
    personalize_answer,
    build_onboarding_guidance,
)


TOOLS = tuple(QUESTION_ADVICE)

BASE_ANSWER = "검증된 운동 기록 기반 코칭 결과입니다."


def make_account(
    goal="STRENGTH",
    experience="BEGINNER",
    style="FRIENDLY",
    days=3,
    discomfort=(),
):
    return {
        "isOnboarded": True,
        "profile": {
            "goal": goal,
            "experienceLevel": experience,
            "coachingStyle": style,
            "weeklyWorkoutDays": days,
            "discomfortAreas": list(discomfort),
        },
    }


@pytest.mark.parametrize("tool_name", TOOLS)
def test_every_onboarding_combination(tool_name):
    # 모든 불편 부위 조합 생성
    areas = tuple(DISCOMFORT_NAMES)

    discomfort_options = [
        selected
        for count in range(len(areas) + 1)
        for selected in combinations(areas, count)
    ]

    cases = product(
        GOAL_ADVICE,
        EXPERIENCE_ADVICE,
        ("FRIENDLY", "CALM", "SPARTA", "ANALYTICAL"),
        range(2, 7),
        discomfort_options,
    )

    checked = 0

    for goal, experience, style, days, discomfort in cases:

        account = make_account(
            goal=goal,
            experience=experience,
            style=style,
            days=days,
            discomfort=discomfort,
        )

        answer = personalize_answer(
            tool_name,
            account,
            BASE_ANSWER,
        )

        assert answer.startswith(BASE_ANSWER)
        assert GOAL_ADVICE[goal] in answer
        assert EXPERIENCE_ADVICE[experience] in answer
        reference = make_account(
            goal=goal,
            experience=experience,
            style="FRIENDLY",
            days=days,
            discomfort=discomfort,
        )

        assert answer == personalize_answer(
            tool_name,
            reference,
            BASE_ANSWER,
        )
        assert QUESTION_ADVICE[tool_name][experience] in answer

        if tool_name != "get_posture_coaching":
            assert f"{days}일" in answer

        for area in discomfort:
            assert DISCOMFORT_NAMES[area] in answer

        assert len(answer) <= 8000

        checked += 1

    assert checked == 6400


@pytest.mark.parametrize("tool_name", TOOLS)
def test_different_profiles(tool_name):

    first = make_account(
        goal="WEIGHT_LOSS",
        experience="NOVICE",
        style="FRIENDLY",
        days=3,
    )

    second = make_account(
        goal="STRENGTH",
        experience="ADVANCED",
        style="ANALYTICAL",
        days=5,
    )

    answer_a = personalize_answer(
        tool_name,
        first,
        BASE_ANSWER,
    )

    answer_b = personalize_answer(
        tool_name,
        second,
        BASE_ANSWER,
    )

    assert answer_a != answer_b

    # 사용자별 목표 혼용 방지
    assert GOAL_ADVICE["WEIGHT_LOSS"] in answer_a
    assert GOAL_ADVICE["STRENGTH"] not in answer_a

    assert GOAL_ADVICE["STRENGTH"] in answer_b
    assert GOAL_ADVICE["WEIGHT_LOSS"] not in answer_b


@pytest.mark.parametrize("tool_name", TOOLS)
def test_profile_update(tool_name):

    account = make_account(goal="HABIT")

    before = build_onboarding_guidance(
        tool_name,
        account,
    )

    account["profile"]["goal"] = "STRENGTH"

    after = build_onboarding_guidance(
        tool_name,
        account,
    )

    assert before != after
    assert GOAL_ADVICE["STRENGTH"] in after


@pytest.mark.parametrize("tool_name", TOOLS)
@pytest.mark.parametrize("account", [
    None,
    {},
    {"isOnboarded": False, "profile": None},
    {"isOnboarded": True, "profile": {}},
])
def test_missing_profile(tool_name, account):

    assert personalize_answer(
        tool_name,
        account,
        BASE_ANSWER,
    ) == BASE_ANSWER


@pytest.mark.parametrize("tool_name", TOOLS)
@pytest.mark.parametrize("field,value", [
    ("goal", "UNKNOWN"),
    ("experienceLevel", "UNKNOWN"),
    ("coachingStyle", "UNKNOWN"),
    ("weeklyWorkoutDays", 0),
    ("weeklyWorkoutDays", 7),
    ("discomfortAreas", ["UNKNOWN"]),
])
def test_invalid_profile(tool_name, field, value):

    account = make_account()

    account["profile"][field] = value

    assert personalize_answer(
        tool_name,
        account,
        BASE_ANSWER,
    ) == BASE_ANSWER


def test_unknown_tool():

    assert personalize_answer(
        "unknown_tool",
        make_account(),
        BASE_ANSWER,
    ) == BASE_ANSWER


def test_answer_length_limit():

    base = "가" * 7999

    assert personalize_answer(
        TOOLS[0],
        make_account(),
        base,
    ) == base


@pytest.mark.asyncio
async def test_generator_excludes_existing_onboarding_advice(
    monkeypatch,
):
    import json

    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    import app.services.backend_coaching.llm_response_generator as module

    tool_name = "get_tomorrow_coaching"

    projected = {
        "isOnboarded": True,
        "hasExistingPlan": False,
        "recommendations": [{"candidateRef": 1}],
    }

    prompt = SimpleNamespace(
        system_instruction="Synthetic test",
        data_message=json.dumps({
            "data": projected,
        }),
    )

    monkeypatch.setattr(
        module,
        "build_coaching_prompt",
        lambda *args: prompt,
    )

    monkeypatch.setattr(
        module,
        "build_advice_catalog",
        lambda *args: {
            "GOAL": "Goal advice",
            "EXPERIENCE": "Experience advice",
            "START_GRADUALLY": "Start gradually",
        },
    )

    captured_catalog = {}

    def capture_catalog(catalog):
        captured_catalog.update(catalog)
        return "Synthetic output instruction"

    monkeypatch.setattr(
        module,
        "build_personalized_instruction",
        capture_catalog,
    )

    client = SimpleNamespace(
        generate=AsyncMock(return_value=None),
    )

    generator = module.CoachingResponseGenerator(
        client,
        personalized=True,
    )

    base = "기존 온보딩 개인화 답변"

    result = await generator.generate(
        tool_name,
        {"onboardingPersonalized": True},
        base,
    )

    # 목표와 경험 조언은 이미 기본 답변에 존재
    assert "GOAL" not in captured_catalog
    assert "EXPERIENCE" not in captured_catalog

    # 기존 상황별 조언은 보존
    assert "START_GRADUALLY" in captured_catalog

    client.generate.assert_awaited_once()

    # 잘못된 모델 출력에도 개인화 답변 유지
    assert result.answer == base
    assert result.mode == "fallback"
