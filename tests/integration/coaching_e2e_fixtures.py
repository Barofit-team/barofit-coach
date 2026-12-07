from datetime import date, datetime, timedelta
from copy import deepcopy
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.unit.test_routine_detail_adapter import (
    make_recommendation,
)

from tests.unit.test_workout_adapter import (
    make_history,
)

from tests.unit.test_backend_coaching import (
    make_profile,
)


TODAY = date(2026, 12, 9)

TOMORROW_DATE = TODAY + timedelta(days=1)

WEEK_START = date(2026, 12, 7)

SEOUL = ZoneInfo("Asia/Seoul")


def make_empty_plan(week_start):

    # Backend의 7일 주간 계획 응답 구조
    return {
        "weekStart": week_start.isoformat(),
        "days": [
            {
                "date": (
                    week_start + timedelta(days=index)
                ).isoformat(),
                "planId": None,
                "routine": None,
                "steps": [],
                "estimatedMinutes": None,
                "estimatedKcal": None,
            }
            for index in range(7)
        ],
    }


def add_existing_plan(plan, planned_date, recommendation):

    routine = deepcopy(
        recommendation["template"]
    )

    day = next(
        day for day in plan["days"]
        if day["date"] == planned_date.isoformat()
    )

    day.update({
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
        "estimatedKcal": (
            recommendation["estimatedKcal"]
        ),
    })


def make_exercise_history(
    workout_date,
    exercise_id,
    exercise_name,
    routine_id,
    routine_name,
    reps=10,
):

    payload = make_history()

    session = payload["session"]

    session["routineId"] = routine_id

    snapshot = session["routineSnapshot"]

    snapshot["id"] = routine_id

    snapshot["name"] = routine_name

    exercise = snapshot["exercises"][0]

    exercise["exerciseId"] = exercise_id
    exercise["name"] = exercise_name

    started = datetime(
        workout_date.year,
        workout_date.month,
        workout_date.day,
        18,
        0,
        tzinfo=SEOUL,
    )

    ended = started + timedelta(minutes=20)

    session["startedAt"] = started.isoformat()
    session["endedAt"] = ended.isoformat()

    result = session["sets"][0]

    result["actualReps"] = reps

    result["completedAt"] = (
        started + timedelta(minutes=15)
    ).isoformat()

    # 운동별 자세 오류 의미를 임의로 생성하지 않음
    result["feedbackCodes"] = []
    result["errorCounts"] = {}

    return payload


def make_user_dataset(
    user_id,
    *,
    second_user=False,
):

    profile = make_profile()["profile"]

    recommendation = make_recommendation()

    routine = recommendation["template"]

    exercise = routine["exercises"][0]

    if second_user:

        profile["experienceLevel"] = "INTERMEDIATE"
        profile["weeklyWorkoutDays"] = 3

        routine["name"] = "하체 운동 루틴"
        routine["category"] = "LOWER_BODY"
        routine["difficulty"] = "INTERMEDIATE"

        exercise["exerciseId"] = "squat"
        exercise["name"] = "스쿼트"
        exercise["category"] = "LOWER_BODY"

        recommendation["estimatedKcal"] = 90

        workout_dates = [
            date(2026, 12, 8),
        ]

    else:

        workout_dates = [
            date(2026, 12, 7),
            date(2026, 12, 8),
        ]

    history = [
        make_exercise_history(
            workout_date=workout_date,
            exercise_id=exercise["exerciseId"],
            exercise_name=exercise["name"],
            routine_id=routine["id"],
            routine_name=routine["name"],
        )
        for workout_date in workout_dates
    ]

    return {
        "account": {
            "id": user_id,
            "role": "USER",
            "isOnboarded": True,
            "profile": profile,
        },

        "recommendations": {
            "recommendations": [
                recommendation,
            ],
            "notice": "Synthetic test recommendation",
        },

        "weeklyPlan": make_empty_plan(
            WEEK_START
        ),

        "history": history,

        "completedDates": [
            workout_date.isoformat()
            for workout_date in workout_dates
        ],
    }
