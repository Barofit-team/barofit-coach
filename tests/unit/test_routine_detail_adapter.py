from copy import deepcopy
from datetime import date, timedelta
from uuid import uuid4
from unittest.mock import AsyncMock

import pytest

from app.clients.adapters.routine import RoutineAdapter

from app.clients.adapters.routine_normalizer import (
    normalize_recommendations,
    normalize_weekly_plan,
    normalize_weekly_goal_progress,
)

from app.clients.backend_endpoints import (
    BackendEndpoint,
)

from app.clients.exceptions import (
    BarofitResponseError,
    BarofitConnectionError,
)


WEEK = "2026-12-07"


def make_exercise():

    return {
        "id": str(uuid4()),
        "exerciseId": "pushup",
        "name": "푸시업",
        "measurementType": "REPS",
        "order": 1,
        "category": "UPPER_BODY",
        "equipment": "NONE",
        "assessmentStatus": "READY",
        "sets": [
            {
                "id": str(uuid4()),
                "order": 1,
                "targetReps": 10,
                "targetDurationSeconds": None,
                "weightKg": None,
                "restSeconds": 30,
                "timeLimitSeconds": 60,
            },
        ],
    }


def make_routine():

    return {
        "id": str(uuid4()),
        "name": "상체 운동 루틴",
        "difficulty": "BEGINNER",
        "type": "TEMPLATE",
        "templateId": None,
        "category": "UPPER_BODY",
        "exercises": [make_exercise()],
        "interExerciseRestSeconds": 30,
    }


def make_recommendation():

    return {
        "template": make_routine(),
        "reason": "운동 목표와 경력을 반영했습니다.",
        "assessmentReady": True,
        "estimatedKcal": 120,
    }


@pytest.fixture
def recommendations():

    return {
        "recommendations": [
            make_recommendation(),
        ],
        "notice": "테스트 추천 안내",
    }


@pytest.fixture
def weekly_plan():

    start = date.fromisoformat(WEEK)

    days = [
        {
            "date": (
                start + timedelta(days=index)
            ).isoformat(),
            "planId": None,
            "routine": None,
            "steps": [],
            "estimatedMinutes": None,
            "estimatedKcal": None,
        }
        for index in range(7)
    ]

    routine = make_routine()

    days[0].update({
        "planId": str(uuid4()),
        "routine": routine,
        "steps": [
            {
                "type": "EXERCISE",
                "exercise": deepcopy(
                    routine["exercises"][0]
                ),
                "restSeconds": None,
            }
        ],
        "estimatedMinutes": 15,
        "estimatedKcal": 120,
    })

    return {
        "weekStart": WEEK,
        "days": days,
    }


@pytest.fixture
def progress():

    return {
        "weekStart": WEEK,
        "weeklyGoal": 4,
        "completedCount": 3,
        "goalProgress": 3,
        "completedDates": [
            "2026-12-07",
            "2026-12-08",
            "2026-12-09",
        ],
        "streakWeeks": 2,
    }


def test_normalize_recommendation(recommendations):

    result = normalize_recommendations(
        recommendations
    )

    item = result["recommendations"][0]

    assert item["estimatedKcal"] == 120
    assert item["assessmentReady"] is True
    assert item["template"]["exerciseCount"] == 1
    assert item["template"]["totalSetCount"] == 1


def test_empty_recommendations(recommendations):

    recommendations["recommendations"] = []

    result = normalize_recommendations(
        recommendations
    )

    assert result["recommendations"] == []


def test_recommendation_limit(recommendations):

    recommendations["recommendations"] = [
        make_recommendation()
        for _ in range(4)
    ]

    with pytest.raises(BarofitResponseError):
        normalize_recommendations(recommendations)


def test_duplicate_recommendations(recommendations):

    item = recommendations["recommendations"][0]

    recommendations["recommendations"].append(
        deepcopy(item)
    )

    with pytest.raises(BarofitResponseError):
        normalize_recommendations(recommendations)


def test_unknown_calories_preserved(recommendations):

    item = recommendations["recommendations"][0]

    item["estimatedKcal"] = None

    result = normalize_recommendations(
        recommendations
    )

    assert (
        result["recommendations"][0]["estimatedKcal"]
        is None
    )


def test_no_fabricated_duration(recommendations):

    result = normalize_recommendations(
        recommendations
    )

    assert "estimatedMinutes" not in (
        result["recommendations"][0]
    )


def test_assessment_not_ready(recommendations):

    item = recommendations["recommendations"][0]

    item["assessmentReady"] = False

    item["template"]["exercises"][0][
        "assessmentStatus"
    ] = "PLANNED"

    result = normalize_recommendations(
        recommendations
    )

    assert (
        result["recommendations"][0]["assessmentReady"]
        is False
    )


def test_assessment_mismatch_rejected(recommendations):

    item = recommendations["recommendations"][0]

    item["template"]["exercises"][0][
        "assessmentStatus"
    ] = "PLANNED"

    with pytest.raises(BarofitResponseError):
        normalize_recommendations(recommendations)


def test_user_routine_not_recommended(recommendations):

    recommendations["recommendations"][0][
        "template"
    ]["type"] = "USER"

    with pytest.raises(BarofitResponseError):
        normalize_recommendations(recommendations)


def test_duration_exercise(recommendations):

    exercise = recommendations[
        "recommendations"
    ][0]["template"]["exercises"][0]

    exercise["measurementType"] = "DURATION"

    target = exercise["sets"][0]

    target["targetReps"] = None
    target["targetDurationSeconds"] = 30
    target["timeLimitSeconds"] = None

    result = normalize_recommendations(
        recommendations
    )

    target = result["recommendations"][0][
        "template"
    ]["exercises"][0]["sets"][0]

    assert target["targetDurationSeconds"] == 30
    assert target["targetReps"] is None


def test_invalid_repetition_set(recommendations):

    target = recommendations[
        "recommendations"
    ][0]["template"]["exercises"][0]["sets"][0]

    target["targetDurationSeconds"] = 30

    with pytest.raises(BarofitResponseError):
        normalize_recommendations(recommendations)


def test_private_fields_removed(recommendations):

    item = recommendations["recommendations"][0]

    item["template"]["ownerUserId"] = "private-owner"
    item["template"]["accessToken"] = "private-token"

    result = normalize_recommendations(
        recommendations
    )

    assert "private-owner" not in str(result)
    assert "private-token" not in str(result)


def test_weekly_plan_normalization(weekly_plan):

    result = normalize_weekly_plan(
        weekly_plan,
        WEEK,
    )

    assert len(result["days"]) == 7
    assert result["plannedDays"] == 1


def test_unassigned_day_preserved(weekly_plan):

    result = normalize_weekly_plan(
        weekly_plan,
        WEEK,
    )

    day = result["days"][1]

    assert day["hasPlan"] is False
    assert day["routine"] is None
    assert day["estimatedMinutes"] is None
    assert day["estimatedKcal"] is None


def test_missing_day_rejected(weekly_plan):

    weekly_plan["days"].pop()

    with pytest.raises(BarofitResponseError):
        normalize_weekly_plan(weekly_plan, WEEK)


def test_duplicate_date_rejected(weekly_plan):

    weekly_plan["days"][1]["date"] = WEEK

    with pytest.raises(BarofitResponseError):
        normalize_weekly_plan(weekly_plan, WEEK)


def test_wrong_week_rejected(weekly_plan):

    with pytest.raises(BarofitResponseError):

        normalize_weekly_plan(
            weekly_plan,
            "2026-12-14",
        )


def test_plan_step_mismatch(weekly_plan):

    weekly_plan["days"][0]["steps"] = []

    with pytest.raises(BarofitResponseError):
        normalize_weekly_plan(weekly_plan, WEEK)


def test_valid_rest_step(weekly_plan):

    day = weekly_plan["days"][0]

    second = make_exercise()
    second["order"] = 2

    day["routine"]["exercises"].append(second)

    day["steps"].extend([
        {
            "type": "REST",
            "exercise": None,
            "restSeconds": 30,
        },
        {
            "type": "EXERCISE",
            "exercise": deepcopy(second),
            "restSeconds": None,
        },
    ])

    result = normalize_weekly_plan(
        weekly_plan,
        WEEK,
    )

    assert (
        result["days"][0]["routine"]["exerciseCount"]
        == 2
    )


def test_invalid_empty_day(weekly_plan):

    weekly_plan["days"][1]["estimatedKcal"] = 100

    with pytest.raises(BarofitResponseError):
        normalize_weekly_plan(weekly_plan, WEEK)


def test_weekly_goal_progress(progress):

    result = normalize_weekly_goal_progress(
        progress,
        WEEK,
    )

    assert result["goalProgress"] == 3
    assert result["achievementRate"] == 75.0
    assert result["remainingDays"] == 1


def test_goal_exceeded(progress):

    progress["completedCount"] = 5
    progress["goalProgress"] = 4

    progress["completedDates"] += [
        "2026-12-10",
        "2026-12-11",
    ]

    result = normalize_weekly_goal_progress(
        progress,
        WEEK,
    )

    assert result["completedCount"] == 5
    assert result["achievementRate"] == 100.0
    assert result["remainingDays"] == 0


def test_goal_progress_not_percentage(progress):

    progress["goalProgress"] = 75

    with pytest.raises(BarofitResponseError):

        normalize_weekly_goal_progress(
            progress,
            WEEK,
        )


def test_completed_count_mismatch(progress):

    progress["completedCount"] = 1

    with pytest.raises(BarofitResponseError):

        normalize_weekly_goal_progress(
            progress,
            WEEK,
        )


def test_date_outside_week(progress):

    progress["completedDates"][0] = "2026-12-06"

    with pytest.raises(BarofitResponseError):

        normalize_weekly_goal_progress(
            progress,
            WEEK,
        )


def test_duplicate_completed_date(progress):

    progress["completedDates"][1] = (
        progress["completedDates"][0]
    )

    with pytest.raises(BarofitResponseError):

        normalize_weekly_goal_progress(
            progress,
            WEEK,
        )


def test_wrong_progress_week(progress):

    with pytest.raises(BarofitResponseError):

        normalize_weekly_goal_progress(
            progress,
            "2026-12-14",
        )


@pytest.mark.asyncio
async def test_recommendation_endpoint(recommendations):

    client = AsyncMock()
    client.get.return_value = recommendations

    adapter = RoutineAdapter(client)

    await adapter.get_recommended_routines()

    client.get.assert_awaited_once_with(
        BackendEndpoint.ROUTINE_RECOMMENDATIONS
    )


@pytest.mark.asyncio
async def test_weekly_plan_endpoint(weekly_plan):

    client = AsyncMock()
    client.get.return_value = weekly_plan

    adapter = RoutineAdapter(client)

    await adapter.get_weekly_plan(WEEK)

    client.get.assert_awaited_once_with(
        BackendEndpoint.WEEKLY_PLAN,
        query_params={"weekStart": WEEK},
    )


@pytest.mark.asyncio
async def test_weekly_goal_endpoint(progress):

    client = AsyncMock()
    client.get.return_value = progress

    adapter = RoutineAdapter(client)

    await adapter.get_weekly_goal_progress(WEEK)

    client.get.assert_awaited_once_with(
        BackendEndpoint.WEEKLY_GOAL_PROGRESS,
        query_params={"weekStart": WEEK},
    )


@pytest.mark.asyncio
async def test_backend_failure_no_fallback():

    client = AsyncMock()

    client.get.side_effect = BarofitConnectionError(
        "Backend unavailable"
    )

    adapter = RoutineAdapter(client)

    with pytest.raises(BarofitConnectionError):
        await adapter.get_recommended_routines()
