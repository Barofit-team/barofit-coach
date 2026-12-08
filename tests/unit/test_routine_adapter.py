from copy import deepcopy
from unittest.mock import AsyncMock

import pytest

from app.clients.adapters.routine import (
    RoutineAdapter,
    normalize_exercise_catalog,
    MAX_CATALOG_ITEMS,
)

from app.clients.backend_endpoints import (
    BackendEndpoint,
)

from app.clients.exceptions import (
    BarofitResponseError,
    BarofitConnectionError,
)


@pytest.fixture
def exercise():

    return {
        "id": "push_up",
        "name": "푸시업",
        "measurementType": "REPS",
        "description": "테스트 운동 설명",
        "category": "UPPER_BODY",
        "equipment": "NONE",
        "assessmentStatus": "READY",
    }


def test_valid_catalog(exercise):

    result = normalize_exercise_catalog(
        [exercise]
    )

    assert len(result) == 1
    assert result[0]["id"] == "push_up"
    assert result[0]["name"] == "푸시업"


def test_empty_catalog():

    assert normalize_exercise_catalog([]) == []


def test_string_exercise_id_allowed(exercise):

    exercise["id"] = "bodyweight-squat"

    result = normalize_exercise_catalog(
        [exercise]
    )

    assert result[0]["id"] == "bodyweight-squat"


def test_assessment_status_preserved(exercise):

    exercise["assessmentStatus"] = (
        "PLANNED"
    )

    result = normalize_exercise_catalog(
        [exercise]
    )

    assert result[0]["assessmentStatus"] == (
        "PLANNED"
    )


def test_measurement_type_preserved(exercise):

    exercise["measurementType"] = (
        "DURATION"
    )

    result = normalize_exercise_catalog(
        [exercise]
    )

    assert result[0]["measurementType"] == (
        "DURATION"
    )


def test_duplicate_exercise_id_rejected(exercise):

    with pytest.raises(BarofitResponseError):

        normalize_exercise_catalog(
            [exercise, deepcopy(exercise)]
        )


def test_catalog_order_preserved(exercise):

    second = {
        **exercise,
        "id": "squat",
        "name": "스쿼트",
    }

    result = normalize_exercise_catalog(
        [exercise, second]
    )

    assert [
        item["id"] for item in result
    ] == [
        "push_up",
        "squat",
    ]


@pytest.mark.parametrize(
    "payload",
    [None, {}, "invalid"],
)
def test_invalid_catalog_structure(payload):

    with pytest.raises(BarofitResponseError):

        normalize_exercise_catalog(payload)


@pytest.mark.parametrize(
    "field",
    [
        "id",
        "name",
        "measurementType",
        "description",
        "category",
        "equipment",
        "assessmentStatus",
    ],
)
def test_missing_required_field(exercise, field):

    del exercise[field]

    with pytest.raises(BarofitResponseError):

        normalize_exercise_catalog(
            [exercise]
        )


@pytest.mark.parametrize(
    "value",
    ["", "   ", "push\nup", None, 123],
)
def test_invalid_exercise_id(exercise, value):

    exercise["id"] = value

    with pytest.raises(BarofitResponseError):

        normalize_exercise_catalog(
            [exercise]
        )


def test_unknown_fields_removed(exercise):

    exercise["accessToken"] = "test-secret"
    exercise["description"] = "untrusted text"

    result = normalize_exercise_catalog(
        [exercise]
    )

    assert "accessToken" not in result[0]
    assert "description" not in result[0]
    assert "test-secret" not in str(result)


def test_input_not_modified(exercise):

    original = deepcopy(exercise)

    normalize_exercise_catalog(
        [exercise]
    )

    assert exercise == original


def test_catalog_size_limit(exercise):

    with pytest.raises(
        BarofitResponseError,
        match="too large",
    ):

        normalize_exercise_catalog(
            [exercise] * (MAX_CATALOG_ITEMS + 1)
        )


@pytest.mark.asyncio
async def test_routine_adapter_endpoint(exercise):

    client = AsyncMock()

    client.get.return_value = [exercise]

    adapter = RoutineAdapter(client)

    result = await adapter.get_exercise_catalog()

    client.get.assert_awaited_once_with(
        BackendEndpoint.EXERCISE_CATALOG
    )

    assert result[0]["id"] == "push_up"


@pytest.mark.asyncio
async def test_routine_failure_no_mock_fallback():

    client = AsyncMock()

    client.get.side_effect = BarofitConnectionError(
        "Backend unavailable"
    )

    adapter = RoutineAdapter(client)

    with pytest.raises(BarofitConnectionError):

        await adapter.get_exercise_catalog()
