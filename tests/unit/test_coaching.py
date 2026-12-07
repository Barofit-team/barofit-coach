from datetime import date

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.api import chat as chat_api

from app.agent.session import SessionManager

from app.agent.coaching_agent import CoachingRegistry
from app.services.coaching import CoachingService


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


@pytest.mark.parametrize(
    "question,expected_tool,expected_text",
    [
        (
            "내일 운동 루틴 추천해줘",
            "get_tomorrow_coaching",
            "내일 추천 루틴",
        ),
        (
            "내가 어려워하는 운동 개선점 알려줘",
            "get_posture_coaching",
            "스쿼트",
        ),
        (
            "이번 주 운동 계획 어떻게 해볼까?",
            "get_weekly_coaching",
            "운동 계획",
        ),
    ],
)
def test_main_questions(
    client,
    question,
    expected_tool,
    expected_text,
):
    # 핵심 질문 3종의 Chat API 검증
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
    assert data["mock_mode"] is True
    assert expected_tool in data["tools_used"]
    assert expected_text in data["answer"]


def test_routine_changes_with_history():
    # 최근 운동 기록 변경 시 추천 순위 변경 확인
    service = CoachingService(
        today=date(2026, 12, 4)
    )

    profile = {
        "profile": {
            "discomfortAreas": []
        }
    }

    first = service.recommend_tomorrow(profile)

    service.data["workout_history"] = [
        {
            "days_before_week_start": 1,
            "routine_name": "초급 코어 루틴",
            "category": "CORE",
        }
    ]

    second = service.recommend_tomorrow(profile)

    assert (
        first["recommended_routines"]
        != second["recommended_routines"]
    )


def test_posture_changes_with_score():
    # 자세 점수가 달라지면 취약 운동도 변경
    service = CoachingService()

    first = service.analyze_posture()

    assert first["weakest_exercise"] == "스쿼트"

    for report in service.data["posture_reports"]:

        if report["exercise_name"] == "스쿼트":
            report["posture_score"] = 98

    second = service.analyze_posture()

    assert second["weakest_exercise"] == "푸시업"


def test_missing_posture_data():

    service = CoachingService()

    service.data["posture_reports"] = []

    result = service.analyze_posture()

    assert result["posture_analysis"] == []
    assert "충분하지" in result["answer"]


def test_weekly_goal_already_completed():

    service = CoachingService()

    result = service.recommend_weekly_plan(
        progress={
            "weeklyGoal": 3,
            "completedCount": 3,
        },
        existing_plan={"days": []},
        profile={},
    )

    assert result["remaining"] == 0
    assert result["weekly_plan"] == []
    assert "이미 달성" in result["answer"]


def test_weekly_plan_date_range():

    service = CoachingService(
        today=date(2026, 12, 4)
    )

    result = service.recommend_weekly_plan(
        progress={
            "weeklyGoal": 3,
            "completedCount": 0,
            "completedDates": [],
        },
        existing_plan={"days": []},
        profile={},
    )

    dates = [
        item["date"]
        for item in result["weekly_plan"]
    ]

    assert dates == [
        "2026-12-04",
        "2026-12-06",
    ]

    assert result["remaining"] == 3


def test_coaching_tool_count():

    registry = CoachingRegistry()

    assert len(registry.list_tools()) == 9


def test_discomfort_guard():

    service = CoachingService()

    result = service.recommend_tomorrow(
        {
            "profile": {
                "discomfortAreas": ["KNEE"]
            }
        }
    )

    assert result["recommended_routines"] == []
    assert "불편 부위" in result["answer"]
