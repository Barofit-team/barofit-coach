from copy import deepcopy
from datetime import datetime, date, timedelta
from contextlib import asynccontextmanager

import httpx
import pytest

from app.main import app

from app.api.backend_agent_dependencies import (
    get_authenticated_backend_factory,
)

from app.clients.secure_backend import (
    SecureBackendClient,
)

from app.security.credential_context import (
    require_backend_credentials,
)

from app.services.backend_coaching import (
    tomorrow,
    posture,
    weekly,
)

from tests.integration.test_authenticated_chat import (
    authenticated_client,
    signing_key,
    headers_a,
    headers_b,
    USER_A,
    USER_B,
)

from tests.integration.test_authenticated_mcp_chat_api import (
    BASE,
    ORIGIN,
    TOMORROW,
    POSTURE,
    WEEKLY,
    parse_events,
)

from tests.integration.coaching_e2e_fixtures import (
    TODAY,
    TOMORROW_DATE,
    WEEK_START,
    SEOUL,
    make_user_dataset,
    make_empty_plan,
    add_existing_plan,
)


PROFILE_PATH = "/api/v1/users/me"

PLAN_PATH = "/api/v1/workout-plans"

HISTORY_PATH = (
    "/api/v1/workout-sessions/history"
)

RECOMMENDATION_PATH = (
    "/api/v1/routine-templates/recommendations"
)


@pytest.fixture
def e2e_api(authenticated_client, monkeypatch):

    # 날짜 의존성을 제거한 코칭 테스트 환경
    for module in [
        tomorrow,
        posture,
        weekly,
    ]:

        monkeypatch.setattr(
            module,
            "resolve_today",
            lambda today=None: (
                TODAY if today is None else today
            ),
        )

    state = {
        "requests": [],
        "opened": 0,
        "closed": 0,

        "users": {
            USER_A: make_user_dataset(USER_A),

            USER_B: make_user_dataset(
                USER_B,
                second_user=True,
            ),
        },
    }

    @asynccontextmanager
    async def backend_factory():

        credentials = require_backend_credentials()

        user_id = credentials.user_id

        state["opened"] += 1

        def handler(request):

            assert request.method == "GET"

            assert request.headers["Authorization"] == (
                credentials.authorization_headers()[
                    "Authorization"
                ]
            )

            assert user_id in state["users"]

            dataset = state["users"][user_id]

            path = request.url.path

            query = dict(request.url.params)

            state["requests"].append({
                "user_id": user_id,
                "path": path,
                "query": query,
                "method": request.method,
            })

            if path == PROFILE_PATH:

                payload = dataset["account"]

            elif path == PLAN_PATH:

                requested_week = date.fromisoformat(
                    query["weekStart"]
                )

                if requested_week == WEEK_START:

                    payload = dataset["weeklyPlan"]

                else:

                    payload = make_empty_plan(
                        requested_week
                    )

            elif path == HISTORY_PATH:

                start = date.fromisoformat(
                    query["startDate"]
                )

                end = date.fromisoformat(
                    query["endDate"]
                )

                payload = []

                for item in dataset["history"]:

                    ended = datetime.fromisoformat(
                        item["session"]["endedAt"]
                        .replace("Z", "+00:00")
                    )

                    workout_date = (
                        ended.astimezone(SEOUL).date()
                    )

                    if start <= workout_date <= end:

                        payload.append(item)

            elif path in {
                "/api/v1/workout-plans/weekly-progress",
                "/api/v1/workout-sessions/weekly-progress",
                "/api/v1/statistics/summary",
            }:

                from tests.integration.weekly_e2e_fixtures import (
                    resolve_weekly_response,
                )

                payload = resolve_weekly_response(
                    dataset,
                    path,
                    query,
                )

            elif path == RECOMMENDATION_PATH:

                payload = dataset[
                    "recommendations"
                ]

            elif (
                path.startswith(
                    "/api/v1/reports/sessions/"
                )
                and path.endswith("/result")
            ):

                from tests.integration.posture_e2e_fixtures import (
                    resolve_report_response,
                )

                status, report = resolve_report_response(
                    dataset,
                    path,
                )

                return httpx.Response(
                    status,
                    json=report,
                )

            else:

                pytest.fail(
                    f"Unexpected endpoint: {path}"
                )

            return httpx.Response(
                200,
                json=deepcopy(payload),
            )

        try:

            async with SecureBackendClient(
                base_url=ORIGIN,
                trusted_origins=[ORIGIN],
                user_id=user_id,
                transport=httpx.MockTransport(
                    handler
                ),
            ) as backend:

                yield backend

        finally:

            state["closed"] += 1

    previous = app.dependency_overrides.get(
        get_authenticated_backend_factory
    )

    app.dependency_overrides[
        get_authenticated_backend_factory
    ] = lambda: backend_factory

    try:

        yield authenticated_client, state

    finally:

        if previous is None:

            app.dependency_overrides.pop(
                get_authenticated_backend_factory,
                None,
            )

        else:

            app.dependency_overrides[
                get_authenticated_backend_factory
            ] = previous


def request_coaching(
    client,
    headers,
    question,
    endpoint=BASE,
):

    response = client.post(
        endpoint,
        headers=headers,
        json={"message": question},
    )

    assert response.status_code == 200

    if endpoint == BASE:

        return response.json(), []

    events = parse_events(response)

    assert events[0][0] == "start"

    assert events[-1][0] == "done", events

    return events[-1][1], events


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_tomorrow_valid_recommendation(
    e2e_api,
    headers_a,
    endpoint,
):

    client, state = e2e_api

    dataset = state["users"][USER_A]

    expected = dataset[
        "recommendations"
    ]["recommendations"][0]

    template = expected["template"]

    result, events = request_coaching(
        client,
        headers_a,
        TOMORROW,
        endpoint,
    )

    assert result["success"] is True

    assert result["tools_used"] == [
        "get_tomorrow_coaching"
    ]

    assert result["response_type"] == (
        "routine_recommendation"
    )

    assert result["mock_mode"] is True
    assert result["mock_llm"] is True

    assert len(
        result["recommended_routines"]
    ) == 1

    card = result["recommended_routines"][0]

    # Backend UUID 및 실제 추천 구성 유지
    assert card["routine_id"] == template["id"]

    assert card["name"] == template["name"]

    assert card["category"] == template["category"]

    assert card["exercises"] == [
        "푸시업",
    ]

    assert card["exercise_count"] == 1

    assert card["estimated_kcal"] == (
        expected["estimatedKcal"]
    )

    # 제공되지 않은 예상 운동 시간은 생성하지 않음
    assert card["estimated_minutes"] is None

    assert card["is_mock"] is True

    assert "추천 루틴 1개" in result["answer"]

    assert "개발용 테스트 데이터" in result["answer"]

    paths = [
        item["path"]
        for item in state["requests"]
    ]

    assert paths == [
        PROFILE_PATH,
        PLAN_PATH,
        HISTORY_PATH,
        RECOMMENDATION_PATH,
    ]

    assert state["opened"] == 1
    assert state["closed"] == 1

    if events:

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
def test_tomorrow_existing_plan_preserved(
    e2e_api,
    headers_a,
    endpoint,
):

    client, state = e2e_api

    dataset = state["users"][USER_A]

    recommendation = dataset[
        "recommendations"
    ]["recommendations"][0]

    add_existing_plan(
        dataset["weeklyPlan"],
        TOMORROW_DATE,
        recommendation,
    )

    before = deepcopy(
        dataset["weeklyPlan"]
    )

    result, _ = request_coaching(
        client,
        headers_a,
        TOMORROW,
        endpoint,
    )

    assert result["success"] is True

    assert "이미 등록된 운동 계획" in (
        result["answer"]
    )

    assert "기존 계획을 우선" in (
        result["answer"]
    )

    # 코칭 요청으로 기존 일정이 수정되지 않음
    assert dataset["weeklyPlan"] == before

    assert all(
        item["method"] == "GET"
        for item in state["requests"]
    )


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_tomorrow_empty_recommendations(
    e2e_api,
    headers_a,
    endpoint,
):

    client, state = e2e_api

    dataset = state["users"][USER_A]

    dataset["recommendations"][
        "recommendations"
    ] = []

    result, events = request_coaching(
        client,
        headers_a,
        TOMORROW,
        endpoint,
    )

    assert result["success"] is True

    assert result["response_type"] == "text"

    assert result["recommended_routines"] == []

    assert "추천 루틴이 없어요" in (
        result["answer"]
    )

    assert not any(
        name == "routine_cards"
        for name, _ in events
    )


def test_tomorrow_unknown_calories_preserved(
    e2e_api,
    headers_a,
):

    client, state = e2e_api

    dataset = state["users"][USER_A]

    dataset["recommendations"][
        "recommendations"
    ][0]["estimatedKcal"] = None

    result, _ = request_coaching(
        client,
        headers_a,
        TOMORROW,
    )

    assert result["success"] is True

    card = result[
        "recommended_routines"
    ][0]

    # 결측값을 0 또는 임의의 수치로 변환하지 않음
    assert card["estimated_kcal"] is None

    assert card["estimated_minutes"] is None


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_tomorrow_cards_persisted(
    e2e_api,
    headers_a,
    endpoint,
):

    client, _ = e2e_api

    result, _ = request_coaching(
        client,
        headers_a,
        TOMORROW,
        endpoint,
    )

    assert result["success"] is True

    assert result["recommended_routines"]

    history_response = client.get(
        BASE + "/sessions/" + result["session_id"],
        headers=headers_a,
    )

    assert history_response.status_code == 200

    history = history_response.json()

    assert len(history["messages"]) == 2

    message = history["messages"][1]

    assert message["role"] == "assistant"

    assert message["content"] == result["answer"]

    assert message["recommended_routines"] == (
        result["recommended_routines"]
    )


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_tomorrow_user_specific_recommendations(
    e2e_api,
    headers_a,
    headers_b,
    endpoint,
):

    client, state = e2e_api

    first, _ = request_coaching(
        client,
        headers_a,
        TOMORROW,
        endpoint,
    )

    second, _ = request_coaching(
        client,
        headers_b,
        TOMORROW,
        endpoint,
    )

    assert first["success"] is True
    assert second["success"] is True

    first_card = first[
        "recommended_routines"
    ][0]

    second_card = second[
        "recommended_routines"
    ][0]

    first_expected = state["users"][USER_A][
        "recommendations"
    ]["recommendations"][0]["template"]

    second_expected = state["users"][USER_B][
        "recommendations"
    ]["recommendations"][0]["template"]

    assert first_card["routine_id"] == (
        first_expected["id"]
    )

    assert second_card["routine_id"] == (
        second_expected["id"]
    )

    assert first_card["routine_id"] != (
        second_card["routine_id"]
    )

    assert first_card["exercises"] == [
        "푸시업",
    ]

    assert second_card["exercises"] == [
        "스쿼트",
    ]

    assert first_card["category"] == "UPPER_BODY"

    assert second_card["category"] == "LOWER_BODY"

    # 다른 사용자 추천 카드가 섞이지 않는지 검증
    assert second_card["routine_id"] not in str(first)

    assert first_card["routine_id"] not in str(second)

    response = client.get(
        BASE + "/sessions/" + first["session_id"],
        headers=headers_b,
    )

    assert response.status_code == 404

    assert {
        item["user_id"]
        for item in state["requests"]
    } == {
        USER_A,
        USER_B,
    }

    assert state["opened"] == 2
    assert state["closed"] == 2


@pytest.mark.asyncio
async def test_tomorrow_populated_projection(
    monkeypatch,
):

    import json

    from app.security.credential_context import (
        bind_backend_credentials,
    )

    from services.mcp.authenticated_client import (
        open_authenticated_mcp,
    )

    from app.services.backend_coaching.llm_prompt_builder import (
        build_coaching_prompt,
    )

    from tests.unit.test_secure_backend import (
        make_credentials,
        make_client,
        TOKEN_A,
    )

    monkeypatch.setattr(
        tomorrow,
        "resolve_today",
        lambda today=None: TODAY,
    )

    credentials = make_credentials()

    dataset = make_user_dataset(
        credentials.user_id
    )

    def handler(request):

        assert request.method == "GET"

        assert request.headers["Authorization"] == (
            f"Bearer {TOKEN_A}"
        )

        path = request.url.path

        if path == PROFILE_PATH:

            payload = dataset["account"]

        elif path == PLAN_PATH:

            payload = dataset["weeklyPlan"]

        elif path == HISTORY_PATH:

            payload = dataset["history"]

        elif path == RECOMMENDATION_PATH:

            payload = dataset[
                "recommendations"
            ]

        else:

            pytest.fail("Unexpected endpoint")

        return httpx.Response(
            200,
            json=deepcopy(payload),
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials,
            handler,
        ) as backend:

            async with open_authenticated_mcp(
                backend
            ) as mcp:

                payload = await mcp.execute(
                    "get_tomorrow_coaching",
                    {},
                )

                prompt = build_coaching_prompt(
                    "get_tomorrow_coaching",
                    payload,
                )

    data = json.loads(
        prompt.data_message
    )["data"]

    assert payload["recentPerformedSessions"] == 2

    assert payload["recentExerciseIds"] == [
        "pushup",
    ]

    assert data["recentPerformedSessions"] == 2

    assert data["isOnboarded"] is True

    assert data["planSaved"] is False

    assert data["hasExistingPlan"] is False

    assert data["profile"][
        "weeklyWorkoutDays"
    ] == 4

    assert len(data["recommendations"]) == 1

    assert data["recommendations"][0][
        "candidateRef"
    ] == 1

    card = payload[
        "recommended_routines"
    ][0]

    # 실제 루틴 UUID는 내부에 유지하고 LLM에는 제외
    assert card["routine_id"] not in (
        prompt.data_message
    )

    assert credentials.user_id not in (
        prompt.data_message
    )

    assert TOKEN_A not in prompt.data_message

    assert card["name"] not in (
        prompt.data_message
    )
