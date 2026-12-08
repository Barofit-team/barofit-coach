from copy import deepcopy

import pytest

from app.services.backend_coaching.data_projection import (
    project_coaching_data,
)


def test_profile_projection():

    payload = {
        "id": "private-user",
        "isOnboarded": True,
        "profile": {
            "goal": "STRENGTH",
            "weeklyWorkoutDays": 4,
            "experienceLevel": "BEGINNER",
            "email": "private@example.test",
        },
    }

    result = project_coaching_data(payload)

    assert result["profile"]["goal"] == "STRENGTH"

    assert "id" not in result

    assert "email" not in result["profile"]


@pytest.mark.parametrize(
    "field",
    [
        "accessToken",
        "refreshToken",
        "Authorization",
        "userId",
        "sessionId",
        "routineId",
        "password",
        "apiKey",
        "rawResult",
        "rawErrorCounts",
        "feedbackText",
        "reason",
        "notice",
        "name",
    ],
)
def test_sensitive_field_removed(field):

    result = project_coaching_data({
        "profile": {
            field: "private-value",
            "goal": "STRENGTH",
        }
    })

    assert field not in result["profile"]

    assert "private-value" not in str(result)


def test_nullable_score_preserved():

    result = project_coaching_data({
        "exercises": [
            {"postureScore": None},
            {"postureScore": 0.0},
        ],
    })

    assert result["exercises"][0]["postureScore"] is None

    assert result["exercises"][1]["postureScore"] == 0.0


def test_units_preserved():

    result = project_coaching_data({
        "postureItems": [
            {
                "aggregationBasis": "time",
                "unit": "seconds",
                "warning": 6,
                "compliant": 24,
            },
            {
                "aggregationBasis": "repetition",
                "unit": "repetitions",
                "warning": 2,
                "compliant": 8,
            },
        ],
    })

    assert result["postureItems"][0]["unit"] == "seconds"

    assert result["postureItems"][1]["unit"] == "repetitions"


def test_analytics_source_preserved():

    result = project_coaching_data({
        "analytics": {
            "source": "analytics",
            "sessionCount": 0,
            "aggregationMayBeDelayed": True,
        }
    })

    assert result["analytics"]["sessionCount"] == 0

    assert result["analytics"]["aggregationMayBeDelayed"] is True


def test_projection_does_not_modify_input():

    payload = {
        "profile": {
            "goal": "STRENGTH",
            "userId": "private-user",
        }
    }

    original = deepcopy(payload)

    project_coaching_data(payload)

    assert payload == original


@pytest.mark.parametrize(
    "value",
    [float("nan"), float("inf"), float("-inf")],
)
def test_non_finite_values_rejected(value):

    with pytest.raises(ValueError):

        project_coaching_data({
            "postureScore": value
        })


def test_excessive_depth_rejected():

    value = None

    for _ in range(30):

        value = {"profile": value}

    with pytest.raises(ValueError):

        project_coaching_data(value)


def test_excessive_nodes_rejected():

    with pytest.raises(ValueError):

        project_coaching_data({
            "exercises": [0] * 20001
        })


def test_excessive_string_rejected():

    with pytest.raises(ValueError):

        project_coaching_data({
            "goal": "a" * 2001
        })


def test_unsupported_type_rejected():

    with pytest.raises(ValueError):

        project_coaching_data({
            "goal": object()
        })
