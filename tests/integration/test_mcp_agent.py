from contextlib import asynccontextmanager

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.config import get_settings

from app.agent import mcp_agent
from app.agent.factory import create_coaching_agent
from app.agent.mcp_agent import MCPCoachingAgent
from app.agent.card_agent import CardCoachingAgent
from app.agent.coaching_agent import CoachingRegistry
from app.agent.session import SessionManager

from app.api import chat as chat_api


@pytest.fixture
def mcp_mode(monkeypatch):

    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("USE_MOCK_API", "true")
    monkeypatch.setenv("USE_MOCK_LLM", "true")
    monkeypatch.setenv("USE_MCP_TOOLS", "true")

    get_settings.cache_clear()

    try:
        yield

    finally:
        get_settings.cache_clear()


def test_mcp_factory(mcp_mode):

    agent = create_coaching_agent()

    assert isinstance(agent, MCPCoachingAgent)


def test_direct_factory(mcp_mode, monkeypatch):

    monkeypatch.setenv(
        "USE_MCP_TOOLS",
        "false",
    )

    get_settings.cache_clear()

    agent = create_coaching_agent()

    assert isinstance(agent, CardCoachingAgent)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "question,expected_tool",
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
            "이번 주 운동 계획 어떻게 해볼까?",
            "get_weekly_coaching",
        ),
    ],
)
async def test_stdio_agent_questions(
    mcp_mode,
    monkeypatch,
    question,
    expected_tool,
):

    async def blocked_direct_execution(
        self,
        name,
        arguments,
    ):
        raise AssertionError(
            "Direct execution is not allowed"
        )

    # 부모 프로세스의 Direct 실행만 차단
    monkeypatch.setattr(
        CoachingRegistry,
        "execute",
        blocked_direct_execution,
    )

    agent = MCPCoachingAgent()

    result = await agent.run(question)

    assert result.success
    assert expected_tool in result.tools_used

    if expected_tool == "get_tomorrow_coaching":
        assert len(result.recommended_routines) == 2
    else:
        assert result.recommended_routines == []


@pytest.mark.asyncio
async def test_connection_failure_no_fallback(
    mcp_mode,
    monkeypatch,
):

    @asynccontextmanager
    async def failed_connection():

        raise RuntimeError("MCP connection failed")

        yield

    monkeypatch.setattr(
        mcp_agent,
        "open_mcp_client",
        failed_connection,
    )

    agent = MCPCoachingAgent()

    result = await agent.run(
        "내일 운동 루틴 추천해줘"
    )

    assert result.success is False
    assert result.error == "mcp_execution_failed"
    assert result.tools_used == []
    assert result.recommended_routines == []


@pytest.fixture
def client(mcp_mode):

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


def test_chat_api_over_stdio(client, monkeypatch):

    async def blocked_direct_execution(
        self,
        name,
        arguments,
    ):
        raise AssertionError(
            "Direct execution is not allowed"
        )

    monkeypatch.setattr(
        CoachingRegistry,
        "execute",
        blocked_direct_execution,
    )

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
    assert data["mock_llm"] is True

    assert data["tools_used"] == [
        "get_tomorrow_coaching"
    ]

    assert (
        data["response_type"]
        == "routine_recommendation"
    )

    assert len(data["recommended_routines"]) == 2


def test_mcp_chat_history(client):

    first = client.post(
        "/api/v1/chat",
        json={
            "message": "내일 운동 루틴 추천해줘",
            "session_id": None,
        },
    ).json()

    assert first["success"] is True

    second = client.post(
        "/api/v1/chat",
        json={
            "message": "내가 어려워하는 운동 개선점 알려줘",
            "session_id": first["session_id"],
        },
    ).json()

    assert second["success"] is True
    assert second["recommended_routines"] == []

    history = client.get(
        "/api/v1/chat/sessions/"
        + first["session_id"]
    )

    assert history.status_code == 200

    messages = history.json()["messages"]

    assert len(messages) == 4

    assert (
        messages[1]["recommended_routines"]
        == first["recommended_routines"]
    )

    assert messages[3]["recommended_routines"] == []
