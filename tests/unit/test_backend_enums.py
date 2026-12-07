from typing import get_args

import pytest

from pydantic import TypeAdapter, ValidationError

from app.schemas import backend_enums as enums


CONTRACTS = [
    (
        enums.ExerciseGoal,
        [
            "WEIGHT_LOSS", "STRENGTH", "ENDURANCE",
            "POSTURE", "HABIT",
        ],
    ),
    (
        enums.ExperienceLevel,
        ["NOVICE", "BEGINNER", "INTERMEDIATE", "ADVANCED"],
    ),
    (
        enums.DiscomfortArea,
        ["NECK_SHOULDER", "ARM_WRIST", "BACK", "LEG_ANKLE"],
    ),
    (
        enums.CoachingStyle,
        ["FRIENDLY", "CALM", "SPARTA", "ANALYTICAL"],
    ),
    (
        enums.AssessmentStatus,
        ["READY", "IN_PROGRESS", "PLANNED"],
    ),
    (
        enums.Difficulty,
        ["BEGINNER", "INTERMEDIATE", "ADVANCED"],
    ),
    (
        enums.Equipment,
        ["NONE", "SUPPORT", "BAR", "WALL"],
    ),
    (
        enums.MeasurementType,
        ["REPS", "DURATION"],
    ),
    (
        enums.RoutineCategory,
        [
            "FULL_BODY", "LOWER_BODY", "UPPER_BODY",
            "BACK", "CORE", "CARDIO",
        ],
    ),
    (
        enums.RoutineType,
        ["USER", "TEMPLATE"],
    ),
]


@pytest.mark.parametrize(
    "enum_type,expected",
    CONTRACTS,
)
def test_backend_enum_contract(enum_type, expected):

    assert set(get_args(enum_type)) == set(expected)

    adapter = TypeAdapter(enum_type)

    for value in expected:
        assert adapter.validate_python(value) == value


@pytest.mark.parametrize(
    "enum_type,expected",
    CONTRACTS,
)
def test_unknown_enum_rejected(enum_type, expected):

    adapter = TypeAdapter(enum_type)

    with pytest.raises(ValidationError):
        adapter.validate_python("UNSUPPORTED_VALUE")
