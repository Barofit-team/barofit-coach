import json

from pydantic import ValidationError

from app.clients.adapters import log_validation_error

from app.clients.exceptions import BarofitResponseError

from app.schemas.backend_report import (
    WorkoutReportResult,
    GeneratedReport,
    SessionPostureSummary,
    ScoreHistoryEntry,
    RecentScoreTrend,
)

from app.schemas.backend_pose import (
    StoredPoseSet,
    PoseSetPayload,
    PoseSetItem,
)

from app.clients.adapters.workout_normalizer import (
    parse_timestamp,
)


MAX_REPORT_SETS = 1000


def validate_response(model, payload, endpoint):

    try:
        return model.model_validate(payload)

    except ValidationError as exc:
        log_validation_error(endpoint, exc)
        raise BarofitResponseError(
            "Invalid report response",
            endpoint=endpoint,
        ) from None


def require_session(actual, expected, endpoint):

    if actual != expected:
        raise BarofitResponseError(
            "Unexpected report session",
            endpoint=endpoint,
        )


def normalize_session_result(payload, session_id):

    result = validate_response(
        WorkoutReportResult,
        payload,
        "report_result",
    )

    require_session(
        result.sessionId,
        session_id,
        "report_result",
    )

    data = result.model_dump()

    # 평가된 운동의 범위 명시
    data["scoreCoverage"] = (
        result.scoredExercises
        / result.plannedExercises
        if result.plannedExercises > 0
        else None
    )

    return data


def normalize_generated_report(payload, session_id):

    result = validate_response(
        GeneratedReport,
        payload,
        "report_generated",
    )

    require_session(
        result.sessionId,
        session_id,
        "report_generated",
    )

    data = result.model_dump()

    for exercise in data["exercises"]:

        # 기존 오류 집계는 반복 오류로 단정하지 않음
        exercise["rawErrorCounts"] = exercise.pop(
            "errorCounts"
        )

    data["calorieIsEstimate"] = (
        result.estimatedKcal is not None
    )

    return data


def normalize_session_summary(payload, session_id):

    result = validate_response(
        SessionPostureSummary,
        payload,
        "report_summary",
    )

    require_session(
        result.sessionId,
        session_id,
        "report_summary",
    )

    return result.model_dump()


def strict_json_pairs(pairs):

    result = {}

    for key, value in pairs:

        if key in result:
            raise ValueError("Duplicate JSON key")

        result[key] = value

    return result


def reject_json_constant(value):

    raise ValueError("Invalid JSON numeric constant")


def normalize_pose_set(raw):

    stored = validate_response(
        StoredPoseSet,
        raw,
        "report_sets",
    )

    try:

        decoded = json.loads(
            stored.rawResult,
            object_pairs_hook=strict_json_pairs,
            parse_constant=reject_json_constant,
        )

    except (
        ValueError,
        TypeError,
        RecursionError,
    ):

        raise BarofitResponseError(
            "Invalid stored Pose JSON",
            endpoint="report_sets",
        ) from None

    payload = validate_response(
        PoseSetPayload,
        decoded,
        "report_sets",
    )

    if (
        stored.exercise != payload.exercise
        or stored.engineVersion != payload.engineVersion
    ):
        raise BarofitResponseError(
            "Stored Pose contract mismatch",
            endpoint="report_sets",
        )

    items = []

    for item_id, item in payload.summary.items.items():

        if "itemId" in item:
            raise BarofitResponseError(
                "Unexpected Pose item identifier",
                endpoint="report_sets",
            )

        validated = validate_response(
            PoseSetItem,
            {
                **item,
                "itemId": item_id,
            },
            "report_sets",
        )

        items.append(validated.model_dump())

    # 원본 JSON 및 자유 텍스트는 반환하지 않음
    return {
        "setId": stored.setId,
        "exercise": stored.exercise,
        "engineVersion": stored.engineVersion,
        "schemaVersion": payload.schemaVersion,
        "count": payload.summary.count,
        "holdSeconds": payload.summary.holdSeconds,
        "observedSeconds":
            payload.summary.observedSeconds,
        "gapSeconds": payload.summary.gapSeconds,
        "postureItems": items,
    }


def normalize_session_sets(payload):

    if (
        not isinstance(payload, list)
        or len(payload) > MAX_REPORT_SETS
    ):
        raise BarofitResponseError(
            "Invalid report set collection",
            endpoint="report_sets",
        )

    results = []
    seen = set()

    for raw in payload:

        item = normalize_pose_set(raw)

        if item["setId"] in seen:
            raise BarofitResponseError(
                "Duplicate report set",
                endpoint="report_sets",
            )

        seen.add(item["setId"])
        results.append(item)

    return results


def normalize_score_entries(
    payload,
    limit,
    endpoint,
    timestamp_basis,
):

    if (
        not isinstance(payload, list)
        or len(payload) > limit
    ):
        raise BarofitResponseError(
            "Invalid score history size",
            endpoint=endpoint,
        )

    entries = []

    for raw in payload:

        item = validate_response(
            ScoreHistoryEntry,
            raw,
            endpoint,
        )

        entries.append(item.model_dump())

    entries.sort(
        key=lambda item: parse_timestamp(
            item["completedAt"]
        ),
        reverse=True,
    )

    # 최근 리포트 생성 시각과 운동 종료 시각 구분
    if timestamp_basis == "report_created_at":

        for item in entries:

            item["reportCreatedAt"] = item.pop(
                "completedAt"
            )

    return entries


def normalize_recent_scores(payload, limit):

    result = validate_response(
        RecentScoreTrend,
        payload,
        "report_recent_scores",
    )

    scores = normalize_score_entries(
        [
            item.model_dump()
            for item in result.recentScores
        ],
        limit,
        "report_recent_scores",
        "report_created_at",
    )

    return {
        "weeklyWorkoutCount":
            result.weeklyWorkoutCount,

        "weeklyWorkoutCountBasis":
            "ended_sessions_with_performed_sets",

        "scoreTimestampBasis":
            "report_created_at",

        "recentScores": scores,
    }


def normalize_exercise_scores(payload, exercise_id, limit):

    return {
        "exerciseId": exercise_id,
        "scoreTimestampBasis":
            "workout_completed_at",

        "scores": normalize_score_entries(
            payload,
            limit,
            "report_exercise_scores",
            "workout_completed_at",
        ),
    }
