from datetime import date, datetime
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from app.clients.adapters import log_validation_error

from app.clients.exceptions import (
    BarofitResponseError,
)

from app.schemas.backend_workout import (
    WorkoutHistoryItem,
    WorkoutWeeklyProgress,
)


SEOUL = ZoneInfo("Asia/Seoul")

MAX_HISTORY_ITEMS = 1000


def parse_date(value):

    if type(value) is date:
        return value

    if not isinstance(value, str):
        raise ValueError(
            "Invalid date parameter"
        )

    parsed = date.fromisoformat(value)

    if parsed.isoformat() != value:
        raise ValueError(
            "Invalid ISO date"
        )

    return parsed


def validate_history_range(
    start_date,
    end_date,
    max_days=90,
):

    start = parse_date(start_date)
    end = parse_date(end_date)

    if start > end:
        raise ValueError(
            "Invalid workout date range"
        )

    if (end - start).days + 1 > max_days:
        raise ValueError(
            "Workout date range too large"
        )

    return start, end


def parse_timestamp(value):

    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )


def normalize_history_item(item):

    session = item.session

    results = {
        result.routineSetId: result
        for result in session.sets
    }

    exercises = []

    for exercise in session.routineSnapshot.exercises:

        performed = []

        for target in exercise.sets:

            result = results.get(target.id)

            if result is None:
                continue

            # 단위가 확인되지 않은 errorCounts는
            # 일반적인 반복 오류로 해석하지 않음
            performed.append({
                "actualReps": result.actualReps,
                "actualDurationSeconds":
                    result.actualDurationSeconds,
                "feedbackCodes": result.feedbackCodes,
                "rawErrorCounts": result.errorCounts,
                "trackingAvailablePct":
                    result.trackingAvailablePct,
            })

        performed_count = sum(
            (value["actualReps"] or 0) > 0
            or (value["actualDurationSeconds"] or 0) > 0
            for value in performed
        )

        exercises.append({
            "exerciseId": exercise.exerciseId,
            "name": exercise.name,
            "plannedSets": len(exercise.sets),
            "performedSets": performed_count,
            "sets": performed,
        })

    workout_date = (
        parse_timestamp(session.endedAt)
        .astimezone(SEOUL)
        .date()
        .isoformat()
    )

    return {
        "sessionId": session.id,
        "routineId": session.routineId,
        "routineName": session.routineSnapshot.name,
        "status": session.status,
        "completed": item.completed,
        "workoutDate": workout_date,
        "startedAt": session.startedAt,
        "endedAt": session.endedAt,
        "activeDurationSeconds":
            session.activeDurationSeconds,
        "restDurationSeconds":
            session.restDurationSeconds,
        "plannedSets": sum(
            value["plannedSets"]
            for value in exercises
        ),
        "performedSets": sum(
            value["performedSets"]
            for value in exercises
        ),
        "exercises": exercises,
    }


def normalize_workout_history(
    payload,
    start_date,
    end_date,
):

    start, end = validate_history_range(
        start_date,
        end_date,
    )

    if (
        not isinstance(payload, list)
        or len(payload) > MAX_HISTORY_ITEMS
    ):
        raise BarofitResponseError(
            "Invalid workout history size or structure",
            endpoint="workout_history",
        )

    normalized = []
    seen = set()

    for raw in payload:

        try:
            item = WorkoutHistoryItem.model_validate(
                raw
            )

        except ValidationError as exc:
            log_validation_error("workout_history", exc)
            raise BarofitResponseError(
                "Invalid workout history response",
                endpoint="workout_history",
            ) from None

        result = normalize_history_item(item)

        workout_date = parse_date(
            result["workoutDate"]
        )

        if not start <= workout_date <= end:
            raise BarofitResponseError(
                "Workout outside requested date range",
                endpoint="workout_history",
            )

        sid = result["sessionId"]

        if sid in seen:
            raise BarofitResponseError(
                "Duplicate workout session",
                endpoint="workout_history",
            )

        seen.add(sid)
        normalized.append(result)

    return sorted(
        normalized,
        key=lambda value: (
            parse_timestamp(value["endedAt"]),
            value["sessionId"],
        ),
        reverse=True,
    )


def normalize_workout_weekly_progress(
    payload,
    expected_week_start,
):

    try:
        result = (
            WorkoutWeeklyProgress.model_validate(
                payload
            )
        )

    except ValidationError as exc:
        log_validation_error("workout_weekly_progress", exc)
        raise BarofitResponseError(
            "Invalid workout weekly progress",
            endpoint="workout_weekly_progress",
        ) from None

    expected = parse_date(
        expected_week_start
    ).isoformat()

    if result.weekStart != expected:
        raise BarofitResponseError(
            "Backend returned unexpected week",
            endpoint="workout_weekly_progress",
        )

    return {
        "weekStart": result.weekStart,
        "completedDates": sorted(
            result.completedDates
        ),
        "completedDays": len(
            result.completedDates
        ),
    }
