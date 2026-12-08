import json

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

from tests.integration.test_authenticated_chat import (
    authenticated_client,
    signing_key,
    headers_a,
    headers_b,
    USER_A,
    USER_B,
)


BASE = "/api/v1/chat"

ORIGIN = "https://gateway.barofit.test"

TOMORROW = "내일 운동 루틴 추천해줘"
POSTURE = "내가 어려워하는 운동 개선점 알려줘"
WEEKLY = "이번 주 운동 계획 어떻게 해볼까"


def parse_events(response):

    events = []

    for block in response.text.split("\n\n"):

        if not block.strip():
            continue

        lines = block.splitlines()

        name = next(
            line[7:]
            for line in lines
            if line.startswith("event: ")
        )

        data = next(
            line[6:]
            for line in lines
            if line.startswith("data: ")
        )

        events.append(
            (name, json.loads(data))
        )

    return events


@pytest.fixture
def backend_api(authenticated_client):

    state = {
        "requests": [],
        "failure": False,
        "opened": 0,
        "closed": 0,
    }

    @asynccontextmanager
    async def backend_factory():

        credentials = require_backend_credentials()

        state["opened"] += 1

        def handler(request):

            # Backend 요청의 사용자 정보만 검증용으로 기록
            state["requests"].append({
                "user_id": credentials.user_id,
                "path": request.url.path,
                "method": request.method,
            })

            assert request.method == "GET"

            assert request.headers["Authorization"] == (
                credentials.authorization_headers()[
                    "Authorization"
                ]
            )

            if state["failure"]:

                raise httpx.ConnectError(
                    "private backend exception",
                    request=request,
                )

            if request.url.path == "/api/v1/users/me":

                return httpx.Response(
                    200,
                    json={
                        "id": credentials.user_id,
                        "role": "USER",
                        "isOnboarded": False,
                        "profile": None,
                    },
                )

            if request.url.path == (
                "/api/v1/workout-sessions/history"
            ):

                return httpx.Response(
                    200,
                    json=[],
                )

            pytest.fail("Unexpected backend endpoint")

        try:

            async with SecureBackendClient(
                base_url=ORIGIN,
                trusted_origins=[ORIGIN],
                user_id=credentials.user_id,
                transport=httpx.MockTransport(handler),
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


@pytest.mark.parametrize(
    "question,tool",
    [
        (TOMORROW, "get_tomorrow_coaching"),
        (POSTURE, "get_posture_coaching"),
        (WEEKLY, "get_weekly_coaching"),
    ],
)
def test_authenticated_rest_coaching(
    backend_api,
    headers_a,
    question,
    tool,
):

    client, state = backend_api

    response = client.post(
        BASE,
        headers=headers_a,
        json={"message": question},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["success"] is True

    assert result["tools_used"] == [tool]

    assert result["mock_mode"] is True

    assert result["mock_llm"] is True

    assert state["requests"]

    assert state["opened"] == state["closed"] == 1


@pytest.mark.parametrize(
    "question,tool",
    [
        (TOMORROW, "get_tomorrow_coaching"),
        (POSTURE, "get_posture_coaching"),
        (WEEKLY, "get_weekly_coaching"),
    ],
)
def test_authenticated_sse_coaching(
    backend_api,
    headers_a,
    question,
    tool,
):

    client, state = backend_api

    response = client.post(
        BASE + "/stream",
        headers=headers_a,
        json={"message": question},
    )

    assert response.status_code == 200

    events = parse_events(response)

    assert events[0][0] == "start"

    assert events[-1][0] == "done"

    result = events[-1][1]

    assert result["success"] is True

    assert result["tools_used"] == [tool]

    answer = "".join(
        payload["text"]
        for name, payload in events
        if name == "delta"
    )

    assert answer == result["answer"]

    assert state["opened"] == state["closed"] == 1


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_jwt_required(
    backend_api,
    endpoint,
):

    client, state = backend_api

    response = client.post(
        endpoint,
        json={"message": TOMORROW},
    )

    assert response.status_code == 401

    assert state["requests"] == []

    assert state["opened"] == 0


def test_rest_history_saved(
    backend_api,
    headers_a,
):

    client, _ = backend_api

    result = client.post(
        BASE,
        headers=headers_a,
        json={"message": TOMORROW},
    ).json()

    assert result["success"] is True

    history = client.get(
        BASE + "/sessions/" + result["session_id"],
        headers=headers_a,
    ).json()

    assert len(history["messages"]) == 2

    assert history["messages"][0]["content"] == TOMORROW

    assert history["messages"][1]["content"] == (
        result["answer"]
    )


def test_sse_history_saved(
    backend_api,
    headers_a,
):

    client, _ = backend_api

    response = client.post(
        BASE + "/stream",
        headers=headers_a,
        json={"message": WEEKLY},
    )

    events = parse_events(response)

    assert events[-1][0] == "done"

    result = events[-1][1]

    history = client.get(
        BASE + "/sessions/" + result["session_id"],
        headers=headers_a,
    ).json()

    assert len(history["messages"]) == 2

    assert history["messages"][1]["content"] == (
        result["answer"]
    )


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_usage_committed(
    backend_api,
    headers_a,
    endpoint,
):

    client, _ = backend_api

    response = client.post(
        endpoint,
        headers=headers_a,
        json={"message": TOMORROW},
    )

    assert response.status_code == 200

    if endpoint == BASE:

        assert response.json()["success"] is True

    else:

        assert parse_events(response)[-1][0] == "done"

    usage = client.get(
        BASE + "/usage",
        headers=headers_a,
    ).json()

    assert usage["used"] == 1
    assert usage["reserved"] == 0


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_backend_failure_releases_usage(
    backend_api,
    headers_a,
    endpoint,
):

    client, state = backend_api

    state["failure"] = True

    response = client.post(
        endpoint,
        headers=headers_a,
        json={"message": TOMORROW},
    )

    assert response.status_code == 200

    if endpoint == BASE:

        result = response.json()

        assert result["success"] is False

        assert result["error"] == "backend_unavailable"

    else:

        events = parse_events(response)

        assert events[-1][0] == "error"

        assert events[-1][1]["code"] == (
            "backend_unavailable"
        )

        assert not any(
            event == "done"
            for event, _ in events
        )

    assert "private backend exception" not in response.text

    usage = client.get(
        BASE + "/usage",
        headers=headers_a,
    ).json()

    assert usage["used"] == 0
    assert usage["reserved"] == 0

    assert state["opened"] == state["closed"] == 1


def test_rest_idempotency_replay(
    backend_api,
    headers_a,
):

    client, state = backend_api

    headers = {
        **headers_a,
        "Idempotency-Key": "mcp-rest-integration-001",
    }

    body = {"message": TOMORROW}

    first = client.post(
        BASE,
        headers=headers,
        json=body,
    )

    assert first.json()["success"] is True

    replay = client.post(
        BASE,
        headers=headers,
        json=body,
    )

    assert replay.json() == first.json()

    assert state["opened"] == 1
    assert state["closed"] == 1

    usage = client.get(
        BASE + "/usage",
        headers=headers_a,
    ).json()

    assert usage["used"] == 1


def test_sse_idempotency_replay(
    backend_api,
    headers_a,
):

    client, state = backend_api

    headers = {
        **headers_a,
        "Idempotency-Key": "mcp-sse-integration-001",
    }

    body = {"message": WEEKLY}

    first = client.post(
        BASE + "/stream",
        headers=headers,
        json=body,
    )

    first_events = parse_events(first)

    assert first_events[-1][0] == "done"

    replay = client.post(
        BASE + "/stream",
        headers=headers,
        json=body,
    )

    replay_events = parse_events(replay)

    assert replay_events[-1] == first_events[-1]

    assert replay.headers["X-Idempotency-Replayed"] == "true"

    assert state["opened"] == 1

    usage = client.get(
        BASE + "/usage",
        headers=headers_a,
    ).json()

    assert usage["used"] == 1


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_cross_user_session_blocked(
    backend_api,
    headers_a,
    headers_b,
    endpoint,
):

    client, state = backend_api

    session = client.post(
        BASE + "/sessions",
        headers=headers_a,
    ).json()

    response = client.post(
        endpoint,
        headers=headers_b,
        json={
            "message": TOMORROW,
            "session_id": session["session_id"],
        },
    )

    assert response.status_code == 404

    assert state["requests"] == []

    assert state["opened"] == 0


def test_authenticated_user_routing(
    backend_api,
    headers_a,
    headers_b,
):

    client, state = backend_api

    for headers in [headers_a, headers_b]:

        response = client.post(
            BASE,
            headers=headers,
            json={"message": TOMORROW},
        )

        assert response.json()["success"] is True

    owners = [
        item["user_id"]
        for item in state["requests"]
    ]

    assert owners == [USER_A, USER_B]


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_unsupported_question_no_backend_call(
    backend_api,
    headers_a,
    endpoint,
):

    client, state = backend_api

    response = client.post(
        endpoint,
        headers=headers_a,
        json={"message": "지원하지 않는 질문"},
    )

    if endpoint == BASE:

        assert response.json()["success"] is False

        assert response.json()["error"] == (
            "unsupported_question"
        )

    else:

        events = parse_events(response)

        assert events[-1][0] == "error"

        assert events[-1][1]["code"] == (
            "unsupported_question"
        )

    assert state["opened"] == 0
    assert state["requests"] == []


@pytest.mark.parametrize(
    "question",
    [TOMORROW, POSTURE, WEEKLY],
)
def test_rest_sse_contract_parity(
    backend_api,
    headers_a,
    question,
):

    client, state = backend_api

    # 동일 질문에 대한 REST 응답
    rest_response = client.post(
        BASE,
        headers=headers_a,
        json={"message": question},
    )

    assert rest_response.status_code == 200

    rest = rest_response.json()

    assert rest["success"] is True

    # 동일 질문에 대한 SSE 응답
    sse_response = client.post(
        BASE + "/stream",
        headers=headers_a,
        json={"message": question},
    )

    assert sse_response.status_code == 200

    events = parse_events(sse_response)

    assert events[-1][0] == "done"

    streamed = events[-1][1]

    for field in [
        "answer",
        "tools_used",
        "success",
        "mock_mode",
        "mock_llm",
    ]:

        assert rest[field] == streamed[field], field

    reconstructed = "".join(
        payload["text"]
        for name, payload in events
        if name == "delta"
    )

    assert reconstructed == rest["answer"]

    assert rest.get("recommended_routines", []) == (
        streamed.get("recommended_routines", [])
    )

    assert state["opened"] == 2

    assert state["closed"] == 2
