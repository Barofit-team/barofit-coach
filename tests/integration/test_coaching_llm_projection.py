import json

from unittest.mock import AsyncMock

import pytest

from app.services.backend_coaching.tomorrow import (
    recommend_tomorrow,
)

from app.services.backend_coaching.posture import (
    analyze_posture,
)

from app.services.backend_coaching.weekly import (
    recommend_weekly,
)

from app.services.backend_coaching.llm_prompt_builder import (
    build_coaching_prompt,
)

from tests.unit.test_backend_coaching import (
    TODAY,
    make_profile,
    make_recommendation,
    make_plan,
    make_progress,
    make_report,
    make_report_data,
)


@pytest.fixture
def facade():

    client = AsyncMock()

    client.get_user_profile.return_value = (
        make_profile()
    )

    client.get_weekly_plan.return_value = (
        make_plan()
    )

    client.get_workout_history.return_value = []

    client.get_recommended_routines.return_value = {
        "recommendations": [
            make_recommendation(),
        ],
    }

    client.get_weekly_progress.return_value = (
        make_progress()
    )

    client.get_recent_posture_reports.return_value = (
        make_report_data([
            make_report(70.0),
            make_report(85.0),
        ])
    )

    return client


@pytest.mark.parametrize(
    "tool,handler",
    [
        (
            "get_tomorrow_coaching",
            recommend_tomorrow,
        ),
        (
            "get_posture_coaching",
            analyze_posture,
        ),
        (
            "get_weekly_coaching",
            recommend_weekly,
        ),
    ],
)
@pytest.mark.asyncio
async def test_coaching_output_to_prompt(
    facade,
    tool,
    handler,
):

    # 실제 코칭 로직에서 생성된 결과 사용
    payload = await handler(
        facade,
        TODAY,
    )

    prompt = build_coaching_prompt(
        tool,
        payload,
    )

    result = json.loads(
        prompt.data_message
    )

    assert result["task"] == tool

    assert result["data"]

    assert "answer" not in result["data"]


@pytest.mark.asyncio
async def test_recommendation_card_not_sent_to_llm(
    facade,
):

    payload = await recommend_tomorrow(
        facade,
        TODAY,
    )

    original_card = payload[
        "recommended_routines"
    ][0]

    prompt = build_coaching_prompt(
        "get_tomorrow_coaching",
        payload,
    )

    assert original_card["routine_id"] not in (
        prompt.data_message
    )

    assert original_card["name"] not in (
        prompt.data_message
    )

    # 내부 응답의 실제 카드 데이터는 보존
    assert payload["recommended_routines"]


@pytest.mark.asyncio
async def test_posture_observation_scope_preserved(
    facade,
):

    payload = await analyze_posture(
        facade,
        TODAY,
    )

    prompt = build_coaching_prompt(
        "get_posture_coaching",
        payload,
    )

    data = json.loads(
        prompt.data_message
    )["data"]

    assert data["selectedSessions"] == 2

    assert data["availableReports"] == 2

    assert data["lowestObservedScore"][
        "postureScore"
    ] == 70.0


@pytest.mark.asyncio
async def test_weekly_draft_remains_read_only(
    facade,
):

    payload = await recommend_weekly(
        facade,
        TODAY,
    )

    prompt = build_coaching_prompt(
        "get_weekly_coaching",
        payload,
    )

    data = json.loads(
        prompt.data_message
    )["data"]

    assert data["planSaved"] is False

    assert data["weeklyGoal"] == 4

    assert data["suggestedDates"] == (
        payload["suggestedDates"]
    )
