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
    POSTURE,
    USER_A,
    USER_B,
    HISTORY_PATH,
)

from tests.integration.test_authenticated_mcp_chat_api import (
    parse_events,
)

from tests.integration.posture_e2e_fixtures import (
    build_posture_dataset,
    make_posture_report,
    make_posture_item,
    get_report_by_date,
    set_report_score,
    PRIVATE_FEEDBACK,
)

from tests.integration.coaching_e2e_fixtures import (
    make_exercise_history,
)


TOOL = "get_posture_coaching"


@pytest.fixture
def posture_api(e2e_api):

    client, state = e2e_api

    build_posture_dataset(
        state["users"][USER_A]
    )

    build_posture_dataset(
        state["users"][USER_B],
        second_user=True,
    )

    return client, state


def report_requests(state):

    return [
        item for item in state["requests"]
        if item["path"].startswith(
            "/api/v1/reports/sessions/"
        )
    ]


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_posture_valid_response(
    posture_api,
    headers_a,
    endpoint,
):

    client, state = posture_api

    result, events = request_coaching(
        client,
        headers_a,
        POSTURE,
        endpoint,
    )

    assert result["success"] is True

    assert result["tools_used"] == [TOOL]

    assert result["response_type"] == "text"

    assert result["recommended_routines"] == []

    assert result["mock_mode"] is True
    assert result["mock_llm"] is True

    # 실제 Report의 최저 점수 유지
    assert "65점" in result["answer"]

    assert "반복적으로" in result["answer"]

    assert "경고" in result["answer"]

    assert PRIVATE_FEEDBACK not in str(result)

    assert "개발용 테스트 데이터" in (
        result["answer"]
    )

    assert len(report_requests(state)) == 3

    assert state["opened"] == 1
    assert state["closed"] == 1

    assert all(
        item["method"] == "GET"
        for item in state["requests"]
    )

    if events:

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


def test_posture_rest_sse_parity(
    posture_api,
    headers_a,
):

    client, state = posture_api

    rest, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
    )

    sse, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
        BASE + "/stream",
    )

    for field in [
        "answer",
        "tools_used",
        "response_type",
        "recommended_routines",
        "success",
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
def test_posture_zero_score_preserved(
    posture_api,
    headers_a,
    endpoint,
):

    client, state = posture_api

    dataset = state["users"][USER_A]

    report = get_report_by_date(
        dataset,
        "2026-12-07",
    )

    set_report_score(report, 0.0)

    report["postureSummary"]["postureItems"] = [
        make_posture_item(
            "pushup",
            compliant=0,
            warning=10,
        )
    ]

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
        endpoint,
    )

    assert result["success"] is True

    assert "자세 점수는 0점" in (
        result["answer"]
    )


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_posture_null_score_excluded(
    posture_api,
    headers_a,
    endpoint,
):

    client, state = posture_api

    dataset = state["users"][USER_A]

    report = get_report_by_date(
        dataset,
        "2026-12-07",
    )

    set_report_score(report, None)

    report["postureSummary"]["postureItems"] = []

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
        endpoint,
    )

    assert result["success"] is True

    # 65점이 미평가로 변경되면 72점이 최저값
    assert "72점" in result["answer"]

    assert "자세 점수는 0점" not in (
        result["answer"]
    )


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_posture_all_scores_unavailable(
    posture_api,
    headers_a,
    endpoint,
):

    client, state = posture_api

    reports = state["users"][USER_A][
        "postureReports"
    ]

    for report in reports.values():

        set_report_score(report, None)

        report["postureSummary"][
            "postureItems"
        ] = []

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
        endpoint,
    )

    assert result["success"] is True

    assert "유효한 자세 점수" in (
        result["answer"]
    )

    assert "판단할 수 없어요" in (
        result["answer"]
    )

    assert "자세 점수는 0점" not in (
        result["answer"]
    )


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_posture_missing_report(
    posture_api,
    headers_a,
    endpoint,
):

    client, state = posture_api

    dataset = state["users"][USER_A]

    missing = get_report_by_date(
        dataset,
        "2026-12-07",
    )

    del dataset["postureReports"][
        missing["sessionId"]
    ]

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
        endpoint,
    )

    assert result["success"] is True

    assert "72점" in result["answer"]

    assert "리포트는 조회되지 않아" in (
        result["answer"]
    )

    assert "분석 범위에서 제외" in (
        result["answer"]
    )

    assert len(report_requests(state)) == 3


def test_posture_all_reports_missing(
    posture_api,
    headers_a,
):

    client, state = posture_api

    state["users"][USER_A][
        "postureReports"
    ].clear()

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
    )

    assert result["success"] is True

    assert "유효한 자세 점수" in (
        result["answer"]
    )

    assert "리포트는 조회되지 않아" in (
        result["answer"]
    )

    assert len(report_requests(state)) == 3


def test_posture_different_engine_not_grouped(
    posture_api,
    headers_a,
):

    client, state = posture_api

    dataset = state["users"][USER_A]

    report = get_report_by_date(
        dataset,
        "2026-12-08",
    )

    report["postureSummary"][
        "postureItems"
    ][0]["engineVersion"] = "pose-3.0"

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
    )

    assert result["success"] is True

    assert "65점" in result["answer"]

    assert "반복적으로" not in (
        result["answer"]
    )


def test_posture_different_units_not_grouped(
    posture_api,
    headers_a,
):

    client, state = posture_api

    dataset = state["users"][USER_A]

    report = get_report_by_date(
        dataset,
        "2026-12-08",
    )

    report["postureSummary"]["postureItems"] = [
        make_posture_item(
            "pushup",
            basis="time",
            compliant=24,
            warning=6,
        )
    ]

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
    )

    assert result["success"] is True

    assert "65점" in result["answer"]

    assert "반복적으로" not in (
        result["answer"]
    )


def test_posture_unknown_only_not_warning(
    posture_api,
    headers_a,
):

    client, state = posture_api

    dataset = state["users"][USER_A]

    report = get_report_by_date(
        dataset,
        "2026-12-08",
    )

    report["postureSummary"]["postureItems"] = [
        make_posture_item(
            "pushup",
            compliant=0,
            warning=0,
            unknown=10,
        )
    ]

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
    )

    assert result["success"] is True

    assert "반복적으로" not in (
        result["answer"]
    )


def test_posture_recent_three_sessions_only(
    posture_api,
    headers_a,
):

    client, state = posture_api

    dataset = state["users"][USER_A]

    template = dataset["recommendations"][
        "recommendations"
    ][0]["template"]

    older = make_exercise_history(
        workout_date=date(2026, 12, 5),
        exercise_id="pushup",
        exercise_name="푸시업",
        routine_id=template["id"],
        routine_name=template["name"],
    )

    older_report = make_posture_report(
        older,
        10.0,
        [
            make_posture_item(
                "pushup",
                compliant=1,
                warning=9,
            )
        ],
    )

    dataset["history"].append(older)

    dataset["postureReports"][
        older_report["sessionId"]
    ] = older_report

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
    )

    assert result["success"] is True

    # 기존 자세 분석 범위는 최근 3개 세션으로 유지
    assert "최근 3개 세션" in result["answer"]
    assert "65점" in result["answer"]

    # 오래된 리포트는 신규 추세 분석을 위해 추가 조회
    requests = report_requests(state)

    assert len(requests) == 4

    assert any(
        older_report["sessionId"] in item["path"]
        for item in requests
    )

    assert "추세 분석은 최근 4개" in result["answer"]

    history_requests = [
        item for item in state["requests"]
        if item["path"] == HISTORY_PATH
    ]

    assert len(history_requests) == 1

    assert history_requests[0]["query"] == {
        "startDate": "2026-11-10",
        "endDate": "2026-12-09",
    }


@pytest.mark.parametrize(
    "field",
    ["sessionId", "routineId", "status"],
)
@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_posture_report_mismatch_rejected(
    posture_api,
    headers_a,
    field,
    endpoint,
):

    from uuid import uuid4

    client, state = posture_api

    dataset = state["users"][USER_A]

    report = get_report_by_date(
        dataset,
        "2026-12-08",
    )

    if field == "status":

        report[field] = "ABANDONED"

    else:

        report[field] = str(uuid4())

        if field == "sessionId":

            report["postureSummary"][
                "sessionId"
            ] = report[field]

    response = client.post(
        endpoint,
        headers=headers_a,
        json={"message": POSTURE},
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
def test_posture_user_data_isolation(
    posture_api,
    headers_a,
    headers_b,
    endpoint,
):

    client, state = posture_api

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

    assert first["success"] is True
    assert second["success"] is True

    assert "65점" in first["answer"]
    assert "93점" in second["answer"]

    assert "93점" not in first["answer"]
    assert "65점" not in second["answer"]

    assert "반복적으로" in first["answer"]

    assert "반복적으로" not in (
        second["answer"]
    )

    for request in report_requests(state):

        user_id = request["user_id"]

        allowed_sessions = state["users"][
            user_id
        ]["postureReports"]

        # 해당 사용자 운동 리포트만 조회
        assert any(
            request["path"] == (
                f"/api/v1/reports/sessions/{sid}/result"
            )
            for sid in allowed_sessions
        )

    response = client.get(
        BASE + "/sessions/" + first["session_id"],
        headers=headers_b,
    )

    assert response.status_code == 404

    assert state["opened"] == 2
    assert state["closed"] == 2


@pytest.fixture
def posture_mcp_backend(monkeypatch):

    from app.services.backend_coaching import posture

    from tests.unit.test_secure_backend import (
        make_credentials,
        make_client,
        TOKEN_A,
    )

    from tests.integration.coaching_e2e_fixtures import (
        TODAY,
        make_user_dataset,
        SEOUL,
    )

    from tests.integration.posture_e2e_fixtures import (
        resolve_report_response,
    )

    from datetime import datetime

    monkeypatch.setattr(
        posture,
        "resolve_today",
        lambda today=None: TODAY,
    )

    credentials = make_credentials()

    dataset = build_posture_dataset(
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

        # 온보딩 개인화에 필요한 사용자 프로필 응답
        if path == "/api/v1/users/me":

            assert dataset["account"]["id"] == credentials.user_id

            return httpx.Response(
                200,
                json=deepcopy(dataset["account"]),
            )

        if path == HISTORY_PATH:

            query = dict(request.url.params)

            start = date.fromisoformat(
                query["startDate"]
            )

            end = date.fromisoformat(
                query["endDate"]
            )

            history = []

            for entry in dataset["history"]:

                timestamp = datetime.fromisoformat(
                    entry["session"]["endedAt"]
                    .replace("Z", "+00:00")
                )

                workout_date = (
                    timestamp.astimezone(SEOUL).date()
                )

                if start <= workout_date <= end:
                    history.append(entry)

            return httpx.Response(
                200,
                json=deepcopy(history),
            )

        if path.startswith(
            "/api/v1/reports/sessions/"
        ):

            status, payload = resolve_report_response(
                dataset,
                path,
            )

            return httpx.Response(
                status,
                json=payload,
            )

        pytest.fail("Unexpected backend endpoint")

    return (
        credentials,
        dataset,
        make_client(credentials, handler),
    )


async def execute_posture_pipeline(
    credentials,
    backend,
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

    data = json.loads(
        prompt.data_message
    )["data"]

    return payload, data, prompt


@pytest.mark.asyncio
async def test_posture_populated_projection(
    posture_mcp_backend,
):

    credentials, dataset, backend = (
        posture_mcp_backend
    )

    payload, data, prompt = (
        await execute_posture_pipeline(
            credentials,
            backend,
        )
    )

    assert payload["eligibleSessions"] == 3
    assert payload["selectedSessions"] == 3
    assert payload["availableReports"] == 3
    assert payload["missingReports"] == 0

    assert len(payload["evaluations"]) == 3

    lowest = payload["lowestObservedScore"]

    assert lowest["exerciseId"] == "pushup"

    assert lowest["postureScore"] == 65.0

    assert payload[
        "scoredExerciseObservations"
    ] == 3

    repeated = payload[
        "repeatedWarningItems"
    ]

    assert len(repeated) == 1

    item = repeated[0]

    assert item["exerciseId"] == "pushup"

    assert item["itemId"] == "hip_alignment"

    assert item["affectedSessions"] == 2

    assert item["unit"] == "repetitions"

    assert {
        observation["warning"]
        for observation in item["observations"]
    } == {2.0, 4.0}

    assert data["lowestObservedScore"][
        "postureScore"
    ] == 65.0

    projected = data[
        "repeatedWarningItems"
    ][0]

    assert projected["affectedSessions"] == 2

    assert projected["exerciseRef"] == (
        data["lowestObservedScore"][
            "exerciseRef"
        ]
    )

    assert credentials.user_id not in (
        prompt.data_message
    )

    assert PRIVATE_FEEDBACK not in (
        prompt.data_message
    )

    for session_id in dataset["postureReports"]:

        assert session_id not in (
            prompt.data_message
        )

    for private in [
        "pushup",
        "hip_alignment",
        "engineVersion",
        "deviceFeedback",
    ]:

        assert private not in (
            prompt.data_message
        )

    assert data["exerciseLabelsVerified"] is False

    assert data["postureItemLabelsVerified"] is False


@pytest.mark.asyncio
async def test_posture_time_based_projection(
    posture_mcp_backend,
):

    credentials, dataset, backend = (
        posture_mcp_backend
    )

    for workout_date in [
        "2026-12-07",
        "2026-12-08",
    ]:

        report = get_report_by_date(
            dataset,
            workout_date,
        )

        # 시간 기반 집계 계약 검증용 합성 데이터
        report["postureSummary"]["postureItems"] = [
            make_posture_item(
                "pushup",
                basis="time",
                compliant=24,
                warning=6,
            )
        ]

    payload, data, _ = (
        await execute_posture_pipeline(
            credentials,
            backend,
        )
    )

    assert len(
        payload["repeatedWarningItems"]
    ) == 1

    item = data["repeatedWarningItems"][0]

    assert item["aggregationBasis"] == "time"

    assert item["unit"] == "seconds"

    assert item["affectedSessions"] == 2

    for observation in item["observations"]:

        assert observation["warning"] == 6.0

        assert observation["evaluated"] == 30.0

        assert observation["compliancePct"] == 80.0


@pytest.mark.asyncio
async def test_posture_null_and_zero_projection(
    posture_mcp_backend,
):

    credentials, dataset, backend = (
        posture_mcp_backend
    )

    unscored = get_report_by_date(
        dataset,
        "2026-12-07",
    )

    zero = get_report_by_date(
        dataset,
        "2026-12-08",
    )

    set_report_score(unscored, None)
    set_report_score(zero, 0.0)

    unscored["postureSummary"]["postureItems"] = []

    zero["postureSummary"]["postureItems"] = [
        make_posture_item(
            "pushup",
            compliant=0,
            warning=10,
        )
    ]

    _, data, _ = (
        await execute_posture_pipeline(
            credentials,
            backend,
        )
    )

    assert data["scoredExerciseObservations"] == 2

    assert data["unscoredExerciseObservations"] == 1

    scores = [
        item["postureScore"]
        for item in data["evaluations"]
    ]

    assert None in scores

    assert 0.0 in scores

    assert data["lowestObservedScore"][
        "postureScore"
    ] == 0.0


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_posture_analysis_scope_disclosed(
    posture_api,
    headers_a,
    endpoint,
):

    client, _ = posture_api

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
        endpoint,
    )

    assert result["success"] is True

    assert "최근 30일" in result["answer"]

    assert "최근 3개 세션" in (
        result["answer"]
    )

    assert "3개 리포트를 분석" in (
        result["answer"]
    )


def test_posture_missing_scope_disclosed(
    posture_api,
    headers_a,
):

    client, state = posture_api

    dataset = state["users"][USER_A]

    report = get_report_by_date(
        dataset,
        "2026-12-07",
    )

    del dataset["postureReports"][
        report["sessionId"]
    ]

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
    )

    assert result["success"] is True

    assert "최근 3개 세션" in (
        result["answer"]
    )

    assert "2개 리포트를 분석" in (
        result["answer"]
    )


def test_posture_empty_history_scope_disclosed(
    posture_api,
    headers_a,
):

    client, state = posture_api

    state["users"][USER_A][
        "history"
    ] = []

    result, _ = request_coaching(
        client,
        headers_a,
        POSTURE,
    )

    assert result["success"] is True

    assert "최근 0개 세션" in (
        result["answer"]
    )

    assert "0개 리포트를 분석" in (
        result["answer"]
    )

    assert report_requests(state) == []
