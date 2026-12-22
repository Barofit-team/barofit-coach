from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

import pytest

from app.services.backend_coaching.routine_ranking import (
    RANKING_GUIDANCE,
)

from tests.integration.test_coaching_e2e import (
    e2e_api,
    authenticated_client,
    signing_key,
    headers_a,
    headers_b,
    request_coaching,
    BASE,
    TOMORROW,
    USER_A,
    USER_B,
    PROFILE_PATH,
    PLAN_PATH,
    HISTORY_PATH,
    RECOMMENDATION_PATH,
)

from tests.integration.coaching_e2e_fixtures import (
    TODAY,
    TOMORROW_DATE,
    add_existing_plan,
    make_exercise_history,
)

from tests.unit.test_routine_detail_adapter import (
    make_recommendation,
)


ENDPOINTS = [BASE, BASE + "/stream"]


def make_candidate(name, category, exercise_id, exercise_name):

    item = make_recommendation()
    template = item["template"]

    template.update({
        "id": str(uuid4()),
        "name": name,
        "difficulty": "BEGINNER",
        "category": category,
    })

    exercise = template["exercises"][0]

    exercise.update({
        "exerciseId": exercise_id,
        "name": exercise_name,
        "category": category,
        "assessmentStatus": "READY",
    })

    if exercise_id == "plank":

        exercise["measurementType"] = "DURATION"

        for target in exercise["sets"]:
            target["targetReps"] = None
            target["targetDurationSeconds"] = 30
            target["timeLimitSeconds"] = None

    item["assessmentReady"] = True

    return item


def make_recent_history(candidate):

    template = candidate["template"]
    exercise = template["exercises"][0]

    return make_exercise_history(
        workout_date=TODAY - timedelta(days=1),
        exercise_id=exercise["exerciseId"],
        exercise_name=exercise["name"],
        routine_id=template["id"],
        routine_name=template["name"],
    )


@pytest.fixture
def ranking_api(e2e_api):

    client, state = e2e_api

    candidates = [
        make_candidate(
            "상체 루틴",
            "UPPER_BODY",
            "pushup",
            "푸시업",
        ),
        make_candidate(
            "코어 루틴",
            "CORE",
            "plank",
            "플랭크",
        ),
        make_candidate(
            "하체 루틴",
            "LOWER_BODY",
            "squat",
            "스쿼트",
        ),
    ]

    # 온보딩 정보와 추천 후보를 동일하게 통제
    profile = deepcopy(
        state["users"][USER_A]["account"]["profile"]
    )

    for user in [USER_A, USER_B]:

        dataset = state["users"][user]

        dataset["account"]["profile"] = deepcopy(profile)

        dataset["recommendations"]["recommendations"] = (
            deepcopy(candidates)
        )

    # 최근 운동 기록만 사용자별로 변경
    state["users"][USER_A]["history"] = [
        make_recent_history(candidates[0])
    ]

    state["users"][USER_B]["history"] = [
        make_recent_history(candidates[1])
    ]

    return client, state, candidates


def card_ids(result):

    return [
        item["routine_id"]
        for item in result["recommended_routines"]
    ]


def candidate_ids(candidates):

    return [
        item["template"]["id"]
        for item in candidates
    ]


def assert_stream_cards(events, result):

    if not events:
        return

    assert events[-1][0] == "done"

    assert not any(
        name == "error"
        for name, _ in events
    )

    cards = [
        payload["recommended_routines"]
        for name, payload in events
        if name == "routine_cards"
    ]

    assert cards == [result["recommended_routines"]]

    reconstructed = "".join(
        payload["text"]
        for name, payload in events
        if name == "delta"
    )

    assert reconstructed == result["answer"]


def assert_saved_cards(client, headers, result):

    response = client.get(
        BASE + "/sessions/" + result["session_id"],
        headers=headers,
    )

    assert response.status_code == 200

    messages = response.json()["messages"]

    assert messages[-1]["content"] == result["answer"]

    assert messages[-1]["recommended_routines"] == (
        result["recommended_routines"]
    )


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_authenticated_user_reranking(
    ranking_api,
    headers_a,
    headers_b,
    endpoint,
):

    client, state, candidates = ranking_api

    original_users = deepcopy(state["users"])

    upper, core, lower = candidate_ids(candidates)

    first, first_events = request_coaching(
        client, headers_a, TOMORROW, endpoint
    )

    second, second_events = request_coaching(
        client, headers_b, TOMORROW, endpoint
    )

    assert first["success"] is True
    assert second["success"] is True

    # 운동 이력만으로 추천 순위가 달라져야 함
    assert card_ids(first) == [core, lower, upper]
    assert card_ids(second) == [upper, lower, core]

    assert first["tools_used"] == [
        "get_tomorrow_coaching"
    ]

    assert second["tools_used"] == [
        "get_tomorrow_coaching"
    ]

    for result in [first, second]:

        assert RANKING_GUIDANCE in result["answer"]

        assert result["response_type"] == (
            "routine_recommendation"
        )

        assert set(card_ids(result)) == {
            upper, core, lower
        }

    assert_stream_cards(first_events, first)
    assert_stream_cards(second_events, second)

    assert_saved_cards(client, headers_a, first)
    assert_saved_cards(client, headers_b, second)

    # 다른 사용자의 대화 기록 접근 차단
    response = client.get(
        BASE + "/sessions/" + first["session_id"],
        headers=headers_b,
    )

    assert response.status_code == 404

    # 기존 사용자 데이터 및 Backend 읽기 전용 정책 유지
    assert state["users"] == original_users

    for user in [USER_A, USER_B]:

        paths = [
            request["path"]
            for request in state["requests"]
            if request["user_id"] == user
        ]

        assert paths == [
            PROFILE_PATH,
            PLAN_PATH,
            HISTORY_PATH,
            RECOMMENDATION_PATH,
        ]

    assert all(
        request["method"] == "GET"
        for request in state["requests"]
    )

    assert state["opened"] == state["closed"] == 2


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_reranking_preserves_existing_plan(
    ranking_api,
    headers_a,
    endpoint,
):

    client, state, candidates = ranking_api

    dataset = state["users"][USER_A]

    add_existing_plan(
        dataset["weeklyPlan"],
        TOMORROW_DATE,
        candidates[0],
    )

    before = deepcopy(dataset)

    result, events = request_coaching(
        client, headers_a, TOMORROW, endpoint
    )

    assert result["success"] is True

    assert card_ids(result) == candidate_ids(candidates)

    assert "이미 등록된 운동 계획" in result["answer"]

    assert RANKING_GUIDANCE not in result["answer"]

    assert dataset == before

    assert_stream_cards(events, result)
    assert_saved_cards(client, headers_a, result)


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_reranking_without_history(
    ranking_api,
    headers_a,
    endpoint,
):

    client, state, candidates = ranking_api

    state["users"][USER_A]["history"] = []

    result, events = request_coaching(
        client, headers_a, TOMORROW, endpoint
    )

    assert result["success"] is True

    assert card_ids(result) == candidate_ids(candidates)

    assert RANKING_GUIDANCE not in result["answer"]

    assert_stream_cards(events, result)
    assert_saved_cards(client, headers_a, result)


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_updated_history_changes_ranking(
    ranking_api,
    headers_a,
    endpoint,
):

    client, state, candidates = ranking_api

    upper, core, lower = candidate_ids(candidates)

    first, _ = request_coaching(
        client, headers_a, TOMORROW, endpoint
    )

    assert first["success"] is True

    assert card_ids(first) == [core, lower, upper]

    # 동일 사용자의 운동 이력 변경을 신규 요청에 반영
    state["users"][USER_A]["history"] = [
        make_recent_history(candidates[1])
    ]

    second, events = request_coaching(
        client, headers_a, TOMORROW, endpoint
    )

    assert second["success"] is True

    assert card_ids(second) == [upper, lower, core]

    assert_stream_cards(events, second)
    assert_saved_cards(client, headers_a, second)


def test_rest_sse_ranking_parity(
    ranking_api,
    headers_a,
):

    client, state, candidates = ranking_api

    rest, _ = request_coaching(
        client, headers_a, TOMORROW, BASE
    )

    stream, events = request_coaching(
        client, headers_a, TOMORROW, BASE + "/stream"
    )

    assert rest["success"] is True
    assert stream["success"] is True

    assert rest["answer"] == stream["answer"]

    assert rest["recommended_routines"] == (
        stream["recommended_routines"]
    )

    assert rest["tools_used"] == stream["tools_used"]

    assert_stream_cards(events, stream)
