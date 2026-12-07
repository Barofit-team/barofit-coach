from copy import deepcopy
from uuid import uuid4
from unittest.mock import AsyncMock

import pytest

from app.clients.adapters.workout import (
    WorkoutAdapter,
    split_history_range,
)

from app.clients.adapters.workout_normalizer import (
    normalize_workout_history,
    normalize_workout_weekly_progress,
)

from app.clients.backend_endpoints import (
    BackendEndpoint,
)

from app.clients.exceptions import (
    BarofitResponseError,
    BarofitConnectionError,
)


WEEK = "2026-12-07"


def make_history():

    routine_id = str(uuid4())
    set_id = str(uuid4())

    return {
        "session": {
            "id": str(uuid4()),
            "routineId": routine_id,
            "routineSnapshot": {
                "id": routine_id,
                "name": "상체 루틴",
                "type": "USER",
                "exercises": [
                    {
                        "exerciseId": "pushup",
                        "name": "푸시업",
                        "sets": [
                            {"id": set_id},
                        ],
                    },
                ],
            },
            "status": "COMPLETED",
            "revision": 1,
            "startedAt":
                "2026-12-06T15:00:00Z",
            "endedAt":
                "2026-12-06T15:20:00Z",
            "activeDurationSeconds": 900,
            "restDurationSeconds": 120,
            "sets": [
                {
                    "routineSetId": set_id,
                    "actualReps": 10,
                    "actualDurationSeconds": None,
                    "feedbackCodes": ["HIP_DROP"],
                    "errorCounts": {
                        "HIP_DROP": 2,
                    },
                    "trackingAvailablePct": 95.0,
                    "completedAt":
                        "2026-12-06T15:15:00Z",
                    "feedbackText":
                        "untrusted device text",
                },
            ],
        },
        "completed": True,
    }


@pytest.fixture
def history():
    return [make_history()]


@pytest.fixture
def weekly():
    return {
        "weekStart": WEEK,
        "completedDates": [
            "2026-12-07",
            "2026-12-09",
        ],
    }


def normalize(payload):
    return normalize_workout_history(
        payload,
        WEEK,
        WEEK,
    )


def test_normalize_history(history):

    result = normalize(history)[0]

    assert result["routineName"] == "상체 루틴"
    assert result["plannedSets"] == 1
    assert result["performedSets"] == 1
    assert result["completed"] is True


def test_empty_history():

    assert normalize([]) == []


def test_korean_date_conversion(history):

    result = normalize(history)[0]

    # UTC 12월 6일은 KST 12월 7일
    assert result["workoutDate"] == WEEK


def test_completed_status_not_completion(history):

    history[0]["completed"] = False

    result = normalize(history)[0]

    assert result["status"] == "COMPLETED"
    assert result["completed"] is False


def test_abandoned_partial_session(history):

    history[0]["session"]["status"] = "ABANDONED"
    history[0]["completed"] = False

    result = normalize(history)[0]

    assert result["performedSets"] == 1
    assert result["completed"] is False


def test_abandoned_cannot_be_completed(history):

    history[0]["session"]["status"] = "ABANDONED"

    with pytest.raises(BarofitResponseError):
        normalize(history)


def test_unknown_tracking_preserved(history):

    history[0]["session"]["sets"][0][
        "trackingAvailablePct"
    ] = None

    result = normalize(history)[0]

    target = result["exercises"][0]["sets"][0]

    assert target["trackingAvailablePct"] is None


def test_tracking_not_posture_score(history):

    result = normalize(history)[0]

    target = result["exercises"][0]["sets"][0]

    assert target["trackingAvailablePct"] == 95.0
    assert "postureScore" not in target


def test_unknown_rest_preserved(history):

    history[0]["session"]["restDurationSeconds"] = None

    assert normalize(history)[0][
        "restDurationSeconds"
    ] is None


def test_error_count_unit_not_assumed(history):

    result = normalize(history)[0]
    target = result["exercises"][0]["sets"][0]

    assert target["rawErrorCounts"] == {
        "HIP_DROP": 2,
    }

    assert "repetitionErrorCounts" not in target


def test_device_feedback_removed(history):

    result = normalize(history)

    assert "untrusted device text" not in str(result)
    assert "feedbackText" not in str(result)


def test_input_not_modified(history):

    original = deepcopy(history)

    normalize(history)

    assert history == original


def test_unknown_set_rejected(history):

    history[0]["session"]["sets"][0][
        "routineSetId"
    ] = str(uuid4())

    with pytest.raises(BarofitResponseError):
        normalize(history)


def test_duplicate_set_rejected(history):

    sets = history[0]["session"]["sets"]

    sets.append(deepcopy(sets[0]))

    with pytest.raises(BarofitResponseError):
        normalize(history)


def test_duplicate_session_rejected(history):

    history.append(deepcopy(history[0]))

    with pytest.raises(BarofitResponseError):
        normalize(history)


def test_routine_mismatch_rejected(history):

    history[0]["session"]["routineId"] = str(uuid4())

    with pytest.raises(BarofitResponseError):
        normalize(history)


def test_missing_timezone_rejected(history):

    history[0]["session"]["endedAt"] = (
        "2026-12-07T00:20:00"
    )

    with pytest.raises(BarofitResponseError):
        normalize(history)


def test_end_before_start_rejected(history):

    history[0]["session"]["endedAt"] = (
        "2026-12-06T14:59:00Z"
    )

    with pytest.raises(BarofitResponseError):
        normalize(history)


def test_outside_requested_range(history):

    with pytest.raises(BarofitResponseError):

        normalize_workout_history(
            history,
            "2026-12-06",
            "2026-12-06",
        )


@pytest.mark.parametrize(
    "value",
    [-1, 101, True, "90"],
)
def test_invalid_tracking(history, value):

    history[0]["session"]["sets"][0][
        "trackingAvailablePct"
    ] = value

    with pytest.raises(BarofitResponseError):
        normalize(history)


def test_single_day_range():

    assert split_history_range(
        WEEK, WEEK
    ) == [(WEEK, WEEK)]


def test_31_day_range():

    assert split_history_range(
        "2026-12-01",
        "2026-12-31",
    ) == [
        ("2026-12-01", "2026-12-31"),
    ]


def test_32_day_range():

    assert split_history_range(
        "2026-11-30",
        "2026-12-31",
    ) == [
        ("2026-11-30", "2026-12-30"),
        ("2026-12-31", "2026-12-31"),
    ]


def test_90_day_range():

    assert split_history_range(
        "2026-09-09",
        "2026-12-07",
    ) == [
        ("2026-09-09", "2026-10-09"),
        ("2026-10-10", "2026-11-09"),
        ("2026-11-10", "2026-12-07"),
    ]


def test_91_day_range_rejected():

    with pytest.raises(ValueError):

        split_history_range(
            "2026-09-08",
            "2026-12-07",
        )


def test_reverse_range_rejected():

    with pytest.raises(ValueError):

        split_history_range(
            "2026-12-08",
            "2026-12-07",
        )


def test_weekly_progress(weekly):

    result = normalize_workout_weekly_progress(
        weekly, WEEK
    )

    assert result["completedDays"] == 2


def test_empty_weekly_progress(weekly):

    weekly["completedDates"] = []

    result = normalize_workout_weekly_progress(
        weekly, WEEK
    )

    assert result["completedDays"] == 0


def test_duplicate_weekly_date(weekly):

    weekly["completedDates"].append(WEEK)

    with pytest.raises(BarofitResponseError):

        normalize_workout_weekly_progress(
            weekly, WEEK
        )


def test_weekly_date_outside_range(weekly):

    weekly["completedDates"].append(
        "2026-12-14"
    )

    with pytest.raises(BarofitResponseError):

        normalize_workout_weekly_progress(
            weekly, WEEK
        )


def test_wrong_week_response(weekly):

    with pytest.raises(BarofitResponseError):

        normalize_workout_weekly_progress(
            weekly,
            "2026-12-14",
        )


@pytest.mark.asyncio
async def test_history_endpoint(history):

    client = AsyncMock()
    client.get.return_value = history

    result = await WorkoutAdapter(
        client
    ).get_workout_history(WEEK, WEEK)

    client.get.assert_awaited_once_with(
        BackendEndpoint.WORKOUT_HISTORY,
        query_params={
            "startDate": WEEK,
            "endDate": WEEK,
        },
    )

    assert len(result) == 1


@pytest.mark.asyncio
async def test_history_split_requests():

    client = AsyncMock()
    client.get.return_value = []

    result = await WorkoutAdapter(
        client
    ).get_workout_history(
        "2026-09-09",
        "2026-12-07",
    )

    assert result == []
    assert client.get.await_count == 3


@pytest.mark.asyncio
async def test_history_partial_failure():

    client = AsyncMock()

    client.get.side_effect = [
        [],
        BarofitConnectionError(
            "Backend unavailable"
        ),
    ]

    with pytest.raises(BarofitConnectionError):

        await WorkoutAdapter(
            client
        ).get_workout_history(
            "2026-09-09",
            "2026-12-07",
        )

    assert client.get.await_count == 2


@pytest.mark.asyncio
async def test_weekly_endpoint(weekly):

    client = AsyncMock()
    client.get.return_value = weekly

    result = await WorkoutAdapter(
        client
    ).get_weekly_progress(WEEK)

    client.get.assert_awaited_once_with(
        BackendEndpoint.WORKOUT_WEEKLY_PROGRESS,
        query_params={
            "weekStart": WEEK,
        },
    )

    assert result["completedDays"] == 2


@pytest.mark.asyncio
async def test_invalid_week_no_request():

    client = AsyncMock()

    with pytest.raises(ValueError):

        await WorkoutAdapter(
            client
        ).get_weekly_progress(
            "2026-12-08"
        )

    client.get.assert_not_awaited()
