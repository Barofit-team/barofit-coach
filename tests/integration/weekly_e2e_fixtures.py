from copy import deepcopy
from datetime import timedelta

from tests.integration.coaching_e2e_fixtures import (
    WEEK_START,
)


GOAL_PATH = "/api/v1/workout-plans/weekly-progress"

WORKOUT_PROGRESS_PATH = (
    "/api/v1/workout-sessions/weekly-progress"
)

ANALYTICS_PATH = "/api/v1/statistics/summary"

WEEKLY_PATHS = {
    GOAL_PATH,
    WORKOUT_PROGRESS_PATH,
    ANALYTICS_PATH,
}


def set_weekly_progress(
    dataset,
    *,
    goal,
    completed_dates,
    workout_dates=None,
    session_count=None,
    week_start=WEEK_START,
):

    dates = sorted(completed_dates)

    # 주간 목표와 완료 날짜 계약 구성
    dataset["weeklyGoalProgress"] = {
        "weekStart": week_start.isoformat(),
        "weeklyGoal": goal,
        "completedCount": len(dates),
        "goalProgress": min(goal, len(dates)),
        "completedDates": dates,
        "streakWeeks": 2,
    }

    dataset["workoutWeeklyProgress"] = {
        "weekStart": week_start.isoformat(),
        "completedDates": (
            dates.copy()
            if workout_dates is None
            else sorted(workout_dates)
        ),
    }

    # 완료 일수와 Analytics 세션 수 분리
    count = (
        len(dates)
        if session_count is None
        else session_count
    )

    dataset["analyticsSummary"] = {
        "sessionCount": count,
        "totalDurationSeconds": count * 900,
        "totalReps": count * 30,
    }

    dataset["account"]["profile"][
        "weeklyWorkoutDays"
    ] = goal

    dataset["completedDates"] = dates.copy()

    return dataset


def build_weekly_dataset(dataset):

    return set_weekly_progress(
        dataset,
        goal=dataset["account"]["profile"][
            "weeklyWorkoutDays"
        ],
        completed_dates=dataset["completedDates"],
    )


def resolve_weekly_response(dataset, path, query):

    if path == GOAL_PATH:

        payload = dataset["weeklyGoalProgress"]

        assert query == {
            "weekStart": payload["weekStart"],
        }

    elif path == WORKOUT_PROGRESS_PATH:

        payload = dataset["workoutWeeklyProgress"]

        assert query == {
            "weekStart": payload["weekStart"],
        }

    elif path == ANALYTICS_PATH:

        from datetime import date

        start = date.fromisoformat(
            dataset["weeklyGoalProgress"]["weekStart"]
        )

        end = start + timedelta(days=6)

        assert query == {
            "startDate": start.isoformat(),
            "endDate": end.isoformat(),
        }

        payload = dataset["analyticsSummary"]

    else:

        raise AssertionError(
            "Unexpected weekly endpoint"
        )

    return deepcopy(payload)
