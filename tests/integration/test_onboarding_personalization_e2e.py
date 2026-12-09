from copy import deepcopy

import pytest

from app.services.backend_coaching.onboarding_personalization import (
    GOAL_ADVICE,
    EXPERIENCE_ADVICE,
    DISCOMFORT_NAMES,
    QUESTION_ADVICE,
)

from tests.integration.test_personalized_coaching_e2e import (
    personalized_api,
    generation_api,
    e2e_api,
    authenticated_client,
    signing_key,
    headers_a,
    headers_b,
    request_coaching,
    assert_stream_answer,
    assert_saved_answer,
    BASE,
    TOMORROW,
    POSTURE,
    WEEKLY,
    USER_A,
    USER_B,
)


QUESTIONS = [
    (TOMORROW, "get_tomorrow_coaching"),
    (POSTURE, "get_posture_coaching"),
    (WEEKLY, "get_weekly_coaching"),
]

ENDPOINTS = [
    BASE,
    BASE + "/stream",
]


@pytest.fixture
def onboarding_api(personalized_api):

    client, state, llm, _ = personalized_api

    # 서로 다른 사용자의 온보딩 설정
    profile_a = state["users"][USER_A]["account"]["profile"]

    profile_b = state["users"][USER_B]["account"]["profile"]

    profile_a.update({
        "goal": "WEIGHT_LOSS",
        "experienceLevel": "NOVICE",
        "coachingStyle": "FRIENDLY",
        "discomfortAreas": ["LEG_ANKLE"],
    })

    profile_b.update({
        "goal": "STRENGTH",
        "experienceLevel": "ADVANCED",
        "coachingStyle": "ANALYTICAL",
        "discomfortAreas": ["ARM_WRIST"],
    })

    return client, state, llm


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize("question,tool", QUESTIONS)
def test_all_buttons_personalized(
    onboarding_api,
    headers_a,
    headers_b,
    endpoint,
    question,
    tool,
):

    client, state, llm = onboarding_api

    original_users = deepcopy(state["users"])

    first, events_a = request_coaching(
        client,
        headers_a,
        question,
        endpoint,
    )

    second, events_b = request_coaching(
        client,
        headers_b,
        question,
        endpoint,
    )

    assert first["success"] is True
    assert second["success"] is True

    assert first["tools_used"] == [tool]
    assert second["tools_used"] == [tool]

    answer_a = first["answer"]
    answer_b = second["answer"]

    assert answer_a != answer_b

    # 사용자 A의 온보딩 정보 검증
    assert GOAL_ADVICE["WEIGHT_LOSS"] in answer_a

    assert EXPERIENCE_ADVICE["NOVICE"] in answer_a


    assert QUESTION_ADVICE[tool]["NOVICE"] in answer_a

    assert DISCOMFORT_NAMES["LEG_ANKLE"] in answer_a

    # 사용자 B의 온보딩 정보 검증
    assert GOAL_ADVICE["STRENGTH"] in answer_b

    assert EXPERIENCE_ADVICE["ADVANCED"] in answer_b


    assert QUESTION_ADVICE[tool]["ADVANCED"] in answer_b

    assert DISCOMFORT_NAMES["ARM_WRIST"] in answer_b

    # 사용자 데이터 혼용 방지
    assert GOAL_ADVICE["STRENGTH"] not in answer_a

    assert GOAL_ADVICE["WEIGHT_LOSS"] not in answer_b

    assert DISCOMFORT_NAMES["ARM_WRIST"] not in answer_a

    assert DISCOMFORT_NAMES["LEG_ANKLE"] not in answer_b

    # 외부 LLM 없이 개인화된 답변 제공
    llm.generate.assert_not_awaited()

    # SSE 및 저장된 답변 일치 검증
    assert_stream_answer(events_a, answer_a)

    assert_stream_answer(events_b, answer_b)

    assert_saved_answer(client, headers_a, first)

    assert_saved_answer(client, headers_b, second)

    # 읽기 전용 Backend 호출 유지
    assert state["users"] == original_users

    assert all(
        item["method"] == "GET"
        for item in state["requests"]
    )

    assert state["opened"] == state["closed"]


@pytest.mark.parametrize("question,tool", QUESTIONS)
def test_updated_onboarding_reflected(
    onboarding_api,
    headers_a,
    question,
    tool,
):

    client, state, llm = onboarding_api

    first, _ = request_coaching(
        client,
        headers_a,
        question,
        BASE,
    )

    assert first["success"] is True

    profile = state["users"][USER_A]["account"]["profile"]

    profile.update({
        "goal": "HABIT",
        "experienceLevel": "INTERMEDIATE",
        "coachingStyle": "CALM",
        "discomfortAreas": ["BACK"],
    })

    second, _ = request_coaching(
        client,
        headers_a,
        question,
        BASE,
    )

    assert second["success"] is True

    assert first["answer"] != second["answer"]

    assert GOAL_ADVICE["HABIT"] in second["answer"]

    assert EXPERIENCE_ADVICE["INTERMEDIATE"] in second["answer"]


    assert QUESTION_ADVICE[tool]["INTERMEDIATE"] in second["answer"]

    assert GOAL_ADVICE["WEIGHT_LOSS"] not in second["answer"]

    llm.generate.assert_not_awaited()


@pytest.mark.parametrize("question,tool", QUESTIONS)
def test_rest_sse_personalization_parity(
    onboarding_api,
    headers_a,
    question,
    tool,
):

    client, state, llm = onboarding_api

    rest, _ = request_coaching(
        client,
        headers_a,
        question,
        BASE,
    )

    stream, events = request_coaching(
        client,
        headers_a,
        question,
        BASE + "/stream",
    )

    assert rest["success"] is True
    assert stream["success"] is True

    assert rest["answer"] == stream["answer"]

    assert rest["tools_used"] == stream["tools_used"]

    assert rest["recommended_routines"] == (
        stream["recommended_routines"]
    )

    assert_stream_answer(events, stream["answer"])

    llm.generate.assert_not_awaited()


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize("question,tool", QUESTIONS)
def test_coaching_style_does_not_change_answer(
    onboarding_api,
    headers_a,
    endpoint,
    question,
    tool,
):

    client, state, llm = onboarding_api

    profile = state["users"][USER_A]["account"]["profile"]

    baseline, events = request_coaching(
        client, headers_a, question, endpoint
    )

    assert baseline["success"] is True

    assert_stream_answer(events, baseline["answer"])

    # 코칭 스타일만 변경하여 독립성 확인
    for style in ["CALM", "SPARTA", "ANALYTICAL"]:

        profile["coachingStyle"] = style

        result, events = request_coaching(
            client, headers_a, question, endpoint
        )

        assert result["success"] is True
        assert result["answer"] == baseline["answer"]
        assert result["tools_used"] == [tool]

        assert result["recommended_routines"] == (
            baseline["recommended_routines"]
        )

        assert_stream_answer(events, result["answer"])
        assert_saved_answer(client, headers_a, result)

    llm.generate.assert_not_awaited()
