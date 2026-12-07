from copy import deepcopy
from datetime import date

from tests.integration.coaching_e2e_fixtures import (
    make_exercise_history,
)


PRIVATE_FEEDBACK = "PRIVATE_DEVICE_FEEDBACK"


def make_posture_item(
    exercise_id,
    *,
    item_id="hip_alignment",
    engine_version="pose-2.0",
    basis="repetition",
    compliant=8,
    warning=2,
    unknown=0,
):

    evaluated = compliant + warning

    # 평가 단위와 유효 평가 범위 유지
    return {
        "exercise": exercise_id,
        "itemId": item_id,
        "engineVersion": engine_version,
        "aggregationBasis": basis,
        "unit": (
            "repetitions"
            if basis == "repetition"
            else "seconds"
        ),
        "compliant": compliant,
        "warning": warning,
        "unknown": unknown,
        "notApplicable": 0,
        "evaluated": evaluated,
        "compliancePct": (
            100 * compliant / evaluated
            if evaluated > 0
            else None
        ),
    }


def make_posture_report(
    history,
    score,
    items=None,
):

    session = history["session"]

    snapshot = session["routineSnapshot"]

    exercise = snapshot["exercises"][0]

    result = session["sets"][0]

    session_id = session["id"]

    actual_reps = result["actualReps"] or 0

    actual_duration = (
        result["actualDurationSeconds"] or 0
    )

    # 운동 기록과 리포트 식별자 연결
    return {
        "sessionId": session_id,
        "routineId": session["routineId"],
        "routineName": snapshot["name"],
        "status": session["status"],
        "plannedSets": 1,
        "completedSets": 1,
        "totalReps": actual_reps,
        "activeDurationSeconds": 900,
        "elapsedSeconds": 1200,
        "restSeconds": 120,
        "exercises": [
            {
                "exerciseId": exercise["exerciseId"],
                "name": exercise["name"],
                "plannedSets": 1,
                "completedSets": 1,
                "actualReps": actual_reps,
                "actualDurationSeconds": actual_duration,
                "postureScore": score,
                "deviceFeedback": [
                    PRIVATE_FEEDBACK,
                ],
            }
        ],
        "routineScore": score,
        "scoredExercises": (
            0 if score is None else 1
        ),
        "plannedExercises": 1,
        "postureSummary": {
            "sessionId": session_id,
            "setCount": 1,
            "totalReps": actual_reps,
            "totalHoldSeconds": actual_duration,
            "totalObservedSeconds": actual_duration,
            "postureItems": deepcopy(
                items or []
            ),
        },
    }


def build_posture_dataset(
    dataset,
    *,
    second_user=False,
):

    routine = dataset["recommendations"][
        "recommendations"
    ][0]["template"]

    if second_user:

        specifications = [
            (
                date(2026, 12, 8),
                "squat",
                "스쿼트",
                93.0,
            ),
        ]

    else:

        specifications = [
            (
                date(2026, 12, 6),
                "squat",
                "스쿼트",
                88.0,
            ),
            (
                date(2026, 12, 7),
                "pushup",
                "푸시업",
                65.0,
            ),
            (
                date(2026, 12, 8),
                "pushup",
                "푸시업",
                72.0,
            ),
        ]

    history = []
    reports = {}

    for workout_date, exercise_id, name, score in (
        specifications
    ):

        entry = make_exercise_history(
            workout_date=workout_date,
            exercise_id=exercise_id,
            exercise_name=name,
            routine_id=routine["id"],
            routine_name=routine["name"],
        )

        items = [
            make_posture_item(
                exercise_id,
                item_id=(
                    "hip_alignment"
                    if exercise_id == "pushup"
                    else "test_squat_item"
                ),
                compliant=(
                    6 if score == 65.0 else 8
                ),
                warning=(
                    4 if score == 65.0 else 2
                ),
            )
        ]

        report = make_posture_report(
            entry,
            score,
            items,
        )

        history.append(entry)

        reports[report["sessionId"]] = report

    dataset["history"] = history

    dataset["postureReports"] = reports

    return dataset


def get_report_by_date(dataset, workout_date):

    for item in dataset["history"]:

        session = item["session"]

        if session["endedAt"][:10] == workout_date:

            return dataset["postureReports"][
                session["id"]
            ]

    raise AssertionError(
        "Missing test report"
    )


def set_report_score(report, score):

    # 운동 점수와 루틴 점수의 정합성 유지
    report["exercises"][0][
        "postureScore"
    ] = score

    report["routineScore"] = score

    report["scoredExercises"] = (
        0 if score is None else 1
    )


def resolve_report_response(dataset, path):

    prefix = "/api/v1/reports/sessions/"
    suffix = "/result"

    assert path.startswith(prefix)
    assert path.endswith(suffix)

    session_id = path[
        len(prefix):-len(suffix)
    ]

    reports = dataset["postureReports"]

    # 현재 사용자에게 속한 리포트만 반환
    report = reports.get(session_id)

    if report is None:
        return 404, {
            "message": "Report unavailable",
        }

    return 200, deepcopy(report)
