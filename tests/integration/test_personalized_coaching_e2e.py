import json

from copy import deepcopy
from uuid import uuid4

import pytest

from app.agent.llm_client import LLMResult
from app.agent.authenticated_agent import MOCK_NOTICE

from app.security.credential_context import (
    get_current_credentials,
)

from app.services.retry_policy import ProviderFailure

from app.services.backend_coaching.llm_response_generator import (
    CoachingResponseGenerator,
)

from app.services.backend_coaching.personalized_policy import (
    build_advice_catalog,
    required_advice_refs,
    resolve_advice_refs,
    render_personalized_output,
)

from app.services.backend_coaching.onboarding_personalization import (
    GOAL_ADVICE,
    EXPERIENCE_ADVICE,
    STYLE_HEADINGS,
)

from app.services.backend_coaching.posture_correction.registry import (
    find_posture_guide,
)

from tests.integration.test_authenticated_generation_e2e import (
    generation_api,
    enable_generator,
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
    PRIVATE_FEEDBACK,
)


ENDPOINTS = [
    BASE,
    BASE + "/stream",
]

QUESTIONS = [
    (TOMORROW, "get_tomorrow_coaching"),
    (POSTURE, "get_posture_coaching"),
    (WEEKLY, "get_weekly_coaching"),
]

SELECTED_REFS = {
    "get_tomorrow_coaching": ["COMPARE_HISTORY"],
    "get_posture_coaching": ["REVIEW_SCORE"],
    "get_weekly_coaching": ["FOLLOW_SUGGESTIONS"],
}

PUSHUP_KEY = (
    "pushup",
    "hip",
    "pushup-apk-1.3",
    "repetition",
    "repetitions",
)

CORRECTION_HEADING = "다음 운동에서 점검할 자세"


@pytest.fixture
def personalized_api(generation_api):

    client, state, llm, _ = generation_api

    # 사용자별 개인화 설정을 명확히 분리
    profile_a = state["users"][USER_A]["account"]["profile"]
    profile_b = state["users"][USER_B]["account"]["profile"]

    profile_a.update({
        "goal": "WEIGHT_LOSS",
        "experienceLevel": "NOVICE",
        "coachingStyle": "FRIENDLY",
    })

    profile_b.update({
        "goal": "STRENGTH",
        "experienceLevel": "INTERMEDIATE",
        "coachingStyle": "ANALYTICAL",
    })

    # 실제 Registry와 일치하는 합성 푸시업 평가
    for report in state["users"][USER_A]["postureReports"].values():

        for item in report["postureSummary"]["postureItems"]:

            if item["exercise"] == "pushup":

                item.update({
                    "itemId": PUSHUP_KEY[1],
                    "engineVersion": PUSHUP_KEY[2],
                })

    async def generate(**kwargs):

        assert get_current_credentials() is None
        assert state["opened"] == state["closed"]
        assert kwargs["tools"] is None

        assert len(kwargs["input_items"]) == 1

        projected = json.loads(
            kwargs["input_items"][0]["content"]
        )

        # 의도적으로 필수 조언을 선택하지 않음
        # 애플리케이션의 우선순위 정책을 검증
        return LLMResult(
            text=json.dumps({
                "adviceRefs": SELECTED_REFS[
                    projected["task"]
                ],
                "closingRef": "NONE",
            }),
        )

    llm.generate.side_effect = generate

    generator = CoachingResponseGenerator(
        llm,
        personalized=True,
    )

    return client, state, llm, generator


def assert_stream_answer(events, answer):

    if events:

        assert events[-1][0] == "done"

        assert not any(
            name == "error"
            for name, _ in events
        )

        reconstructed = "".join(
            data["text"]
            for name, data in events
            if name == "delta"
        )

        assert reconstructed == answer


def assert_saved_answer(client, headers, result):

    response = client.get(
        BASE + "/sessions/" + result["session_id"],
        headers=headers,
    )

    assert response.status_code == 200

    history = response.json()

    assert len(history["messages"]) == 2

    assert history["messages"][1]["content"] == (
        result["answer"]
    )


def assert_private_data_excluded(call, headers):

    arguments = call.kwargs

    content = (
        arguments["instructions"]
        + str(arguments["input_items"])
    )

    token = headers["Authorization"].split(" ", 1)[1]

    for private in [
        USER_A,
        USER_B,
        token,
        PRIVATE_FEEDBACK,
        PUSHUP_KEY[2],
    ]:

        assert private not in content


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize("question,tool", QUESTIONS)
def test_personalized_authenticated_flow(
    personalized_api,
    monkeypatch,
    headers_a,
    endpoint,
    question,
    tool,
):

    client, state, llm, generator = personalized_api

    original_users = deepcopy(state["users"])

    baseline, _ = request_coaching(
        client,
        headers_a,
        question,
        endpoint,
    )

    assert baseline["success"] is True

    with monkeypatch.context() as patch:

        enable_generator(patch, generator)

        result, events = request_coaching(
            client,
            headers_a,
            question,
            endpoint,
        )

    assert result["success"] is True
    assert result["tools_used"] == [tool]

    llm.generate.assert_awaited_once()

    arguments = llm.generate.call_args.kwargs

    projected = json.loads(
        arguments["input_items"][0]["content"]
    )

    assert projected["task"] == tool

    data = projected["data"]

    catalog = build_advice_catalog(tool, data)

    # 온보딩 엔진에서 이미 처리한 조언 제외
    catalog.pop("GOAL", None)
    catalog.pop("EXPERIENCE", None)

    required = required_advice_refs(catalog)

    selected = SELECTED_REFS[tool]

    # 실제로 필수 조언이 누락된 모델 출력을 검증
    assert set(selected) <= set(catalog)

    if required:
        assert set(required) - set(selected)

    expected_refs = resolve_advice_refs(
        selected,
        catalog,
    )

    for ref in expected_refs:
        assert catalog[ref] in result["answer"]

    additional = render_personalized_output(
        json.dumps({
            "adviceRefs": selected,
            "closingRef": "NONE",
        }),
        catalog,
        data,
    )

    base = baseline["answer"].removesuffix(
        "\n\n" + MOCK_NOTICE
    )

    assert result["answer"] == (
        base + "\n\n" + additional
        + "\n\n" + MOCK_NOTICE
    )

    assert result["recommended_routines"] == (
        baseline["recommended_routines"]
    )

    if question == POSTURE:

        guide = find_posture_guide(*PUSHUP_KEY)

        assert guide is not None

        assert CORRECTION_HEADING in result["answer"]

        assert guide.correction in result["answer"]

        assert result["answer"].count("65점") == 1

        assert "\\" not in result["answer"]

    else:

        assert GOAL_ADVICE["WEIGHT_LOSS"] in (
            result["answer"]
        )

        assert STYLE_HEADINGS["FRIENDLY"] in (
            result["answer"]
        )

        assert EXPERIENCE_ADVICE["NOVICE"] in (
            result["answer"]
        )

        # 목표와 경험 조언 중복 출력 방지
        assert result["answer"].count(
            GOAL_ADVICE["WEIGHT_LOSS"]
        ) == 1

        assert result["answer"].count(
            EXPERIENCE_ADVICE["NOVICE"]
        ) == 1

    assert_private_data_excluded(
        llm.generate.call_args,
        headers_a,
    )

    assert_stream_answer(events, result["answer"])

    assert_saved_answer(client, headers_a, result)

    assert state["opened"] == state["closed"] == 2

    # 추천 요청으로 Backend 데이터를 변경하지 않음
    assert state["users"] == original_users

    assert all(
        item["method"] == "GET"
        for item in state["requests"]
    )


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize(
    "failure",
    ["timeout", "provider_failure", "invalid_output"],
)
def test_personalized_posture_fallback(
    personalized_api,
    monkeypatch,
    headers_a,
    endpoint,
    failure,
):

    client, state, llm, generator = personalized_api

    baseline, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
        endpoint,
    )

    assert baseline["success"] is True

    llm.generate.side_effect = None

    if failure == "timeout":

        llm.generate.side_effect = TimeoutError(
            "PRIVATE_TIMEOUT"
        )

    elif failure == "provider_failure":

        llm.generate.side_effect = ProviderFailure(
            "provider_unavailable"
        )

    else:

        llm.generate.return_value = LLMResult(
            text='{"adviceRefs":["UNKNOWN"],"closingRef":"NONE"}'
        )

    with monkeypatch.context() as patch:

        enable_generator(patch, generator)

        result, events = request_coaching(
            client,
            headers_a,
            POSTURE,
            endpoint,
        )

    assert result["success"] is True

    # 기존 Fallback 계약과 교정 가이드 보존
    assert result["answer"] == baseline["answer"]

    guide = find_posture_guide(*PUSHUP_KEY)

    assert guide.correction in result["answer"]
    assert "PRIVATE_TIMEOUT" not in result["answer"]

    assert "\\" not in result["answer"]

    llm.generate.assert_awaited_once()

    assert state["opened"] == state["closed"] == 2

    assert_stream_answer(events, result["answer"])

    assert_saved_answer(client, headers_a, result)


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_personalized_user_isolation(
    personalized_api,
    monkeypatch,
    headers_a,
    headers_b,
    endpoint,
):

    client, state, llm, generator = personalized_api

    with monkeypatch.context() as patch:

        enable_generator(patch, generator)

        first, _ = request_coaching(
            client, headers_a, TOMORROW, endpoint
        )

        second, _ = request_coaching(
            client, headers_b, TOMORROW, endpoint
        )

    assert first["success"] is True
    assert second["success"] is True

    assert GOAL_ADVICE["WEIGHT_LOSS"] in first["answer"]
    assert GOAL_ADVICE["STRENGTH"] in second["answer"]

    assert GOAL_ADVICE["STRENGTH"] not in first["answer"]
    assert GOAL_ADVICE["WEIGHT_LOSS"] not in second["answer"]

    assert STYLE_HEADINGS["FRIENDLY"] in first["answer"]
    assert STYLE_HEADINGS["ANALYTICAL"] in second["answer"]

    assert EXPERIENCE_ADVICE["NOVICE"] in first["answer"]
    assert EXPERIENCE_ADVICE["INTERMEDIATE"] in second["answer"]

    assert EXPERIENCE_ADVICE["INTERMEDIATE"] not in first["answer"]
    assert EXPERIENCE_ADVICE["NOVICE"] not in second["answer"]

    assert first["recommended_routines"][0]["routine_id"] != (
        second["recommended_routines"][0]["routine_id"]
    )

    assert llm.generate.await_count == 2

    assert_private_data_excluded(
        llm.generate.await_args_list[0],
        headers_a,
    )

    assert_private_data_excluded(
        llm.generate.await_args_list[1],
        headers_b,
    )

    assert_saved_answer(client, headers_a, first)
    assert_saved_answer(client, headers_b, second)

    response = client.get(
        BASE + "/sessions/" + first["session_id"],
        headers=headers_b,
    )

    assert response.status_code == 404

    assert state["opened"] == state["closed"] == 2


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_personalized_posture_isolation(
    personalized_api,
    monkeypatch,
    headers_a,
    headers_b,
    endpoint,
):

    client, state, llm, generator = personalized_api

    with monkeypatch.context() as patch:

        enable_generator(patch, generator)

        first, _ = request_coaching(
            client, headers_a, POSTURE, endpoint
        )

        second, _ = request_coaching(
            client, headers_b, POSTURE, endpoint
        )

    assert first["success"] is True
    assert second["success"] is True

    guide = find_posture_guide(*PUSHUP_KEY)

    assert guide.correction in first["answer"]
    assert guide.correction not in second["answer"]

    assert CORRECTION_HEADING in first["answer"]
    assert CORRECTION_HEADING not in second["answer"]

    assert "65점" in first["answer"]
    assert "93점" in second["answer"]

    assert "65점" not in second["answer"]
    assert "93점" not in first["answer"]

    assert llm.generate.await_count == 2

    assert state["opened"] == state["closed"] == 2


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_personalized_idempotency(
    personalized_api,
    monkeypatch,
    headers_a,
    endpoint,
):

    client, state, llm, generator = personalized_api

    headers = {
        **headers_a,
        "Idempotency-Key": str(uuid4()),
    }

    body = {"message": POSTURE}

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

    with monkeypatch.context() as patch:

        enable_generator(patch, generator)

        first = send()

        assert first["success"] is True

        backend_count = len(state["requests"])

        llm.generate.side_effect = RuntimeError(
            "Unexpected model replay"
        )

        second = send()

    # 재요청에서도 완전히 동일한 결과 반환
    assert second == first

    llm.generate.assert_awaited_once()

    assert len(state["requests"]) == backend_count

    assert state["opened"] == state["closed"] == 1

    guide = find_posture_guide(*PUSHUP_KEY)

    assert guide.correction in second["answer"]

    assert_saved_answer(client, headers_a, second)

    usage = client.get(
        BASE + "/usage",
        headers=headers_a,
    ).json()

    assert usage["used"] == 1
    assert usage["reserved"] == 0
