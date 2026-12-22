from copy import deepcopy
from datetime import date, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.services.backend_coaching.policy import (
    resolve_today,
    get_week_start,
    get_week_end,
    get_history_range,
)

from app.services.backend_coaching.tomorrow import (
    recommend_tomorrow,
    build_recommendation_card,
)

from app.services.backend_coaching.posture import (
    analyze_posture,
    summarize_posture_reports,
)

from app.services.backend_coaching.weekly import (
    recommend_weekly,
    build_weekly_draft,
)

from app.clients.exceptions import BarofitConnectionError


TODAY = date(2026, 12, 7)


def make_profile():

    return {
        "isOnboarded": True,
        "profile": {
            "goal": "STRENGTH",
            "experienceLevel": "BEGINNER",
            "weeklyWorkoutDays": 4,
            "discomfortAreas": [],
            "coachingStyle": "FRIENDLY",
        },
    }


def make_recommendation():

    return {
        "template": {
            "id": str(uuid4()),
            "name": "상체 루틴",
            "category": "UPPER_BODY",
            "exercises": [
                {
                    "exerciseId": "pushup",
                    "name": "푸시업",
                }
            ],
        },
        "estimatedKcal": 30,
        "assessmentReady": True,
        "reason": "테스트 추천 근거",
    }


def make_plan(start=TODAY):

    return {
        "weekStart": start.isoformat(),
        "plannedDays": 0,
        "days": [
            {
                "date": (
                    start + timedelta(days=index)
                ).isoformat(),
                "hasPlan": False,
                "routine": None,
                "estimatedMinutes": None,
                "estimatedKcal": None,
            }
            for index in range(7)
        ],
    }


def make_progress(
    goal=4,
    completed=(),
    consistent=True,
):

    return {
        "goalProgress": {
            "weeklyGoal": goal,
            "completedCount": len(completed),
            "completedDates": list(completed),
        },
        "workoutProgress": {
            "completedDates": list(completed),
        },
        "completedDatesConsistent": consistent,
        "analytics": {
            "sessionCount": 0,
            "aggregationMayBeDelayed": True,
        },
    }


def make_report(score=80.0, warning=2):

    return {
        "workoutDate": TODAY.isoformat(),
        "report": {
            "sessionId": str(uuid4()),
            "status": "COMPLETED",
            "exercises": [
                {
                    "exerciseId": "pushup",
                    "name": "푸시업",
                    "completedSets": 1,
                    "actualReps": 10,
                    "actualDurationSeconds": 30,
                    "postureScore": score,
                }
            ],
            "postureSummary": {
                "postureItems": [
                    {
                        "exercise": "pushup",
                        "itemId": "hip_alignment",
                        "engineVersion": "pose-2.0",
                        "aggregationBasis": "repetition",
                        "unit": "repetitions",
                        "compliancePct": 80.0,
                        "warning": warning,
                        "evaluated": 10,
                    }
                ]
            },
        },
    }


def make_report_data(reports):

    return {
        "eligibleSessions": len(reports),
        "selectedSessions": len(reports),
        "availableReports": len(reports),
        "missingReports": 0,
        "reports": reports,
    }


@pytest.fixture
def facade():

    client = AsyncMock()

    client.get_user_profile.return_value = make_profile()

    client.get_weekly_plan.return_value = make_plan()

    client.get_workout_history.return_value = []

    client.get_recommended_routines.return_value = {
        "recommendations": [make_recommendation()],
    }

    client.get_weekly_progress.return_value = (
        make_progress()
    )

    client.get_recent_posture_reports.return_value = (
        make_report_data([make_report()])
    )

    return client


# 날짜 정책 테스트

def test_today_override():

    assert resolve_today(TODAY) == TODAY


def test_invalid_today():

    with pytest.raises(ValueError):
        resolve_today("2026-12-07")


def test_week_start():

    assert get_week_start(
        date(2026, 12, 13)
    ) == TODAY


def test_week_end():

    assert get_week_end(TODAY) == date(
        2026, 12, 13
    )


def test_history_range():

    assert get_history_range(TODAY, 7) == (
        date(2026, 12, 1),
        TODAY,
    )


@pytest.mark.parametrize("days", [0, 91, True])
def test_invalid_history_days(days):

    with pytest.raises(ValueError):
        get_history_range(TODAY, days)


# 내일 운동 추천 테스트

@pytest.mark.asyncio
async def test_tomorrow_recommendation(facade):

    result = await recommend_tomorrow(
        facade, TODAY
    )

    assert result["date"] == "2026-12-08"
    assert len(result["recommended_routines"]) == 1
    assert result["planSaved"] is False


@pytest.mark.asyncio
async def test_tomorrow_not_onboarded(facade):

    facade.get_user_profile.return_value = {
        "isOnboarded": False,
        "profile": None,
    }

    result = await recommend_tomorrow(
        facade, TODAY
    )

    assert result["recommended_routines"] == []

    facade.get_weekly_plan.assert_not_awaited()

    facade.get_recommended_routines.assert_not_awaited()


@pytest.mark.asyncio
async def test_tomorrow_cross_week(facade):

    sunday = date(2026, 12, 13)
    monday = date(2026, 12, 14)

    facade.get_weekly_plan.return_value = make_plan(
        monday
    )

    result = await recommend_tomorrow(
        facade, sunday
    )

    assert result["date"] == monday.isoformat()

    facade.get_weekly_plan.assert_awaited_once_with(
        monday
    )


@pytest.mark.asyncio
async def test_existing_plan_preserved(facade):

    plan = make_plan()

    plan["days"][1]["hasPlan"] = True

    facade.get_weekly_plan.return_value = plan

    result = await recommend_tomorrow(
        facade, TODAY
    )

    assert result["existingPlan"]["hasPlan"] is True
    assert result["planSaved"] is False


@pytest.mark.asyncio
async def test_empty_recommendations(facade):

    facade.get_recommended_routines.return_value = {
        "recommendations": [],
    }

    result = await recommend_tomorrow(
        facade, TODAY
    )

    assert result["recommended_routines"] == []


@pytest.mark.asyncio
async def test_recommendation_order_preserved(facade):

    recommendations = [
        make_recommendation()
        for _ in range(3)
    ]

    facade.get_recommended_routines.return_value = {
        "recommendations": recommendations,
    }

    result = await recommend_tomorrow(
        facade, TODAY
    )

    assert [
        item["routine_id"]
        for item in result["recommended_routines"]
    ] == [
        item["template"]["id"]
        for item in recommendations
    ]


def test_card_uses_backend_id():

    item = make_recommendation()

    card = build_recommendation_card(item)

    assert card["routine_id"] == item["template"]["id"]

    assert card["is_mock"] is False


def test_card_unknown_duration():

    card = build_recommendation_card(
        make_recommendation()
    )

    assert card["estimated_minutes"] is None


def test_card_unknown_calories():

    item = make_recommendation()
    item["estimatedKcal"] = None

    card = build_recommendation_card(item)

    assert card["estimated_kcal"] is None


@pytest.mark.asyncio
async def test_tomorrow_backend_failure(facade):

    facade.get_workout_history.side_effect = (
        BarofitConnectionError("Backend unavailable")
    )

    with pytest.raises(BarofitConnectionError):

        await recommend_tomorrow(
            facade, TODAY
        )

    facade.get_recommended_routines.assert_not_awaited()


# 자세 분석 테스트

def test_lowest_observed_score():

    result = summarize_posture_reports(
        make_report_data([
            make_report(90),
            make_report(65),
            make_report(80),
        ])
    )

    assert result["lowestObservedScore"][
        "postureScore"
    ] == 65


def test_null_score_excluded():

    result = summarize_posture_reports(
        make_report_data([
            make_report(None),
            make_report(80),
        ])
    )

    assert result["lowestObservedScore"][
        "postureScore"
    ] == 80

    assert result["unscoredExerciseObservations"] == 1


def test_zero_score_preserved():

    result = summarize_posture_reports(
        make_report_data([
            make_report(0.0),
            make_report(80),
        ])
    )

    assert result["lowestObservedScore"][
        "postureScore"
    ] == 0.0


def test_empty_reports():

    result = summarize_posture_reports(
        make_report_data([])
    )

    assert result["lowestObservedScore"] is None

    assert result["scoredExerciseObservations"] == 0


def test_repeated_warning_across_sessions():

    result = summarize_posture_reports(
        make_report_data([
            make_report(),
            make_report(),
        ])
    )

    repeated = result["repeatedWarningItems"]

    assert len(repeated) == 1
    assert repeated[0]["affectedSessions"] == 2


def test_single_session_not_repeated():

    result = summarize_posture_reports(
        make_report_data([make_report()])
    )

    assert result["repeatedWarningItems"] == []


def test_duplicate_items_not_multiple_sessions():

    report = make_report()

    items = report["report"][
        "postureSummary"
    ]["postureItems"]

    items.append(deepcopy(items[0]))

    result = summarize_posture_reports(
        make_report_data([report])
    )

    assert result["repeatedWarningItems"] == []


def test_different_units_not_grouped():

    first = make_report()
    second = make_report()

    item = second["report"][
        "postureSummary"
    ]["postureItems"][0]

    item["aggregationBasis"] = "time"
    item["unit"] = "seconds"

    result = summarize_posture_reports(
        make_report_data([first, second])
    )

    assert result["repeatedWarningItems"] == []


def test_different_engines_not_grouped():

    first = make_report()
    second = make_report()

    second["report"]["postureSummary"][
        "postureItems"
    ][0]["engineVersion"] = "pose-other"

    result = summarize_posture_reports(
        make_report_data([first, second])
    )

    assert result["repeatedWarningItems"] == []


def test_no_warning_not_repeated():

    result = summarize_posture_reports(
        make_report_data([
            make_report(warning=0),
            make_report(warning=0),
        ])
    )

    assert result["repeatedWarningItems"] == []


@pytest.mark.asyncio
async def test_posture_coaching(facade):

    result = await analyze_posture(
        facade, TODAY
    )

    assert result["availableReports"] == 1

    assert result["lowestObservedScore"][
        "postureScore"
    ] == 80.0

    facade.get_recent_posture_reports.assert_awaited_once_with(
        date(2026, 11, 8),
        TODAY,
        max_sessions=6,
    )


@pytest.mark.asyncio
async def test_missing_report_disclosed(facade):

    data = make_report_data([make_report()])

    data["selectedSessions"] = 2
    data["missingReports"] = 1

    facade.get_recent_posture_reports.return_value = data

    result = await analyze_posture(
        facade, TODAY
    )

    assert result["missingReports"] == 1
    assert "제외" in result["answer"]


# 주간 계획 테스트

def test_remaining_goal():

    result = build_weekly_draft(
        TODAY,
        make_progress(goal=4),
        make_plan(),
    )

    assert result["remainingGoal"] == 4


def test_completed_goal_no_suggestions():

    result = build_weekly_draft(
        TODAY,
        make_progress(
            goal=2,
            completed=[
                "2026-12-07",
                "2026-12-08",
            ],
        ),
        make_plan(),
    )

    assert result["suggestedDates"] == []


def test_no_past_date_suggestion():

    result = build_weekly_draft(
        date(2026, 12, 11),
        make_progress(),
        make_plan(),
    )

    assert all(
        value >= "2026-12-11"
        for value in result["suggestedDates"]
    )


def test_existing_plan_not_duplicated():

    plan = make_plan()
    plan["days"][2]["hasPlan"] = True

    result = build_weekly_draft(
        TODAY,
        make_progress(),
        plan,
    )

    assert "2026-12-09" in result[
        "existingPlanDates"
    ]

    assert "2026-12-09" not in result[
        "suggestedDates"
    ]


def test_completed_date_not_suggested():

    result = build_weekly_draft(
        TODAY,
        make_progress(
            completed=["2026-12-07"]
        ),
        make_plan(),
    )

    assert "2026-12-07" not in result[
        "suggestedDates"
    ]


def test_inconsistent_progress_no_suggestions():

    result = build_weekly_draft(
        TODAY,
        make_progress(consistent=False),
        make_plan(),
    )

    assert result["suggestedDates"] == []


def test_suggestions_not_consecutive():

    result = build_weekly_draft(
        TODAY,
        make_progress(),
        make_plan(),
    )

    days = [
        date.fromisoformat(value)
        for value in result["suggestedDates"]
    ]

    assert all(
        (second - first).days > 1
        for first, second in zip(days, days[1:])
    )


def test_unreachable_goal_not_forced():

    result = build_weekly_draft(
        date(2026, 12, 13),
        make_progress(goal=6),
        make_plan(),
    )

    assert len(result["suggestedDates"]) <= 1

    assert result["remainingUnscheduledDays"] >= 5


def test_weekly_does_not_modify_plan():

    plan = make_plan()
    original = deepcopy(plan)

    build_weekly_draft(
        TODAY,
        make_progress(),
        plan,
    )

    assert plan == original


@pytest.mark.asyncio
async def test_weekly_coaching(facade):

    result = await recommend_weekly(
        facade, TODAY
    )

    assert result["weekStart"] == "2026-12-07"

    assert result["planSaved"] is False


@pytest.mark.asyncio
async def test_weekly_not_onboarded(facade):

    facade.get_user_profile.return_value = {
        "isOnboarded": False,
        "profile": None,
    }

    result = await recommend_weekly(
        facade, TODAY
    )

    assert result["suggestedDates"] == []

    facade.get_weekly_progress.assert_not_awaited()


@pytest.mark.asyncio
async def test_weekly_backend_failure(facade):

    facade.get_weekly_progress.side_effect = (
        BarofitConnectionError("Backend unavailable")
    )

    with pytest.raises(BarofitConnectionError):

        await recommend_weekly(
            facade, TODAY
        )


# 사용자 표시용 숫자 포맷팅 검증
@pytest.mark.parametrize(
    "value,expected",
    [
        (33.3333333, "33.3"),
        (66.6666667, "66.7"),
        (83.121212, "83.1"),
        (92.666666, "92.7"),
        (100.0, "100"),
        (85.0, "85"),
        (0.0, "0"),
    ],
)
def test_coaching_number_format(value, expected):
    from app.services.coaching_number_format import (
        format_coaching_number,
    )

    assert format_coaching_number(value) == expected


# 실제 주간 목표 달성률 출력 검증
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "completed_count,expected",
    [
        (1, "33.3%"),
        (2, "66.7%"),
        (3, "100%"),
    ],
)
async def test_weekly_achievement_number_format(
    facade,
    completed_count,
    expected,
):
    account = make_profile()
    account["profile"]["weeklyWorkoutDays"] = 3

    completed_dates = [
        (TODAY + timedelta(days=i)).isoformat()
        for i in range(completed_count)
    ]

    facade.get_user_profile.return_value = account

    facade.get_weekly_progress.return_value = make_progress(
        goal=3,
        completed=completed_dates,
    )

    result = await recommend_weekly(
        facade,
        TODAY + timedelta(days=2),
    )

    assert f"목표 달성률은 {expected}예요." in result["answer"]

    assert result["completedCount"] == completed_count
    assert result["weeklyGoal"] == 3


# 실제 자세 점수 표시 및 원본 정밀도 보존
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "score,expected",
    [
        (83.121212, "83.1"),
        (92.666666, "92.7"),
        (85.0, "85"),
        (0.0, "0"),
    ],
)
async def test_posture_score_number_format(
    facade,
    score,
    expected,
):
    facade.get_recent_posture_reports.return_value = (
        make_report_data([make_report(score)])
    )

    result = await analyze_posture(facade, TODAY)

    assert f"자세 점수는 {expected}점이에요." in result["answer"]

    assert result["lowestObservedScore"]["postureScore"] == score
    assert result["evaluations"][0]["postureScore"] == score


# Mock 서비스에서도 동일한 출력 정책 적용
def test_mock_posture_number_format(tmp_path):
    import json

    from app.services.coaching import CoachingService

    score = 83.121212

    fixture = tmp_path / "coaching.json"

    fixture.write_text(
        json.dumps({
            "posture_reports": [{
                "exercise_name": "스쿼트",
                "posture_score": score,
                "tracking_available_pct": 100,
                "error_count_basis": "repetition",
                "errors": [],
            }],
        }),
        encoding="utf-8",
    )

    service = CoachingService(
        fixture_path=fixture,
        today=TODAY,
    )

    result = service.analyze_posture()

    assert "83.1점" in result["answer"]
    assert "83.121212점" not in result["answer"]

    assert result["posture_analysis"][0]["posture_score"] == score
