from copy import deepcopy
from uuid import uuid4

import pytest

from tests.integration.test_coaching_e2e import (
    e2e_api,
    request_coaching,
    authenticated_client,
    signing_key,
    headers_a,
    headers_b,
    BASE,
    TOMORROW,
    POSTURE,
    WEEKLY,
    USER_A,
    USER_B,
    parse_events,
)

from tests.integration.test_weekly_coaching_e2e import (
    weekly_api,
)


def decode_response(response, endpoint):

    assert response.status_code == 200

    if endpoint == BASE:
        return response.json(), []

    events = parse_events(response)

    assert events[-1][0] == "done", events

    return events[-1][1], events


def assert_single_usage(client, headers):

    response = client.get(
        BASE + "/usage",
        headers=headers,
    )

    assert response.status_code == 200

    usage = response.json()

    assert usage["used"] == 1
    assert usage["reserved"] == 0


def assert_card_events(result, events):

    cards = [
        payload["recommended_routines"]
        for name, payload in events
        if name == "routine_cards"
    ]

    assert cards == [
        result["recommended_routines"]
    ]

    answer = "".join(
        payload["text"]
        for name, payload in events
        if name == "delta"
    )

    assert answer == result["answer"]


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_populated_card_replay(
    e2e_api,
    headers_a,
    endpoint,
):

    client, state = e2e_api

    headers = {
        **headers_a,
        "Idempotency-Key": str(uuid4()),
    }

    body = {"message": TOMORROW}

    response = client.post(
        endpoint,
        headers=headers,
        json=body,
    )

    first, first_events = decode_response(
        response,
        endpoint,
    )

    assert first["success"] is True

    assert first["recommended_routines"]

    request_count = len(state["requests"])

    # 최초 응답 이후 Backend 추천 결과 변경
    recommendations = state["users"][USER_A][
        "recommendations"
    ]["recommendations"]

    recommendations.clear()

    replay_response = client.post(
        endpoint,
        headers=headers,
        json=body,
    )

    replay, replay_events = decode_response(
        replay_response,
        endpoint,
    )

    assert replay == first

    assert len(state["requests"]) == request_count

    assert state["opened"] == 1
    assert state["closed"] == 1

    assert_single_usage(client, headers_a)

    if first_events:

        assert_card_events(first, first_events)

        assert_card_events(replay, replay_events)

        assert replay_response.headers[
            "X-Idempotency-Replayed"
        ] == "true"

    # 동일 요청이 대화 기록에 중복 저장되지 않음
    history = client.get(
        BASE + "/sessions/" + first["session_id"],
        headers=headers_a,
    ).json()

    assert len(history["messages"]) == 2

    assert history["messages"][1][
        "recommended_routines"
    ] == first["recommended_routines"]


def test_populated_rest_sse_parity(
    e2e_api,
    headers_a,
):

    client, state = e2e_api

    rest, _ = request_coaching(
        client,
        headers_a,
        TOMORROW,
    )

    sse, events = request_coaching(
        client,
        headers_a,
        TOMORROW,
        BASE + "/stream",
    )

    assert rest["success"] is True
    assert sse["success"] is True

    assert rest["recommended_routines"]

    # 별도 요청으로 생성된 세션 ID만 제외
    assert {
        key: value
        for key, value in rest.items()
        if key != "session_id"
    } == {
        key: value
        for key, value in sse.items()
        if key != "session_id"
    }

    assert_card_events(sse, events)

    assert state["opened"] == 2
    assert state["closed"] == 2


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_populated_replay_isolated_by_owner(
    e2e_api,
    headers_a,
    headers_b,
    endpoint,
):

    client, state = e2e_api

    key = str(uuid4())

    first_headers = {
        **headers_a,
        "Idempotency-Key": key,
    }

    second_headers = {
        **headers_b,
        "Idempotency-Key": key,
    }

    body = {"message": TOMORROW}

    first, _ = decode_response(
        client.post(
            endpoint,
            headers=first_headers,
            json=body,
        ),
        endpoint,
    )

    second, _ = decode_response(
        client.post(
            endpoint,
            headers=second_headers,
            json=body,
        ),
        endpoint,
    )

    assert first["success"] is True
    assert second["success"] is True

    first_id = first["recommended_routines"][0][
        "routine_id"
    ]

    second_id = second["recommended_routines"][0][
        "routine_id"
    ]

    assert first_id != second_id

    assert first["session_id"] != second["session_id"]

    # 동일한 키를 사용해도 사용자별 응답을 반환
    for headers, expected in [
        (first_headers, first),
        (second_headers, second),
    ]:

        replay, _ = decode_response(
            client.post(
                endpoint,
                headers=headers,
                json=body,
            ),
            endpoint,
        )

        assert replay == expected

        assert_single_usage(client, headers)

    assert state["opened"] == 2
    assert state["closed"] == 2


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
@pytest.mark.parametrize(
    "source",
    [
        "routine",
        "workout",
        "both",
    ],
)
def test_future_completion_rejected(
    weekly_api,
    headers_a,
    endpoint,
    source,
):

    client, state = weekly_api

    dataset = state["users"][USER_A]

    dates = [
        "2026-12-07",
        "2026-12-11",
    ]

    if source in {"routine", "both"}:

        dataset["weeklyGoalProgress"][
            "completedDates"
        ] = dates.copy()

    if source in {"workout", "both"}:

        dataset["workoutWeeklyProgress"][
            "completedDates"
        ] = dates.copy()

    response = client.post(
        endpoint,
        headers=headers_a,
        json={"message": WEEKLY},
    )

    assert response.status_code == 200

    if endpoint == BASE:

        result = response.json()

        assert result["success"] is False

        assert result["error"] == (
            "invalid_backend_response"
        )

    else:

        events = parse_events(response)

        assert events[-1][0] == "error"

        assert events[-1][1]["code"] == (
            "invalid_backend_response"
        )

        assert not any(
            name in {"done", "delta", "routine_cards"}
            for name, _ in events
        )

    # 잘못된 완료 기록으로 일정 조회 및 추천을 계속하지 않음
    assert not any(
        item["path"] == "/api/v1/workout-plans"
        for item in state["requests"]
    )

    assert state["opened"] == 1
    assert state["closed"] == 1

    usage = client.get(
        BASE + "/usage",
        headers=headers_a,
    ).json()

    assert usage["used"] == 0
    assert usage["reserved"] == 0


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_weekly_goal_mismatch_holds_recommendation(
    weekly_api,
    headers_a,
    endpoint,
):

    client, state = weekly_api

    dataset = state["users"][USER_A]

    # Routine 목표는 4일, 프로필 목표는 3일
    dataset["account"]["profile"][
        "weeklyWorkoutDays"
    ] = 3

    before = deepcopy(dataset["weeklyPlan"])

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
        endpoint,
    )

    assert result["success"] is True

    assert "운동 프로필과 이번 주 운동 목표" in (
        result["answer"]
    )

    assert "일치하지 않아요" in result["answer"]

    assert "목표 달성률은" not in result["answer"]

    assert "추가 운동 후보 날짜" not in (
        result["answer"]
    )

    assert "자동으로 저장되지 않아요" in (
        result["answer"]
    )

    assert result["recommended_routines"] == []

    assert dataset["weeklyPlan"] == before

    assert state["opened"] == state["closed"] == 1


from tests.integration.test_weekly_coaching_e2e import (
    weekly_mcp_backend,
    execute_weekly_pipeline,
)


@pytest.mark.asyncio
async def test_weekly_goal_mismatch_projection(
    weekly_mcp_backend,
):

    credentials, dataset, backend = weekly_mcp_backend

    dataset["account"]["profile"][
        "weeklyWorkoutDays"
    ] = 3

    payload, data, _ = (
        await execute_weekly_pipeline(
            credentials,
            backend,
        )
    )

    assert payload["weeklyGoalConsistent"] is False

    assert data["weeklyGoalConsistent"] is False

    assert data["completedDatesConsistent"] is True

    assert data["weeklyGoal"] == 4

    assert data["profile"]["weeklyWorkoutDays"] == 3

    assert data["suggestedDates"] == []

    assert data["planSaved"] is False


@pytest.mark.asyncio
async def test_weekly_consistent_goal_projection(
    weekly_mcp_backend,
):

    credentials, _, backend = weekly_mcp_backend

    payload, data, _ = (
        await execute_weekly_pipeline(
            credentials,
            backend,
        )
    )

    assert payload["weeklyGoalConsistent"] is True

    assert data["weeklyGoalConsistent"] is True

    assert data["suggestedDates"] == [
        "2026-12-10",
        "2026-12-12",
    ]


@pytest.mark.parametrize(
    "case",
    ["false_consistency", "unsafe_dates"],
)
@pytest.mark.asyncio
async def test_invalid_goal_projection_rejected(
    weekly_mcp_backend,
    case,
):

    from app.services.backend_coaching.llm_projection import (
        project_for_llm,
    )

    from app.services.backend_coaching.llm_validation import (
        ProjectionError,
    )

    credentials, _, backend = weekly_mcp_backend

    payload, _, _ = (
        await execute_weekly_pipeline(
            credentials,
            backend,
        )
    )

    # 프로필과 Routine 목표 불일치 구성
    payload["profile"]["weeklyWorkoutDays"] = 3

    if case == "false_consistency":

        payload["weeklyGoalConsistent"] = True

        payload["suggestedDates"] = []

    else:

        payload["weeklyGoalConsistent"] = False

        payload["suggestedDates"] = [
            "2026-12-10",
        ]

    with pytest.raises(ProjectionError):

        project_for_llm(
            "get_weekly_coaching",
            payload,
        )
