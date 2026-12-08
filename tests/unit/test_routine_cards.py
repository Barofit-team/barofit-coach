from copy import deepcopy

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.api import chat as chat_api
from app.agent.session import SessionManager

from app.services.routine_cards import (
    extract_routine_cards,
)


@pytest.fixture
def routine_data():

    return {
        "mock_mode": True,
        "recommended_routines": [
            {
                "routine_id": "mock-routine-002",
                "name": "초급 코어 루틴",
                "category": "CORE",
                "exercises": ["플랭크"],
                "exercise_count": 1,
                "estimated_minutes": 10,
                "estimated_kcal": None,
            }
        ],
    }


@pytest.fixture
def client():

    manager = SessionManager()

    app.dependency_overrides[
        chat_api.get_session_manager
    ] = lambda: manager

    try:
        with TestClient(app) as test_client:
            yield test_client

    finally:
        app.dependency_overrides.pop(
            chat_api.get_session_manager,
            None,
        )


def test_extract_valid_card(routine_data):

    cards = extract_routine_cards(
        "get_tomorrow_coaching",
        routine_data,
    )

    assert len(cards) == 1
    assert cards[0].name == "초급 코어 루틴"
    assert cards[0].exercise_count == 1
    assert cards[0].estimated_minutes == 10
    assert cards[0].is_mock is True


def test_unknown_calories_remain_null(routine_data):

    cards = extract_routine_cards(
        "get_tomorrow_coaching",
        routine_data,
    )

    assert cards[0].estimated_kcal is None


def test_duplicate_routines_removed(routine_data):

    routine_data["recommended_routines"].append(
        deepcopy(
            routine_data["recommended_routines"][0]
        )
    )

    cards = extract_routine_cards(
        "get_tomorrow_coaching",
        routine_data,
    )

    assert len(cards) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("estimated_minutes", -10),
        ("estimated_kcal", -100),
        ("routine_id", ""),
        ("routine_id", "real-routine-001"),
        ("name", None),
        ("exercises", "플랭크"),
    ],
)
def test_invalid_card_rejected(
    routine_data,
    field,
    value,
):

    routine_data["recommended_routines"][0][field] = (
        value
    )

    cards = extract_routine_cards(
        "get_tomorrow_coaching",
        routine_data,
    )

    assert cards == []


def test_other_tool_has_no_cards(routine_data):

    cards = extract_routine_cards(
        "get_posture_coaching",
        routine_data,
    )

    assert cards == []


def test_real_data_not_allowed_yet(routine_data):

    routine_data["mock_mode"] = False

    cards = extract_routine_cards(
        "get_tomorrow_coaching",
        routine_data,
    )

    assert cards == []


def test_missing_recommendations():

    cards = extract_routine_cards(
        "get_tomorrow_coaching",
        {"mock_mode": True},
    )

    assert cards == []


def test_exercise_count_derived_from_data(routine_data):

    routine_data["recommended_routines"][0][
        "exercise_count"
    ] = 999

    cards = extract_routine_cards(
        "get_tomorrow_coaching",
        routine_data,
    )

    assert cards[0].exercise_count == 1


def test_chat_returns_routine_cards(client):

    response = client.post(
        "/api/v1/chat",
        json={
            "message": "내일 운동 루틴 추천해줘",
            "session_id": None,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is True

    assert (
        data["response_type"]
        == "routine_recommendation"
    )

    assert len(data["recommended_routines"]) == 2

    assert all(
        card["is_mock"]
        for card in data["recommended_routines"]
    )


@pytest.mark.parametrize(
    "question",
    [
        "내가 어려워하는 운동 개선점 알려줘",
        "이번 주 운동 계획 어떻게 해볼까?",
    ],
)
def test_general_chat_has_no_cards(
    client,
    question,
):

    response = client.post(
        "/api/v1/chat",
        json={
            "message": question,
            "session_id": None,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is True
    assert data["response_type"] == "text"
    assert data["recommended_routines"] == []


def test_history_preserves_routine_cards(client):

    response = client.post(
        "/api/v1/chat",
        json={
            "message": "내일 운동 루틴 추천해줘",
            "session_id": None,
        },
    )

    assert response.status_code == 200

    data = response.json()

    session_id = data["session_id"]

    history = client.get(
        f"/api/v1/chat/sessions/{session_id}"
    )

    assert history.status_code == 200

    messages = history.json()["messages"]

    assert len(messages) == 2

    assert messages[0]["recommended_routines"] == []

    assert (
        messages[1]["recommended_routines"]
        == data["recommended_routines"]
    )

    assert (
        messages[1]["response_type"]
        == "routine_recommendation"
    )


def test_cards_do_not_leak_between_turns(client):

    first = client.post(
        "/api/v1/chat",
        json={
            "message": "내일 운동 루틴 추천해줘",
            "session_id": None,
        },
    )

    first_data = first.json()

    assert len(first_data["recommended_routines"]) == 2

    second = client.post(
        "/api/v1/chat",
        json={
            "message": "내가 어려워하는 운동 개선점 알려줘",
            "session_id": first_data["session_id"],
        },
    )

    assert second.status_code == 200
    assert second.json()["success"] is True
    assert second.json()["recommended_routines"] == []

    history = client.get(
        "/api/v1/chat/sessions/"
        + first_data["session_id"]
    )

    assert history.status_code == 200

    messages = history.json()["messages"]

    assert len(messages) == 4
    assert len(messages[1]["recommended_routines"]) == 2
    assert messages[3]["recommended_routines"] == []
