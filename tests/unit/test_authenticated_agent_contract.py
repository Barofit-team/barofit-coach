from uuid import uuid4

import pytest

from app.agent.backend_question_router import (
    resolve_coaching_tool,
)

from app.agent.authenticated_agent import (
    validate_answer,
    MAX_ANSWER_LENGTH,
)

from app.services.backend_coaching.card_validation import (
    validate_backend_cards,
)

from app.clients.exceptions import (
    BarofitResponseError,
)


@pytest.fixture
def card():

    return {
        "routine_id": str(uuid4()),
        "name": "상체 운동 루틴",
        "category": "UPPER_BODY",
        "exercises": ["푸시업", "플랭크"],
        "exercise_count": 2,
        "estimated_minutes": None,
        "estimated_kcal": 100,
        "is_mock": False,
    }


@pytest.mark.parametrize(
    "question,expected",
    [
        (
            "내일 운동 루틴 추천해줘",
            "get_tomorrow_coaching",
        ),
        (
            "내가 어려워하는 운동 개선점 알려줘",
            "get_posture_coaching",
        ),
        (
            "이번 주 운동 계획 어떻게 해볼까",
            "get_weekly_coaching",
        ),
        (
            "  내일  운동 루틴 추천해줘? ",
            "get_tomorrow_coaching",
        ),
        (
            "지원하지 않는 질문",
            None,
        ),
    ],
)
def test_question_router(question, expected):

    assert resolve_coaching_tool(question) == expected


def test_invalid_question_type():

    with pytest.raises(ValueError):

        resolve_coaching_tool(None)


def test_backend_card_uuid(card):

    result = validate_backend_cards([card])

    assert result[0].routine_id == card["routine_id"]


def test_mock_provenance_preserved(card):

    result = validate_backend_cards([card])

    assert result[0].is_mock is True

    assert card["is_mock"] is False


def test_null_duration_preserved(card):

    result = validate_backend_cards([card])

    assert result[0].estimated_minutes is None


def test_null_calories_preserved(card):

    card["estimated_kcal"] = None

    result = validate_backend_cards([card])

    assert result[0].estimated_kcal is None


def test_empty_cards():

    assert validate_backend_cards([]) == []


def test_duplicate_card_rejected(card):

    with pytest.raises(BarofitResponseError):

        validate_backend_cards([card, card])


def test_card_count_limit(card):

    with pytest.raises(BarofitResponseError):

        validate_backend_cards([card] * 4)


@pytest.mark.parametrize(
    "value",
    [
        "mock-routine",
        "invalid-uuid",
        "",
    ],
)
def test_invalid_card_id(card, value):

    card["routine_id"] = value

    with pytest.raises(BarofitResponseError):

        validate_backend_cards([card])


def test_exercise_count_mismatch(card):

    card["exercise_count"] = 1

    with pytest.raises(BarofitResponseError):

        validate_backend_cards([card])


def test_card_control_characters(card):

    card["name"] = "상체\n운동"

    with pytest.raises(BarofitResponseError):

        validate_backend_cards([card])


def test_card_unknown_fields(card):

    card["access_token"] = "private-token"

    with pytest.raises(BarofitResponseError):

        validate_backend_cards([card])


def test_valid_answer():

    result = validate_answer({
        "dataSource": "backend_contract",
        "answer": "운동 코칭 결과",
    })

    assert result == "운동 코칭 결과"


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {},
        {"answer": "잘못된 데이터 출처"},
        {
            "dataSource": "backend_contract",
            "answer": "",
        },
        {
            "dataSource": "backend_contract",
            "answer": 123,
        },
        {
            "dataSource": "backend_contract",
            "answer": "a" * (MAX_ANSWER_LENGTH + 1),
        },
    ],
)
def test_invalid_answer(payload):

    with pytest.raises(BarofitResponseError):

        validate_answer(payload)
