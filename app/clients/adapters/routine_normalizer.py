from datetime import date

from pydantic import ValidationError

from app.clients.adapters import log_validation_error

from app.clients.exceptions import (
    BarofitResponseError,
)

from app.schemas.backend_routine_detail import (
    RecommendationResult,
)

from app.schemas.backend_weekly_plan import (
    WeeklyWorkoutPlan,
    WeeklyGoalProgress,
)


def validate_response(model, payload, endpoint):

    try:
        return model.model_validate(payload)

    except ValidationError as exc:
        log_validation_error(endpoint, exc)
        # 외부 응답 원문 및 개인정보 노출 방지
        raise BarofitResponseError(
            "Invalid routine backend response",
            endpoint=endpoint,
        ) from None


def normalize_routine_detail(routine):

    exercises = []

    for item in sorted(
        routine.exercises,
        key=lambda value: value.order,
    ):

        sets = []

        for target in sorted(
            item.sets,
            key=lambda value: value.order,
        ):

            sets.append({
                "order": target.order,
                "targetReps": target.targetReps,
                "targetDurationSeconds":
                    target.targetDurationSeconds,
                "weightKg": target.weightKg,
                "restSeconds": target.restSeconds,
                "timeLimitSeconds": target.timeLimitSeconds,
            })

        exercises.append({
            "exerciseId": item.exerciseId,
            "name": item.name,
            "measurementType": item.measurementType,
            "category": item.category,
            "equipment": item.equipment,
            "assessmentStatus": item.assessmentStatus,
            "order": item.order,
            "sets": sets,
        })

    # 코칭에 필요한 정보만 반환
    return {
        "id": routine.id,
        "name": routine.name,
        "type": routine.type,
        "difficulty": routine.difficulty,
        "category": routine.category,
        "exerciseCount": len(exercises),
        "totalSetCount": sum(
            len(item["sets"])
            for item in exercises
        ),
        "interExerciseRestSeconds":
            routine.interExerciseRestSeconds,
        "exercises": exercises,
    }


def normalize_recommendations(payload):

    result = validate_response(
        RecommendationResult,
        payload,
        "routine_recommendations",
    )

    return {
        "recommendations": [
            {
                "template": normalize_routine_detail(
                    item.template
                ),
                "reason": item.reason,
                "assessmentReady": item.assessmentReady,
                "estimatedKcal": item.estimatedKcal,
            }
            for item in result.recommendations
        ],
        "notice": result.notice,
    }


def verify_requested_week(
    actual,
    expected,
    endpoint,
):

    if type(expected) is date:
        expected = expected.isoformat()

    if actual != expected:
        raise BarofitResponseError(
            "Backend returned unexpected week",
            endpoint=endpoint,
        )


def normalize_weekly_plan(
    payload,
    expected_week_start,
):

    result = validate_response(
        WeeklyWorkoutPlan,
        payload,
        "weekly_plan",
    )

    verify_requested_week(
        result.weekStart,
        expected_week_start,
        "weekly_plan",
    )

    days = []

    for item in result.days:

        days.append({
            "date": item.date,
            "hasPlan": item.planId is not None,
            "routine": (
                normalize_routine_detail(item.routine)
                if item.routine is not None
                else None
            ),
            "estimatedMinutes": item.estimatedMinutes,
            "estimatedKcal": item.estimatedKcal,
        })

    return {
        "weekStart": result.weekStart,
        "plannedDays": sum(
            item["hasPlan"]
            for item in days
        ),
        "days": days,
    }


def normalize_weekly_goal_progress(
    payload,
    expected_week_start,
):

    result = validate_response(
        WeeklyGoalProgress,
        payload,
        "weekly_goal_progress",
    )

    verify_requested_week(
        result.weekStart,
        expected_week_start,
        "weekly_goal_progress",
    )

    return {
        **result.model_dump(),

        # 백엔드의 달성 횟수를 백분율로 변환
        "achievementRate": round(
            result.goalProgress
            / result.weeklyGoal
            * 100,
            2,
        ),

        "remainingDays": max(
            0,
            result.weeklyGoal
            - result.completedCount,
        ),
    }
