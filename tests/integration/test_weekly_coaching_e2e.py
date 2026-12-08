from copy import deepcopy
from datetime import date

import httpx
import pytest

from tests.integration.test_coaching_e2e import (
    e2e_api,
    request_coaching,
    authenticated_client,
    signing_key,
    headers_a,
    headers_b,
    BASE,
    WEEKLY,
    USER_A,
    USER_B,
    PROFILE_PATH,
    PLAN_PATH,
    parse_events,
)

from tests.integration.coaching_e2e_fixtures import (
    TODAY,
    WEEK_START,
    make_user_dataset,
    add_existing_plan,
)

from tests.integration.weekly_e2e_fixtures import (
    build_weekly_dataset,
    set_weekly_progress,
    resolve_weekly_response,
    GOAL_PATH,
    WORKOUT_PROGRESS_PATH,
    ANALYTICS_PATH,
    WEEKLY_PATHS,
)


TOOL = "get_weekly_coaching"


@pytest.fixture
def weekly_api(e2e_api):

    client, state = e2e_api

    for dataset in state["users"].values():

        build_weekly_dataset(dataset)

    return client, state


def add_plan(dataset, planned_date):

    recommendation = dataset["recommendations"][
        "recommendations"
    ][0]

    add_existing_plan(
        dataset["weeklyPlan"],
        date.fromisoformat(planned_date),
        recommendation,
    )


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_weekly_valid_response(
    weekly_api,
    headers_a,
    endpoint,
):

    client, state = weekly_api

    dataset = state["users"][USER_A]

    before = deepcopy(dataset)

    result, events = request_coaching(
        client,
        headers_a,
        WEEKLY,
        endpoint,
    )

    assert result["success"] is True

    assert result["tools_used"] == [TOOL]

    assert result["response_type"] == "text"

    assert result["recommended_routines"] == []

    assert result["mock_mode"] is True
    assert result["mock_llm"] is True

    assert "2일 남았어요" in result["answer"]

    # 연속 운동을 피한 신규 후보 날짜
    assert "2026-12-10" in result["answer"]
    assert "2026-12-12" in result["answer"]

    assert "자동으로 저장되지 않아요" in (
        result["answer"]
    )

    assert "개발용 테스트 데이터" in (
        result["answer"]
    )

    assert dataset == before

    assert [
        item["path"]
        for item in state["requests"]
    ] == [
        PROFILE_PATH,
        GOAL_PATH,
        WORKOUT_PROGRESS_PATH,
        ANALYTICS_PATH,
        PLAN_PATH,
    ]

    assert all(
        item["method"] == "GET"
        for item in state["requests"]
    )

    assert state["opened"] == 1
    assert state["closed"] == 1

    if events:

        reconstructed = "".join(
            payload["text"]
            for name, payload in events
            if name == "delta"
        )

        assert reconstructed == result["answer"]

        assert not any(
            name == "routine_cards"
            for name, _ in events
        )


def test_weekly_rest_sse_parity(
    weekly_api,
    headers_a,
):

    client, state = weekly_api

    rest, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
    )

    sse, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
        BASE + "/stream",
    )

    for field in [
        "answer",
        "tools_used",
        "success",
        "response_type",
        "recommended_routines",
        "mock_mode",
        "mock_llm",
    ]:

        assert rest[field] == sse[field], field

    assert state["opened"] == 2
    assert state["closed"] == 2


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_weekly_existing_plan_preserved(
    weekly_api,
    headers_a,
    endpoint,
):

    client, state = weekly_api

    dataset = state["users"][USER_A]

    add_plan(dataset, "2026-12-10")

    before = deepcopy(dataset["weeklyPlan"])

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
        endpoint,
    )

    assert result["success"] is True

    assert "2일 남았어요" in result["answer"]

    assert "기존 운동 계획 1일" in result["answer"]

    # 기존 목요일 일정과 인접하지 않는 토요일 추천
    assert "2026-12-12" in result["answer"]

    assert dataset["weeklyPlan"] == before

    assert all(
        item["method"] == "GET"
        for item in state["requests"]
    )


def test_weekly_existing_plans_cover_goal(
    weekly_api,
    headers_a,
):

    client, state = weekly_api

    dataset = state["users"][USER_A]

    add_plan(dataset, "2026-12-10")
    add_plan(dataset, "2026-12-12")

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
    )

    assert result["success"] is True

    assert "기존 운동 계획 2일" in result["answer"]

    assert "추가 운동 후보 날짜" not in (
        result["answer"]
    )


def test_weekly_past_plan_not_counted(
    weekly_api,
    headers_a,
):

    client, state = weekly_api

    dataset = state["users"][USER_A]

    # 이미 지난 일정은 미래 운동 계획에 포함하지 않음
    add_plan(dataset, "2026-12-07")

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
    )

    assert result["success"] is True

    assert "기존 운동 계획 0일" in result["answer"]

    assert "2026-12-10" in result["answer"]
    assert "2026-12-12" in result["answer"]


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_weekly_goal_already_achieved(
    weekly_api,
    headers_a,
    endpoint,
):

    client, state = weekly_api

    dataset = state["users"][USER_A]

    set_weekly_progress(
        dataset,
        goal=2,
        completed_dates=[
            "2026-12-07",
            "2026-12-08",
        ],
    )

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
        endpoint,
    )

    assert result["success"] is True

    assert "이미 달성했어요" in result["answer"]

    assert "추가 운동 후보 날짜" not in (
        result["answer"]
    )


def test_weekly_goal_exceeded(
    weekly_api,
    headers_a,
):

    client, state = weekly_api

    dataset = state["users"][USER_A]

    set_weekly_progress(
        dataset,
        goal=2,
        completed_dates=[
            "2026-12-07",
            "2026-12-08",
            "2026-12-09",
        ],
    )

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
    )

    assert result["success"] is True

    assert "이미 달성했어요" in result["answer"]

    assert "-1일" not in result["answer"]

    assert "추가 운동 후보 날짜" not in (
        result["answer"]
    )


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_weekly_inconsistent_completion_dates(
    weekly_api,
    headers_a,
    endpoint,
):

    client, state = weekly_api

    dataset = state["users"][USER_A]

    set_weekly_progress(
        dataset,
        goal=4,
        completed_dates=[
            "2026-12-07",
            "2026-12-08",
        ],
        workout_dates=[
            "2026-12-07",
        ],
    )

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
        endpoint,
    )

    assert result["success"] is True

    assert "완료 기록이 일치하지 않아요" in (
        result["answer"]
    )

    assert "추가 운동 후보 날짜" not in (
        result["answer"]
    )

    assert "자동으로 저장되지 않아요" in (
        result["answer"]
    )


def test_weekly_same_count_different_dates(
    weekly_api,
    headers_a,
):

    client, state = weekly_api

    dataset = state["users"][USER_A]

    set_weekly_progress(
        dataset,
        goal=4,
        completed_dates=[
            "2026-12-07",
            "2026-12-08",
        ],
        workout_dates=[
            "2026-12-07",
            "2026-12-09",
        ],
    )

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
    )

    assert result["success"] is True

    # 완료 일수만 같아도 날짜가 다르면 추천 보류
    assert "완료 기록이 일치하지 않아요" in (
        result["answer"]
    )

    assert "추가 운동 후보 날짜" not in (
        result["answer"]
    )


@pytest.mark.parametrize(
    "session_count",
    [0, 1, 5],
)
def test_weekly_analytics_count_independent(
    weekly_api,
    headers_a,
    session_count,
):

    client, state = weekly_api

    dataset = state["users"][USER_A]

    set_weekly_progress(
        dataset,
        goal=4,
        completed_dates=[
            "2026-12-07",
            "2026-12-08",
        ],
        session_count=session_count,
    )

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
    )

    assert result["success"] is True

    # Analytics 세션 수를 완료 일수로 사용하지 않음
    assert "2일 남았어요" in result["answer"]

    assert "2026-12-10" in result["answer"]
    assert "2026-12-12" in result["answer"]

    assert "일치하지 않아요" not in (
        result["answer"]
    )


def test_weekly_insufficient_rest_days(
    weekly_api,
    headers_a,
):

    client, state = weekly_api

    dataset = state["users"][USER_A]

    set_weekly_progress(
        dataset,
        goal=6,
        completed_dates=[
            "2026-12-07",
            "2026-12-08",
        ],
    )

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
    )

    assert result["success"] is True

    assert "4일 남았어요" in result["answer"]

    assert "2026-12-10" in result["answer"]
    assert "2026-12-12" in result["answer"]

    assert "무리하게 몰아서" in result["answer"]


def test_weekly_completed_today_not_recommended(
    weekly_api,
    headers_a,
):

    client, state = weekly_api

    dataset = state["users"][USER_A]

    set_weekly_progress(
        dataset,
        goal=4,
        completed_dates=[
            "2026-12-08",
            "2026-12-09",
        ],
    )

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
    )

    assert result["success"] is True

    assert "2026-12-11" in result["answer"]
    assert "2026-12-13" in result["answer"]

    assert "2026-12-09" not in result["answer"]


def test_weekly_sunday_boundary(
    weekly_api,
    headers_a,
    monkeypatch,
):

    from app.services.backend_coaching import weekly

    monkeypatch.setattr(
        weekly,
        "resolve_today",
        lambda today=None: date(2026, 12, 13),
    )

    client, state = weekly_api

    dataset = state["users"][USER_A]

    set_weekly_progress(
        dataset,
        goal=4,
        completed_dates=[
            "2026-12-07",
            "2026-12-08",
        ],
    )

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
    )

    assert result["success"] is True

    assert "2026-12-13" in result["answer"]

    # 다음 주 날짜를 이번 주 목표에 포함하지 않음
    assert "2026-12-14" not in result["answer"]

    assert "무리하게 몰아서" in result["answer"]

    analytics = [
        item for item in state["requests"]
        if item["path"] == ANALYTICS_PATH
    ]

    assert analytics[0]["query"] == {
        "startDate": "2026-12-07",
        "endDate": "2026-12-13",
    }


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
@pytest.mark.parametrize(
    "invalid_case",
    [
        "duplicate_dates",
        "count_mismatch",
        "invalid_goal_progress",
    ],
)
def test_weekly_invalid_progress_rejected(
    weekly_api,
    headers_a,
    endpoint,
    invalid_case,
):

    client, state = weekly_api

    progress = state["users"][USER_A][
        "weeklyGoalProgress"
    ]

    if invalid_case == "duplicate_dates":

        progress["completedDates"] = [
            "2026-12-07",
            "2026-12-07",
        ]

    elif invalid_case == "count_mismatch":

        progress["completedCount"] = 3

    else:

        progress["goalProgress"] = 4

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

        assert result["recommended_routines"] == []

    else:

        events = parse_events(response)

        assert events[-1][0] == "error"

        assert events[-1][1]["code"] == (
            "invalid_backend_response"
        )

        assert not any(
            name in {"done", "delta"}
            for name, _ in events
        )

    assert state["opened"] == state["closed"]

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
def test_weekly_user_data_isolation(
    weekly_api,
    headers_a,
    headers_b,
    endpoint,
):

    client, state = weekly_api

    first_dataset = state["users"][USER_A]

    second_dataset = state["users"][USER_B]

    add_plan(first_dataset, "2026-12-10")

    set_weekly_progress(
        second_dataset,
        goal=3,
        completed_dates=[
            "2026-12-07",
            "2026-12-08",
            "2026-12-09",
        ],
    )

    first, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
        endpoint,
    )

    second, _ = request_coaching(
        client,
        headers_b,
        WEEKLY,
        endpoint,
    )

    assert first["success"] is True
    assert second["success"] is True

    assert "2일 남았어요" in first["answer"]

    assert "기존 운동 계획 1일" in first["answer"]

    assert "2026-12-12" in first["answer"]

    assert "이미 달성했어요" in second["answer"]

    assert "추가 운동 후보 날짜" not in (
        second["answer"]
    )

    assert "이미 달성했어요" not in (
        first["answer"]
    )

    assert "2026-12-12" not in second["answer"]

    for user_id in [USER_A, USER_B]:

        requests = [
            item["path"]
            for item in state["requests"]
            if item["user_id"] == user_id
        ]

        assert requests == [
            PROFILE_PATH,
            GOAL_PATH,
            WORKOUT_PROGRESS_PATH,
            ANALYTICS_PATH,
            PLAN_PATH,
        ]

    response = client.get(
        BASE + "/sessions/" + first["session_id"],
        headers=headers_b,
    )

    assert response.status_code == 404

    assert state["opened"] == 2
    assert state["closed"] == 2


@pytest.fixture
def weekly_mcp_backend(monkeypatch):

    from app.services.backend_coaching import weekly

    from tests.unit.test_secure_backend import (
        make_credentials,
        make_client,
        TOKEN_A,
    )

    monkeypatch.setattr(
        weekly,
        "resolve_today",
        lambda today=None: TODAY,
    )

    credentials = make_credentials()

    dataset = build_weekly_dataset(
        make_user_dataset(
            credentials.user_id
        )
    )

    def handler(request):

        assert request.method == "GET"

        assert request.headers["Authorization"] == (
            f"Bearer {TOKEN_A}"
        )

        path = request.url.path

        query = dict(request.url.params)

        if path == PROFILE_PATH:

            payload = dataset["account"]

        elif path == PLAN_PATH:

            assert query == {
                "weekStart": WEEK_START.isoformat(),
            }

            payload = dataset["weeklyPlan"]

        elif path in WEEKLY_PATHS:

            payload = resolve_weekly_response(
                dataset,
                path,
                query,
            )

        else:

            pytest.fail(
                f"Unexpected backend endpoint: {path}"
            )

        return httpx.Response(
            200,
            json=deepcopy(payload),
        )

    return (
        credentials,
        dataset,
        make_client(credentials, handler),
    )


async def execute_weekly_pipeline(
    credentials,
    backend,
):

    import json

    from app.security.credential_context import (
        bind_backend_credentials,
        get_current_credentials,
    )

    from services.mcp.authenticated_client import (
        open_authenticated_mcp,
    )

    from app.services.backend_coaching.llm_prompt_builder import (
        build_coaching_prompt,
    )

    with bind_backend_credentials(credentials):

        async with backend:

            async with open_authenticated_mcp(
                backend
            ) as mcp:

                payload = await mcp.execute(
                    TOOL,
                    {},
                )

                prompt = build_coaching_prompt(
                    TOOL,
                    payload,
                )

    assert get_current_credentials() is None

    data = json.loads(
        prompt.data_message
    )["data"]

    return payload, data, prompt


@pytest.mark.asyncio
async def test_weekly_populated_projection(
    weekly_mcp_backend,
):

    from tests.unit.test_secure_backend import (
        TOKEN_A,
    )

    credentials, dataset, backend = (
        weekly_mcp_backend
    )

    add_plan(dataset, "2026-12-10")

    payload, data, prompt = (
        await execute_weekly_pipeline(
            credentials,
            backend,
        )
    )

    assert data["isOnboarded"] is True

    assert data["weekStart"] == "2026-12-07"

    assert data["weeklyGoal"] == 4

    assert data["completedCount"] == 2

    assert data["remainingGoal"] == 2

    assert data["existingPlanDates"] == [
        "2026-12-10",
    ]

    assert data["suggestedDates"] == [
        "2026-12-12",
    ]

    assert data["remainingUnscheduledDays"] == 0

    assert data["completedDatesConsistent"] is True

    assert data["planSaved"] is False

    assert payload["progress"]["goalProgress"][
        "achievementRate"
    ] == 50.0

    assert data["analytics"][
        "aggregationMayBeDelayed"
    ] is True

    assert credentials.user_id not in (
        prompt.data_message
    )

    assert TOKEN_A not in prompt.data_message

    template = dataset["recommendations"][
        "recommendations"
    ][0]["template"]

    assert template["id"] not in (
        prompt.data_message
    )

    assert "answer" not in data

    assert "existingPlan" not in data


@pytest.mark.asyncio
async def test_weekly_analytics_delay_projection(
    weekly_mcp_backend,
):

    credentials, dataset, backend = (
        weekly_mcp_backend
    )

    dataset["analyticsSummary"] = {
        "sessionCount": 0,
        "totalDurationSeconds": 0,
        "totalReps": 0,
    }

    _, data, _ = await execute_weekly_pipeline(
        credentials,
        backend,
    )

    assert data["completedCount"] == 2

    assert data["remainingGoal"] == 2

    assert data["analytics"]["sessionCount"] == 0

    assert data["analytics"][
        "aggregationMayBeDelayed"
    ] is True

    assert data["suggestedDates"] == [
        "2026-12-10",
        "2026-12-12",
    ]


@pytest.mark.asyncio
async def test_weekly_inconsistent_projection(
    weekly_mcp_backend,
):

    credentials, dataset, backend = (
        weekly_mcp_backend
    )

    dataset["workoutWeeklyProgress"][
        "completedDates"
    ] = [
        "2026-12-07",
    ]

    _, data, _ = await execute_weekly_pipeline(
        credentials,
        backend,
    )

    assert data["completedDatesConsistent"] is False

    assert data["suggestedDates"] == []

    assert data["planSaved"] is False


@pytest.mark.asyncio
async def test_weekly_unmet_goal_projection(
    weekly_mcp_backend,
):

    credentials, dataset, backend = (
        weekly_mcp_backend
    )

    set_weekly_progress(
        dataset,
        goal=6,
        completed_dates=[
            "2026-12-07",
            "2026-12-08",
        ],
    )

    _, data, _ = await execute_weekly_pipeline(
        credentials,
        backend,
    )

    assert data["weeklyGoal"] == 6

    assert data["remainingGoal"] == 4

    assert data["suggestedDates"] == [
        "2026-12-10",
        "2026-12-12",
    ]

    assert data["remainingUnscheduledDays"] == 2


@pytest.mark.asyncio
async def test_weekly_achieved_goal_projection(
    weekly_mcp_backend,
):

    credentials, dataset, backend = (
        weekly_mcp_backend
    )

    set_weekly_progress(
        dataset,
        goal=2,
        completed_dates=[
            "2026-12-07",
            "2026-12-08",
            "2026-12-09",
        ],
    )

    _, data, _ = await execute_weekly_pipeline(
        credentials,
        backend,
    )

    assert data["completedCount"] == 3

    assert data["remainingGoal"] == 0

    assert data["remainingUnscheduledDays"] == 0

    assert data["suggestedDates"] == []


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_weekly_progress_disclosed(
    weekly_api,
    headers_a,
    endpoint,
):

    client, _ = weekly_api

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
        endpoint,
    )

    assert result["success"] is True

    assert "목표 4일 중 2일" in result["answer"]

    assert "목표 달성률은 50%" in result["answer"]


def test_weekly_achievement_rate_capped(
    weekly_api,
    headers_a,
):

    client, state = weekly_api

    set_weekly_progress(
        state["users"][USER_A],
        goal=2,
        completed_dates=[
            "2026-12-07",
            "2026-12-08",
            "2026-12-09",
        ],
    )

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
    )

    assert result["success"] is True

    assert "목표 2일 중 3일" in result["answer"]

    assert "목표 달성률은 100%" in result["answer"]

    assert "150%" not in result["answer"]


def test_weekly_inconsistent_progress_not_disclosed(
    weekly_api,
    headers_a,
):

    client, state = weekly_api

    state["users"][USER_A][
        "workoutWeeklyProgress"
    ]["completedDates"] = [
        "2026-12-07",
    ]

    result, _ = request_coaching(
        client,
        headers_a,
        WEEKLY,
    )

    assert result["success"] is True

    assert "완료 기록이 일치하지 않아요" in (
        result["answer"]
    )

    assert "목표 달성률은" not in result["answer"]
