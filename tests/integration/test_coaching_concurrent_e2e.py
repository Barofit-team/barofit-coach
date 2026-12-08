import asyncio

from copy import deepcopy
from datetime import date, datetime

import httpx
import pytest

from app.security.credential_context import (
    bind_backend_credentials,
    get_current_credentials,
)

from app.services.backend_coaching import (
    tomorrow,
    posture,
    weekly,
)

from app.services.backend_coaching.llm_prompt_builder import (
    build_coaching_prompt,
)

from services.mcp.authenticated_client import (
    open_authenticated_mcp,
)

from tests.unit.test_secure_backend import (
    make_credentials,
    make_client,
    TOKEN_A,
    TOKEN_B,
)

from tests.integration.coaching_e2e_fixtures import (
    TODAY,
    SEOUL,
    make_user_dataset,
)

from tests.integration.posture_e2e_fixtures import (
    build_posture_dataset,
    resolve_report_response,
)

from tests.integration.weekly_e2e_fixtures import (
    build_weekly_dataset,
    resolve_weekly_response,
    WEEKLY_PATHS,
)


TOMORROW_TOOL = "get_tomorrow_coaching"

POSTURE_TOOL = "get_posture_coaching"

WEEKLY_TOOL = "get_weekly_coaching"


@pytest.mark.parametrize(
    "tool",
    [
        TOMORROW_TOOL,
        POSTURE_TOOL,
        WEEKLY_TOOL,
    ],
)
@pytest.mark.asyncio
async def test_concurrent_populated_coaching(
    monkeypatch,
    tool,
):

    import json

    for module in [tomorrow, posture, weekly]:

        monkeypatch.setattr(
            module,
            "resolve_today",
            lambda today=None: TODAY,
        )

    first = make_credentials(TOKEN_A)

    second = make_credentials(TOKEN_B)

    first_data = make_user_dataset(
        first.user_id,
    )

    second_data = make_user_dataset(
        second.user_id,
        second_user=True,
    )

    for dataset in [first_data, second_data]:

        build_weekly_dataset(dataset)

    build_posture_dataset(first_data)

    build_posture_dataset(
        second_data,
        second_user=True,
    )

    ready = {
        first.user_id: asyncio.Event(),
        second.user_id: asyncio.Event(),
    }

    observed = []

    async def worker(
        credentials,
        dataset,
        token,
        other_user,
    ):

        request_count = 0

        async def handler(request):

            nonlocal request_count

            request_count += 1

            assert request.method == "GET"

            assert request.headers[
                "Authorization"
            ] == f"Bearer {token}"

            assert (
                get_current_credentials()
                is credentials
            )

            path = request.url.path

            query = dict(request.url.params)

            observed.append(
                (credentials.user_id, path)
            )

            # 최초 Backend 요청을 실제로 중첩
            if request_count == 1:

                ready[credentials.user_id].set()

                await asyncio.wait_for(
                    ready[other_user].wait(),
                    timeout=5,
                )

                await asyncio.sleep(0)

                assert (
                    get_current_credentials()
                    is credentials
                )

            if path == "/api/v1/users/me":

                payload = dataset["account"]

            elif path == "/api/v1/workout-plans":

                payload = dataset["weeklyPlan"]

                assert query["weekStart"] == (
                    payload["weekStart"]
                )

            elif path == (
                "/api/v1/routine-templates/recommendations"
            ):

                payload = dataset["recommendations"]

            elif path == (
                "/api/v1/workout-sessions/history"
            ):

                start = date.fromisoformat(
                    query["startDate"]
                )

                end = date.fromisoformat(
                    query["endDate"]
                )

                payload = []

                for entry in dataset["history"]:

                    ended = datetime.fromisoformat(
                        entry["session"]["endedAt"]
                        .replace("Z", "+00:00")
                    )

                    workout_date = ended.astimezone(
                        SEOUL
                    ).date()

                    if start <= workout_date <= end:
                        payload.append(entry)

            elif path.startswith(
                "/api/v1/reports/sessions/"
            ):

                status, payload = resolve_report_response(
                    dataset,
                    path,
                )

                # 다른 사용자의 리포트 요청은 실패
                assert status == 200

                return httpx.Response(
                    status,
                    json=payload,
                )

            elif path in WEEKLY_PATHS:

                payload = resolve_weekly_response(
                    dataset,
                    path,
                    query,
                )

            else:

                pytest.fail(
                    f"Unexpected endpoint: {path}"
                )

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
                        tool,
                        {},
                    )

                    prompt = build_coaching_prompt(
                        tool,
                        payload,
                    )

                    assert (
                        get_current_credentials()
                        is credentials
                    )

        assert get_current_credentials() is None

        data = json.loads(
            prompt.data_message
        )["data"]

        return payload, data, prompt

    a, b = await asyncio.wait_for(
        asyncio.gather(
            worker(
                first,
                first_data,
                TOKEN_A,
                second.user_id,
            ),
            worker(
                second,
                second_data,
                TOKEN_B,
                first.user_id,
            ),
        ),
        timeout=30,
    )

    first_payload, first_projection, first_prompt = a

    second_payload, second_projection, second_prompt = b

    assert all(
        event.is_set()
        for event in ready.values()
    )

    assert {
        user_id
        for user_id, _ in observed
    } == {
        first.user_id,
        second.user_id,
    }

    if tool == TOMORROW_TOOL:

        first_card = first_payload[
            "recommended_routines"
        ][0]

        second_card = second_payload[
            "recommended_routines"
        ][0]

        assert first_card["routine_id"] != (
            second_card["routine_id"]
        )

        assert first_card["exercises"] == ["푸시업"]

        assert second_card["exercises"] == ["스쿼트"]

        assert first_projection["profile"][
            "weeklyWorkoutDays"
        ] == 4

        assert second_projection["profile"][
            "weeklyWorkoutDays"
        ] == 3

    elif tool == POSTURE_TOOL:

        assert first_projection[
            "lowestObservedScore"
        ]["postureScore"] == 65.0

        assert second_projection[
            "lowestObservedScore"
        ]["postureScore"] == 93.0

        assert len(
            first_projection["repeatedWarningItems"]
        ) == 1

        assert second_projection[
            "repeatedWarningItems"
        ] == []

    else:

        assert first_projection["weeklyGoal"] == 4

        assert second_projection["weeklyGoal"] == 3

        assert first_projection["completedCount"] == 2

        assert second_projection["completedCount"] == 1

    # 사용자 식별자와 인증 정보가 LLM 입력에 포함되지 않음
    for prompt in [first_prompt, second_prompt]:

        for private in [
            first.user_id,
            second.user_id,
            TOKEN_A,
            TOKEN_B,
        ]:

            assert private not in prompt.data_message

    assert get_current_credentials() is None
