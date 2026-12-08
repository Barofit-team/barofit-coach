from types import SimpleNamespace

import pytest
from pydantic import SecretStr
from fastapi.testclient import TestClient

from app.main import app
from app.config import get_settings

from app.agent import llm_client
from app.agent import coaching_agent
from app.agent import gemini_client
from app.api import chat as chat_api

from app.agent.llm_client import (
    MockLLMClient,
    create_llm_client,
)

from app.agent.coaching_agent import (
    CoachingAgent,
    CoachingMockLLM,
)

from app.agent.gemini_client import GeminiLLMClient
from app.agent.session import SessionManager


@pytest.fixture
def configure(monkeypatch):

    def apply(**updates):

        # 실제 API Key 대신 테스트 전용 설정 사용
        values = get_settings().model_dump()

        values.update({
            "app_env": "local",
            "use_mock_api": True,
            "use_mock_llm": True,
            "llm_provider": "gemini",
            "llm_model": "gemini-3.5-flash-lite",
            "gemini_api_key": SecretStr("test-key"),
        })

        values.update(updates)

        settings = SimpleNamespace(**values)

        for module in (
            llm_client,
            coaching_agent,
            gemini_client,
            chat_api,
        ):
            monkeypatch.setattr(
                module,
                "get_settings",
                lambda: settings,
            )

        return settings

    return apply


def test_mock_provider(configure):

    configure(use_mock_llm=True)

    client = create_llm_client()

    assert isinstance(client, MockLLMClient)


def test_gemini_provider(configure):

    configure(use_mock_llm=False)

    client = create_llm_client()

    assert isinstance(client, GeminiLLMClient)


def test_unsupported_provider(configure):

    configure(
        use_mock_llm=False,
        llm_provider="unsupported",
    )

    with pytest.raises(
        RuntimeError,
        match="Unsupported",
    ):
        create_llm_client()


def test_missing_gemini_key(configure):

    configure(
        use_mock_llm=False,
        gemini_api_key=None,
    )

    with pytest.raises(RuntimeError):
        create_llm_client()


def test_production_blocked(configure):

    configure(app_env="production")

    with pytest.raises(RuntimeError):
        create_llm_client()


def test_real_backend_blocked(configure):

    configure(use_mock_api=False)

    with pytest.raises(RuntimeError):
        create_llm_client()


def test_coaching_mock_mode(configure):

    configure(use_mock_llm=True)

    agent = CoachingAgent()

    assert isinstance(
        agent.llm_client,
        CoachingMockLLM,
    )


def test_coaching_gemini_mode(configure):

    configure(use_mock_llm=False)

    agent = CoachingAgent()

    assert isinstance(
        agent.llm_client,
        GeminiLLMClient,
    )


def test_chat_gemini_mode(configure, monkeypatch):

    configure(use_mock_llm=False)

    # 외부 Gemini 호출을 테스트용 응답으로 대체
    class FakeAgent:

        async def run(self, *args, **kwargs):

            return SimpleNamespace(
                answer="테스트 운동 추천 답변입니다.",
                tools_used=["get_tomorrow_coaching"],
                iterations=2,
                success=True,
                mock_mode=True,
                error=None,
            )

    monkeypatch.setattr(
        chat_api,
        "AgentOrchestrator",
        FakeAgent,
    )

    manager = SessionManager()

    app.dependency_overrides[
        chat_api.get_session_manager
    ] = lambda: manager

    try:
        with TestClient(app) as client:

            response = client.post(
                "/api/v1/chat",
                json={
                    "message": "내일 운동 추천해줘",
                    "session_id": None,
                },
            )

        assert response.status_code == 200

        data = response.json()

        assert data["success"] is True
        assert data["mock_mode"] is True
        assert data["mock_llm"] is False

    finally:
        app.dependency_overrides.pop(
            chat_api.get_session_manager,
            None,
        )
