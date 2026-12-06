import json

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.main import app

from app.agent.llm_client import LLMResult

from app.agent.authenticated_agent import MOCK_NOTICE

from app.api.backend_agent_dependencies import (
    get_authenticated_coaching_generator,
    get_authenticated_backend_factory,
)

from app.security.credential_context import (
    get_current_credentials,
    require_credential_lease,
)

from app.services.retry_policy import ProviderFailure

from app.services.backend_coaching.llm_response_generator import (
    CoachingResponseGenerator,
)

from app.services.backend_coaching.llm_response_policy import (
    CLOSING_MESSAGES,
)

from tests.integration.test_coaching_e2e import (
    e2e_api,
    authenticated_client,
    signing_key,
    headers_a,
    headers_b,
    request_coaching,
    parse_events,
    BASE,
    TOMORROW,
    POSTURE,
    WEEKLY,
    USER_A,
    USER_B,
)

from tests.integration.posture_e2e_fixtures import (
    build_posture_dataset,
)

from tests.integration.weekly_e2e_fixtures import (
    build_weekly_dataset,
)


CLOSING = CLOSING_MESSAGES["ENCOURAGING"]


@pytest.fixture
def generation_api(e2e_api, monkeypatch):

    client, state = e2e_api

    for user_id, dataset in state["users"].items():

        build_weekly_dataset(dataset)

        build_posture_dataset(
            dataset,
            second_user=(user_id == USER_B),
        )

    llm = AsyncMock()

    async def generate(**kwargs):

        # 모델 호출 시 Backend 연결 종료 확인
        assert state["opened"] == state["closed"]

        # 모델 실행 중 인증 컨텍스트 차단 확인
        assert get_current_credentials() is None

        assert kwargs["tools"] is None

        return LLMResult(
            text='{"closingRef":"ENCOURAGING"}',
        )

    llm.generate.side_effect = generate

    generator = CoachingResponseGenerator(llm)

    return client, state, llm, generator


def enable_generator(monkeypatch, generator):

    monkeypatch.setitem(
        app.dependency_overrides,
        get_authenticated_coaching_generator,
        lambda: generator,
    )


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
@pytest.mark.parametrize(
    "question,expected_tool",
    [
        (TOMORROW, "get_tomorrow_coaching"),
        (POSTURE, "get_posture_coaching"),
        (WEEKLY, "get_weekly_coaching"),
    ],
)
def test_authenticated_generation(
    generation_api,
    monkeypatch,
    headers_a,
    endpoint,
    question,
    expected_tool,
):

    client, state, llm, generator = generation_api

    # Generator 미사용 기준 응답
    baseline, _ = request_coaching(
        client,
        headers_a,
        question,
        endpoint,
    )

    assert baseline["success"] is True

    llm.generate.assert_not_awaited()

    enable_generator(monkeypatch, generator)

    generated, events = request_coaching(
        client,
        headers_a,
        question,
        endpoint,
    )

    assert generated["success"] is True

    assert generated["tools_used"] == [expected_tool]

    assert generated["mock_mode"] is True
    assert generated["mock_llm"] is True

    # 기존 답변의 모든 사실과 추천 카드 유지
    base = baseline["answer"].removesuffix(
        "\n\n" + MOCK_NOTICE
    )

    assert generated["answer"] == (
        base + "\n\n" + CLOSING
        + "\n\n" + MOCK_NOTICE
    )

    assert generated["recommended_routines"] == (
        baseline["recommended_routines"]
    )

    llm.generate.assert_awaited_once()

    assert state["opened"] == state["closed"] == 2

    arguments = llm.generate.call_args.kwargs

    assert len(arguments["input_items"]) == 1

    message = arguments["input_items"][0]["content"]

    projected = json.loads(message)

    assert projected["task"] == expected_tool

    assert USER_A not in message
    assert USER_B not in message

    token = headers_a["Authorization"].split(" ", 1)[1]

    assert token not in message

    assert baseline["answer"] not in message

    for card in generated["recommended_routines"]:

        assert card["routine_id"] not in message

        assert card["name"] not in message

    if events:

        reconstructed = "".join(
            payload["text"]
            for name, payload in events
            if name == "delta"
        )

        assert reconstructed == generated["answer"]

    history = client.get(
        BASE + "/sessions/" + generated["session_id"],
        headers=headers_a,
    ).json()

    assert len(history["messages"]) == 2

    assert history["messages"][1]["content"] == (
        generated["answer"]
    )


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
@pytest.mark.parametrize(
    "failure",
    ["invalid_output", "provider_failure", "timeout"],
)
def test_generation_fallback(
    generation_api,
    monkeypatch,
    headers_a,
    endpoint,
    failure,
):

    client, state, llm, generator = generation_api

    baseline, _ = request_coaching(
        client,
        headers_a,
        TOMORROW,
        endpoint,
    )

    assert baseline["success"] is True

    llm.generate.side_effect = None

    if failure == "invalid_output":

        llm.generate.return_value = LLMResult(
            text=(
                '{"closingRef":"NONE",'
                '"planSaved":true,'
                '"private":"PRIVATE_MODEL_OUTPUT"}'
            ),
        )

    elif failure == "provider_failure":

        llm.generate.side_effect = ProviderFailure(
            "provider_unavailable"
        )

    else:

        llm.generate.side_effect = TimeoutError(
            "PRIVATE_PROVIDER_TIMEOUT"
        )

    enable_generator(monkeypatch, generator)

    result, events = request_coaching(
        client,
        headers_a,
        TOMORROW,
        endpoint,
    )

    assert result["success"] is True

    # 모델 실패에도 검증된 기존 답변 유지
    assert result["answer"] == baseline["answer"]

    assert result["recommended_routines"] == (
        baseline["recommended_routines"]
    )

    assert "PRIVATE_MODEL_OUTPUT" not in str(result)

    assert "PRIVATE_PROVIDER_TIMEOUT" not in str(result)

    assert state["opened"] == state["closed"] == 2

    llm.generate.assert_awaited_once()

    if events:

        assert not any(
            event == "error"
            for event, _ in events
        )

        reconstructed = "".join(
            data["text"]
            for event, data in events
            if event == "delta"
        )

        assert reconstructed == baseline["answer"]


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
@pytest.mark.parametrize(
    "case,question",
    [
        ("empty_recommendations", TOMORROW),
        ("missing_posture_reports", POSTURE),
        ("weekly_goal_mismatch", WEEKLY),
    ],
)
def test_generation_skipped(
    generation_api,
    monkeypatch,
    headers_a,
    endpoint,
    case,
    question,
):

    client, state, llm, generator = generation_api

    dataset = state["users"][USER_A]

    if case == "empty_recommendations":

        dataset["recommendations"][
            "recommendations"
        ] = []

    elif case == "missing_posture_reports":

        dataset["postureReports"].clear()

    else:

        dataset["account"]["profile"][
            "weeklyWorkoutDays"
        ] = 3

    enable_generator(monkeypatch, generator)

    result, _ = request_coaching(
        client,
        headers_a,
        question,
        endpoint,
    )

    assert result["success"] is True

    assert CLOSING not in result["answer"]

    assert result["recommended_routines"] == []

    # 생성할 근거가 없을 때 LLM을 호출하지 않음
    llm.generate.assert_not_awaited()

    assert state["opened"] == state["closed"] == 1


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_generated_answer_replay(
    generation_api,
    monkeypatch,
    headers_a,
    endpoint,
):

    client, state, llm, generator = generation_api

    enable_generator(monkeypatch, generator)

    headers = {
        **headers_a,
        "Idempotency-Key": str(uuid4()),
    }

    body = {"message": TOMORROW}

    def send():

        response = client.post(
            endpoint,
            headers=headers,
            json=body,
        )

        assert response.status_code == 200

        if endpoint == BASE:

            return response.json()

        events = parse_events(response)

        assert events[-1][0] == "done"

        return events[-1][1]

    first = send()

    assert first["success"] is True

    assert CLOSING in first["answer"]

    backend_count = len(state["requests"])

    # 재전송 과정에서 모델 재실행 여부 확인
    llm.generate.side_effect = RuntimeError(
        "Model must not be called during replay"
    )

    second = send()

    assert second == first

    llm.generate.assert_awaited_once()

    assert len(state["requests"]) == backend_count

    assert state["opened"] == state["closed"] == 1

    usage = client.get(
        BASE + "/usage",
        headers=headers_a,
    ).json()

    assert usage["used"] == 1

    assert usage["reserved"] == 0

    history = client.get(
        BASE + "/sessions/" + first["session_id"],
        headers=headers_a,
    ).json()

    assert len(history["messages"]) == 2

    assert history["messages"][1]["content"] == (
        first["answer"]
    )


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_generation_user_isolation(
    generation_api,
    monkeypatch,
    headers_a,
    headers_b,
    endpoint,
):

    client, state, llm, generator = generation_api

    enable_generator(monkeypatch, generator)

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

    assert llm.generate.await_count == 2

    messages = [
        call.kwargs["input_items"][0]["content"]
        for call in llm.generate.await_args_list
    ]

    first_data = json.loads(messages[0])["data"]
    second_data = json.loads(messages[1])["data"]

    assert first_data["profile"][
        "weeklyWorkoutDays"
    ] == 4

    assert second_data["profile"][
        "weeklyWorkoutDays"
    ] == 3

    assert first_data["recommendations"][0][
        "category"
    ] == "UPPER_BODY"

    assert second_data["recommendations"][0][
        "category"
    ] == "LOWER_BODY"

    first_card = first["recommended_routines"][0]
    second_card = second["recommended_routines"][0]

    assert first_card["routine_id"] != (
        second_card["routine_id"]
    )

    for message in messages:

        for private in [
            USER_A,
            USER_B,
            first_card["routine_id"],
            second_card["routine_id"],
        ]:

            assert private not in message

    assert state["opened"] == state["closed"] == 2

    response = client.get(
        BASE + "/sessions/" + first["session_id"],
        headers=headers_b,
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_revoked_lease_rejects_generated_answer(
    generation_api,
    monkeypatch,
    headers_a,
    endpoint,
):

    with monkeypatch.context() as patch:
        from contextlib import asynccontextmanager

        client, state, llm, generator = generation_api

        captured = {}

        original_dependency = app.dependency_overrides[
            get_authenticated_backend_factory
        ]

        original_factory = original_dependency()

        @asynccontextmanager
        async def wrapped_factory():

            captured["lease"] = require_credential_lease()

            async with original_factory() as backend:

                yield backend

        patch.setitem(
            app.dependency_overrides,
            get_authenticated_backend_factory,
            lambda: wrapped_factory,
        )

        async def revoke_during_generation(**kwargs):

            assert get_current_credentials() is None

            assert state["opened"] == state["closed"]

            # 인증 Lease 폐기 상황을 재현
            captured["lease"].revoke()

            return LLMResult(
                text='{"closingRef":"ENCOURAGING"}',
            )

        llm.generate.side_effect = (
            revoke_during_generation
        )

        enable_generator(patch, generator)

        response = client.post(
            endpoint,
            headers=headers_a,
            json={"message": TOMORROW},
        )

        assert response.status_code == 200

        if endpoint == BASE:

            result = response.json()

            assert result["success"] is False

            assert result["error"] == (
                "authentication_failed"
            )

            assert result["recommended_routines"] == []

        else:

            events = parse_events(response)

            assert events[-1][0] == "error"

            assert events[-1][1]["code"] == (
                "authentication_failed"
            )

            assert not any(
                event in {"delta", "done", "routine_cards"}
                for event, _ in events
            )

        llm.generate.assert_awaited_once()

        assert state["opened"] == state["closed"] == 1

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
def test_generator_requires_backend_factory(
    generation_api,
    monkeypatch,
    headers_a,
    endpoint,
):

    with monkeypatch.context() as patch:
        client, state, llm, generator = generation_api

        enable_generator(patch, generator)

        patch.setitem(
            app.dependency_overrides,
            get_authenticated_backend_factory,
            lambda: None,
        )

        response = client.post(
            endpoint,
            headers=headers_a,
            json={"message": TOMORROW},
        )

        assert response.status_code == 503

        assert response.json()["detail"]["code"] == (
            "unsupported_environment"
        )

        llm.generate.assert_not_awaited()

        assert state["opened"] == 0
        assert state["closed"] == 0


def test_generator_disabled_by_default():

    assert get_authenticated_coaching_generator() is None
