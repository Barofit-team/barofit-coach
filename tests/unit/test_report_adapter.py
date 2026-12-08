from copy import deepcopy
from uuid import uuid4
from unittest.mock import AsyncMock
import json

import pytest

from app.clients.adapters.report import ReportAdapter

from app.clients.adapters.report_normalizer import (
    normalize_session_result,
    normalize_generated_report,
    normalize_session_summary,
    normalize_session_sets,
    normalize_recent_scores,
    normalize_exercise_scores,
)

from app.clients.backend_endpoints import BackendEndpoint

from app.clients.exceptions import (
    BarofitResponseError,
    BarofitNotFoundError,
)


SESSION_ID = str(uuid4())


def posture_item():

    return {
        "itemId": "hip_alignment",
        "aggregationBasis": "repetition",
        "unit": "repetitions",
        "compliant": 8,
        "warning": 2,
        "compliancePct": 80.0,
    }


@pytest.fixture
def summary():

    return {
        "sessionId": SESSION_ID,
        "setCount": 1,
        "totalReps": 10,
        "totalHoldSeconds": 0,
        "totalObservedSeconds": 0,
        "postureItems": [
            {
                **posture_item(),
                "exercise": "pushup",
                "engineVersion": "pose-2.0",
                "unknown": 1,
                "notApplicable": 0,
                "evaluated": 10,
            }
        ],
    }


@pytest.fixture
def report(summary):

    return {
        "sessionId": SESSION_ID,
        "routineId": str(uuid4()),
        "routineName": "상체 루틴",
        "status": "COMPLETED",
        "plannedSets": 1,
        "completedSets": 1,
        "totalReps": 10,
        "activeDurationSeconds": 60,
        "elapsedSeconds": 90,
        "restSeconds": 30,
        "exercises": [
            {
                "exerciseId": "pushup",
                "name": "푸시업",
                "plannedSets": 1,
                "completedSets": 1,
                "actualReps": 10,
                "actualDurationSeconds": 0,
                "postureScore": 80.0,
                "deviceFeedback": ["untrusted text"],
            }
        ],
        "routineScore": 80.0,
        "scoredExercises": 1,
        "plannedExercises": 1,
        "postureSummary": summary,
    }


@pytest.fixture
def generated():

    return {
        "sessionId": SESSION_ID,
        "routineName": "상체 루틴",
        "sessionStatus": "COMPLETED",
        "performedSets": 1,
        "plannedSets": 1,
        "restSeconds": None,
        "activeDurationSeconds": 60,
        "elapsedSeconds": 90,
        "routineScore": 80.0,
        "generationMethod": "TEMPLATE_V1",
        "estimatedKcal": 5,
        "overallFeedback": "untrusted feedback",
        "exercises": [
            {
                "routineExerciseId": str(uuid4()),
                "exerciseId": "pushup",
                "name": "푸시업",
                "performedSets": 1,
                "actualReps": 10,
                "actualDurationSeconds": 0,
                "postureScore": 80.0,
                "errorCounts": {"HIP_DROP": 2},
                "postureItems": [posture_item()],
                "improvements": "untrusted feedback",
            }
        ],
    }


@pytest.fixture
def pose():

    item = posture_item()
    item.pop("itemId")

    item.update({
        "unknown": 1,
        "notApplicable": 0,
        "evaluated": 10,
    })

    raw = {
        "schemaVersion": "2.0",
        "type": "set.completed",
        "exercise": "pushup",
        "engineVersion": "pose-2.0",
        "timestampMs": 10000,
        "summary": {
            "schemaVersion": "2.0",
            "exercise": "pushup",
            "engineVersion": "pose-2.0",
            "count": 10,
            "items": {
                "hip_alignment": item,
            },
            "details": {
                "text": "untrusted instruction",
            },
        },
    }

    return {
        "setId": str(uuid4()),
        "exercise": "pushup",
        "engineVersion": "pose-2.0",
        "rawResult": json.dumps(raw),
    }


@pytest.fixture
def recent():

    return {
        "weeklyWorkoutCount": 3,
        "recentScores": [
            {
                "sessionId": SESSION_ID,
                "score": 80.0,
                "completedAt": "2026-12-07T01:00:00Z",
            }
        ],
    }


def test_report_score(report):

    result = normalize_session_result(
        report, SESSION_ID
    )

    assert result["routineScore"] == 80.0
    assert result["scoreCoverage"] == 1.0


@pytest.mark.parametrize("value", [None, 0.0])
def test_null_and_zero_score(report, value):

    report["routineScore"] = value
    report["exercises"][0]["postureScore"] = value

    if value is None:
        report["scoredExercises"] = 0

    result = normalize_session_result(
        report, SESSION_ID
    )

    assert result["routineScore"] == value


def test_missing_score_coverage(report):

    report["scoredExercises"] = 0
    report["exercises"][0]["postureScore"] = None

    with pytest.raises(BarofitResponseError):
        normalize_session_result(report, SESSION_ID)


def test_wrong_session(report):

    with pytest.raises(BarofitResponseError):
        normalize_session_result(
            report, str(uuid4())
        )


def test_device_feedback_removed(report):

    result = normalize_session_result(
        report, SESSION_ID
    )

    assert "untrusted text" not in str(result)


@pytest.mark.parametrize(
    "value",
    [-1, 101, True, "80"],
)
def test_invalid_score(report, value):

    report["routineScore"] = value

    with pytest.raises(BarofitResponseError):
        normalize_session_result(report, SESSION_ID)


def test_summary(summary):

    result = normalize_session_summary(
        summary, SESSION_ID
    )

    item = result["postureItems"][0]

    assert item["evaluated"] == 10
    assert item["unknown"] == 1


def test_summary_wrong_session(summary):

    with pytest.raises(BarofitResponseError):
        normalize_session_summary(
            summary, str(uuid4())
        )


def test_summary_evaluated_mismatch(summary):

    summary["postureItems"][0]["evaluated"] = 11

    with pytest.raises(BarofitResponseError):
        normalize_session_summary(summary, SESSION_ID)


def test_summary_percentage_mismatch(summary):

    summary["postureItems"][0]["compliancePct"] = 70

    with pytest.raises(BarofitResponseError):
        normalize_session_summary(summary, SESSION_ID)


def test_time_based_summary(summary):

    item = summary["postureItems"][0]

    item.update({
        "aggregationBasis": "time",
        "unit": "seconds",
        "compliant": 24,
        "warning": 6,
        "evaluated": 30,
    })

    result = normalize_session_summary(
        summary, SESSION_ID
    )

    assert result["postureItems"][0]["unit"] == "seconds"


def test_unit_mismatch(summary):

    summary["postureItems"][0]["unit"] = "seconds"

    with pytest.raises(BarofitResponseError):
        normalize_session_summary(summary, SESSION_ID)


def test_unknown_only_is_not_zero_score(summary):

    item = summary["postureItems"][0]

    item.update({
        "compliant": 0,
        "warning": 0,
        "evaluated": 0,
        "unknown": 10,
        "compliancePct": None,
    })

    result = normalize_session_summary(
        summary, SESSION_ID
    )

    assert result["postureItems"][0]["compliancePct"] is None


def test_generated_report(generated):

    result = normalize_generated_report(
        generated, SESSION_ID
    )

    assert result["routineScore"] == 80
    assert result["calorieIsEstimate"] is True


def test_generated_error_unit_preserved(generated):

    result = normalize_generated_report(
        generated, SESSION_ID
    )

    exercise = result["exercises"][0]

    assert exercise["rawErrorCounts"] == {
        "HIP_DROP": 2,
    }

    assert "repetitionErrorCounts" not in exercise


def test_generated_text_removed(generated):

    result = normalize_generated_report(
        generated, SESSION_ID
    )

    assert "untrusted feedback" not in str(result)


def test_generated_unknown_calories(generated):

    generated["estimatedKcal"] = None

    result = normalize_generated_report(
        generated, SESSION_ID
    )

    assert result["estimatedKcal"] is None


def test_generated_wrong_session(generated):

    with pytest.raises(BarofitResponseError):
        normalize_generated_report(
            generated, str(uuid4())
        )


def test_pose_normalization(pose):

    result = normalize_session_sets([pose])[0]

    assert result["count"] == 10

    assert result["postureItems"][0]["warning"] == 2

    assert "rawResult" not in result

    assert "untrusted instruction" not in str(result)


def test_empty_pose_sets():

    assert normalize_session_sets([]) == []


def test_duplicate_pose_sets(pose):

    with pytest.raises(BarofitResponseError):
        normalize_session_sets([
            pose, deepcopy(pose)
        ])


@pytest.mark.parametrize(
    "raw",
    [
        "{invalid",
        '{"a":1,"a":2}',
        '{"a":NaN}',
        "null",
    ],
)
def test_invalid_pose_json(pose, raw):

    pose["rawResult"] = raw

    with pytest.raises(BarofitResponseError):
        normalize_session_sets([pose])


def test_pose_contract_mismatch(pose):

    pose["exercise"] = "squat"

    with pytest.raises(BarofitResponseError):
        normalize_session_sets([pose])


def test_pose_engine_mismatch(pose):

    pose["engineVersion"] = "different-engine"

    with pytest.raises(BarofitResponseError):
        normalize_session_sets([pose])


def test_pose_evaluated_mismatch(pose):

    raw = json.loads(pose["rawResult"])

    raw["summary"]["items"][
        "hip_alignment"
    ]["evaluated"] = 11

    pose["rawResult"] = json.dumps(raw)

    with pytest.raises(BarofitResponseError):
        normalize_session_sets([pose])


def test_recent_scores_timestamp(recent):

    result = normalize_recent_scores(recent, 5)

    assert result["weeklyWorkoutCount"] == 3

    assert result["scoreTimestampBasis"] == (
        "report_created_at"
    )

    item = result["recentScores"][0]

    assert "reportCreatedAt" in item
    assert "completedAt" not in item


def test_exercise_score_timestamp(recent):

    result = normalize_exercise_scores(
        recent["recentScores"], "pushup", 3
    )

    assert result["scoreTimestampBasis"] == (
        "workout_completed_at"
    )

    assert "completedAt" in result["scores"][0]


def test_score_history_limit(recent):

    with pytest.raises(BarofitResponseError):

        normalize_exercise_scores(
            recent["recentScores"] * 4,
            "pushup",
            3,
        )


@pytest.mark.asyncio
async def test_result_endpoint(report):

    client = AsyncMock()
    client.get.return_value = report

    await ReportAdapter(client).get_session_result(
        SESSION_ID
    )

    client.get.assert_awaited_once_with(
        BackendEndpoint.REPORT_RESULT,
        path_params={"sessionId": SESSION_ID},
    )


@pytest.mark.asyncio
async def test_generated_endpoint(generated):

    client = AsyncMock()
    client.get.return_value = generated

    await ReportAdapter(client).get_generated_report(
        SESSION_ID
    )

    client.get.assert_awaited_once_with(
        BackendEndpoint.REPORT_GENERATED,
        path_params={"sessionId": SESSION_ID},
    )


@pytest.mark.asyncio
async def test_summary_endpoint(summary):

    client = AsyncMock()
    client.get.return_value = summary

    await ReportAdapter(client).get_session_summary(
        SESSION_ID
    )

    client.get.assert_awaited_once_with(
        BackendEndpoint.REPORT_SUMMARY,
        path_params={"sessionId": SESSION_ID},
    )


@pytest.mark.asyncio
async def test_sets_endpoint(pose):

    client = AsyncMock()
    client.get.return_value = [pose]

    await ReportAdapter(client).get_session_sets(
        SESSION_ID
    )

    client.get.assert_awaited_once_with(
        BackendEndpoint.REPORT_SETS,
        path_params={"sessionId": SESSION_ID},
    )


@pytest.mark.asyncio
async def test_recent_endpoint(recent):

    client = AsyncMock()
    client.get.return_value = recent

    await ReportAdapter(client).get_recent_scores()

    client.get.assert_awaited_once_with(
        BackendEndpoint.REPORT_RECENT_SCORES,
        query_params={"limit": 5},
    )


@pytest.mark.asyncio
async def test_exercise_endpoint(recent):

    client = AsyncMock()
    client.get.return_value = recent["recentScores"]

    await ReportAdapter(client).get_exercise_scores(
        "pushup"
    )

    client.get.assert_awaited_once_with(
        BackendEndpoint.REPORT_EXERCISE_SCORES,
        path_params={"exerciseId": "pushup"},
        query_params={"limit": 3},
    )


@pytest.mark.asyncio
async def test_generated_not_found_no_fallback():

    client = AsyncMock()

    client.get.side_effect = BarofitNotFoundError(
        "Report not found"
    )

    with pytest.raises(BarofitNotFoundError):

        await ReportAdapter(
            client
        ).get_generated_report(SESSION_ID)
