from copy import deepcopy
from datetime import date, timedelta
from unittest.mock import AsyncMock

import json
import pytest

from app.agent.llm_client import LLMResult

from app.services.backend_coaching.llm_response_generator import (
    CoachingResponseGenerator,
)

from app.services.retry_policy import ProviderFailure

from tests.integration.test_coaching_e2e import (
    e2e_api,
    authenticated_client,
    signing_key,
    headers_a,
    headers_b,
    request_coaching,
    BASE,
    POSTURE,
    USER_A,
    USER_B,
    HISTORY_PATH,
)

from tests.integration.test_authenticated_generation_e2e import (
    enable_generator,
)

from tests.integration.posture_e2e_fixtures import (
    make_posture_report,
    make_posture_item,
    get_report_by_date,
    PRIVATE_FEEDBACK,
)

from tests.integration.coaching_e2e_fixtures import (
    make_exercise_history,
)


TOOL = "get_posture_coaching"

ENDPOINTS = [
    BASE,
    BASE + "/stream",
]


def build_trend_dataset(
    dataset,
    exercise_id,
    exercise_name,
    scores,
    reps,
    start=date(2026, 12, 1),
):

    template = dataset["recommendations"][
        "recommendations"
    ][0]["template"]

    history = []
    reports = {}

    for index, (score, actual_reps) in enumerate(
        zip(scores, reps, strict=True)
    ):

        workout_date = (
            start + timedelta(days=index)
        )

        entry = make_exercise_history(
            workout_date=workout_date,
            exercise_id=exercise_id,
            exercise_name=exercise_name,
            routine_id=template["id"],
            routine_name=template["name"],
            reps=actual_reps,
        )

        # 자세 점수와 평가 항목 준수율 일치
        item = make_posture_item(
            exercise_id,
            item_id="hip_alignment",
            engine_version="pose-2.0",
            compliant=score,
            warning=100 - score,
        )

        report = make_posture_report(
            entry,
            score,
            [item],
        )

        history.append(entry)

        reports[report["sessionId"]] = report

    dataset["history"] = history
    dataset["postureReports"] = reports

    return dataset


@pytest.fixture
def trend_api(e2e_api):

    client, state = e2e_api

    # 사용자 A: 푸시업 점수 상승
    build_trend_dataset(
        state["users"][USER_A],
        "pushup",
        "푸시업",
        [65, 69, 79, 83],
        [20, 22, 25, 27],
    )

    # 사용자 B: 스쿼트 점수 하락
    build_trend_dataset(
        state["users"][USER_B],
        "squat",
        "스쿼트",
        [96, 92, 86, 82],
        [30, 28, 25, 23],
    )

    return client, state


def report_requests(state):

    return [
        item for item in state["requests"]
        if item["path"].startswith(
            "/api/v1/reports/sessions/"
        )
    ]


def assert_trend_response(result):

    assert result["success"] is True
    assert result["tools_used"] == [TOOL]
    assert result["response_type"] == "text"
    assert result["recommended_routines"] == []

    assert PRIVATE_FEEDBACK not in str(result)

    assert len(result["answer"]) <= 8000


def assert_stream_response(result, events):

    if not events:
        return

    reconstructed = "".join(
        data["text"]
        for name, data in events
        if name == "delta"
    )

    assert reconstructed == result["answer"]

    assert not any(
        name == "routine_cards"
        for name, _ in events
    )


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_positive_trend_response(
    trend_api,
    headers_a,
    endpoint,
):

    client, state = trend_api

    original = deepcopy(
        state["users"][USER_A]
    )

    result, events = request_coaching(
        client,
        headers_a,
        POSTURE,
        endpoint,
    )

    assert_trend_response(result)

    answer = result["answer"]

    assert "67점" in answer
    assert "81점" in answer
    assert "+14점" in answer

    assert "33%" in answer
    assert "19%" in answer
    assert "-14%p" in answer

    assert "21회" in answer
    assert "26회" in answer

    assert "최근 3개 세션" in answer
    assert "추세 분석은 최근 4개" in answer

    assert len(report_requests(state)) == 4

    assert all(
        item["method"] == "GET"
        for item in state["requests"]
    )

    assert state["opened"] == 1
    assert state["closed"] == 1

    # 운동 기록 및 평가 원본 수정 금지
    assert state["users"][USER_A] == original

    assert_stream_response(result, events)


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_negative_trend_response(
    trend_api,
    headers_b,
    endpoint,
):

    client, _ = trend_api

    result, events = request_coaching(
        client,
        headers_b,
        POSTURE,
        endpoint,
    )

    assert_trend_response(result)

    answer = result["answer"]

    assert "[스쿼트]" in answer

    assert "94점" in answer
    assert "84점" in answer
    assert "-10점" in answer

    assert "+10%p" in answer

    assert "29회" in answer
    assert "24회" in answer

    assert "점수가 낮아졌어요" in answer

    assert "[푸시업]" not in answer

    assert_stream_response(result, events)


def test_rest_sse_trend_parity(
    trend_api,
    headers_a,
):

    client, state = trend_api

    rest, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
        BASE,
    )

    sse, events = request_coaching(
        client,
        headers_a,
        POSTURE,
        BASE + "/stream",
    )

    assert_trend_response(rest)
    assert_trend_response(sse)

    for field in (
        "answer",
        "tools_used",
        "response_type",
        "recommended_routines",
        "success",
        "mock_mode",
        "mock_llm",
    ):

        assert rest[field] == sse[field], field

    assert_stream_response(sse, events)

    assert state["opened"] == 2
    assert state["closed"] == 2


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_trend_user_isolation(
    trend_api,
    headers_a,
    headers_b,
    endpoint,
):

    client, state = trend_api

    first, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
        endpoint,
    )

    second, _ = request_coaching(
        client,
        headers_b,
        POSTURE,
        endpoint,
    )

    assert_trend_response(first)
    assert_trend_response(second)

    assert "+14점" in first["answer"]
    assert "-10점" in second["answer"]

    assert "-10점" not in first["answer"]
    assert "+14점" not in second["answer"]

    assert "[스쿼트]" not in first["answer"]
    assert "[푸시업]" not in second["answer"]

    # Backend 요청별 사용자 소유권 검증
    for request in report_requests(state):

        session_id = request["path"].split("/")[-2]

        owner = request["user_id"]

        assert session_id in state["users"][
            owner
        ]["postureReports"]

        other = (
            USER_B if owner == USER_A else USER_A
        )

        assert session_id not in state["users"][
            other
        ]["postureReports"]

    # 다른 사용자의 채팅 세션 접근 금지
    response = client.get(
        BASE + "/sessions/" + first["session_id"],
        headers=headers_b,
    )

    assert response.status_code == 404


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_trend_answer_persisted(
    trend_api,
    headers_a,
    endpoint,
):

    client, _ = trend_api

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
        endpoint,
    )

    assert_trend_response(result)

    response = client.get(
        BASE + "/sessions/" + result["session_id"],
        headers=headers_a,
    )

    assert response.status_code == 200

    messages = response.json()["messages"]

    assert len(messages) == 2

    message = messages[-1]

    assert message["role"] == "assistant"
    assert message["content"] == result["answer"]

    assert "+14점" in message["content"]
    assert "-14%p" in message["content"]


def test_max_six_reports(
    trend_api,
    headers_a,
):

    client, state = trend_api

    dataset = state["users"][USER_A]

    build_trend_dataset(
        dataset,
        "pushup",
        "푸시업",
        [1, 10, 30, 65, 69, 79, 83],
        [10, 12, 15, 20, 22, 25, 27],
    )

    oldest = get_report_by_date(
        dataset,
        "2026-12-01",
    )

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
    )

    assert_trend_response(result)

    assert "최근 3개 세션" in result["answer"]
    assert "자세 점수는 69점" in result["answer"]

    assert "추세 분석은 최근 6개" in (
        result["answer"]
    )

    assert "+14점" in result["answer"]

    requests = report_requests(state)

    assert len(requests) == 6

    assert not any(
        oldest["sessionId"] in item["path"]
        for item in requests
    )

    history_requests = [
        item for item in state["requests"]
        if item["path"] == HISTORY_PATH
    ]

    assert len(history_requests) == 1


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_insufficient_trend_records(
    trend_api,
    headers_a,
    endpoint,
):

    client, state = trend_api

    dataset = state["users"][USER_A]

    build_trend_dataset(
        dataset,
        "pushup",
        "푸시업",
        [65, 79, 83],
        [20, 25, 27],
    )

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
        endpoint,
    )

    assert_trend_response(result)

    answer = result["answer"]

    assert "자세 점수는 65점" in answer
    assert "4개 이상" in answer
    assert "판단을 보류" in answer

    assert "평균 자세 점수:" not in answer

    assert len(report_requests(state)) == 3


def test_changed_engine_suppresses_score_trend(
    trend_api,
    headers_a,
):

    client, state = trend_api

    report = get_report_by_date(
        state["users"][USER_A],
        "2026-12-04",
    )

    report["postureSummary"]["postureItems"][0][
        "engineVersion"
    ] = "pose-3.0"

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
    )

    assert_trend_response(result)

    answer = result["answer"]

    assert "평균 자세 점수:" not in answer
    assert "+14점" not in answer
    assert "-14%p" not in answer

    # 자세 점수 비교가 불가능해도 수행량은 분석
    assert "21회" in answer
    assert "26회" in answer
    assert "판단을 보류" in answer


def test_missing_latest_report_preserves_scope(
    trend_api,
    headers_a,
):

    client, state = trend_api

    dataset = state["users"][USER_A]

    build_trend_dataset(
        dataset,
        "pushup",
        "푸시업",
        [65, 69, 79, 83, 90],
        [20, 22, 25, 27, 30],
    )

    missing = get_report_by_date(
        dataset,
        "2026-12-05",
    )

    del dataset["postureReports"][
        missing["sessionId"]
    ]

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
    )

    assert_trend_response(result)

    answer = result["answer"]

    # 최신 3개 선택 세션 중 2개 리포트만 존재
    assert "최근 3개 세션" in answer
    assert "2개 리포트를 분석" in answer
    assert "자세 점수는 79점" in answer

    # 추세 분석에는 조회된 4개 기록 사용
    assert "추세 분석은 최근 5개" in answer
    assert "+14점" in answer

    assert len(report_requests(state)) == 5


@pytest.mark.parametrize(
    "mode",
    [
        "generated",
        "invalid_output",
        "provider_failure",
    ],
)
@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_llm_preserves_calculated_trend(
    trend_api,
    monkeypatch,
    headers_a,
    endpoint,
    mode,
):

    client, state = trend_api

    baseline, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
        endpoint,
    )

    assert_trend_response(baseline)

    llm = AsyncMock()

    if mode == "generated":

        llm.generate.return_value = LLMResult(
            text='{"closingRef":"ENCOURAGING"}',
        )

    elif mode == "invalid_output":

        llm.generate.return_value = LLMResult(
            text='{"score":999}',
        )

    else:

        llm.generate.side_effect = ProviderFailure(
            "provider_unavailable"
        )

    generator = CoachingResponseGenerator(llm)

    enable_generator(
        monkeypatch,
        generator,
    )

    result, events = request_coaching(
        client,
        headers_a,
        POSTURE,
        endpoint,
    )

    assert_trend_response(result)

    # LLM이 기존 계산값을 변경하지 않아야 함
    assert "+14점" in result["answer"]
    assert "-14%p" in result["answer"]

    assert "999" not in result["answer"]

    if mode != "generated":

        assert result["answer"] == baseline["answer"]

    llm.generate.assert_awaited_once()

    arguments = llm.generate.call_args.kwargs

    assert arguments["tools"] is None

    data = json.loads(
        arguments["input_items"][0]["content"]
    )["data"]

    # 외부 모델에는 기존 검증 범위만 제공
    assert data["selectedSessions"] == 3
    assert data["availableReports"] == 3

    assert "trendAnalysis" not in data
    assert "trendScope" not in data

    assert PRIVATE_FEEDBACK not in str(arguments)

    assert state["opened"] == state["closed"]

    assert_stream_response(result, events)
