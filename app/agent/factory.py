from app.config import get_settings

from app.agent.card_agent import CardCoachingAgent
from app.agent.mcp_agent import MCPCoachingAgent


def create_coaching_agent(
    backend_factory=None,
    *,
    response_generator=None,
):

    if response_generator is not None and backend_factory is None:
        raise RuntimeError(
            "Response generator requires authenticated backend"
        )

    # 인증 Backend 경로는 명시적으로 주입된 경우만 사용
    if backend_factory is not None:

        from app.api.backend_agent_dependencies import (
            validate_backend_agent_mode,
        )

        from app.agent.authenticated_agent import (
            AuthenticatedCoachingAgent,
        )

        validate_backend_agent_mode(backend_factory)

        return AuthenticatedCoachingAgent(
            backend_factory,
            response_generator=response_generator,
        )


    settings = get_settings()

    if (
        settings.app_env != "local"
        or not settings.use_mock_api
    ):
        raise RuntimeError(
            "Coaching agent requires local mock API mode"
        )

    # MCP 사용 여부에 따라 실행기 선택
    if settings.use_mcp_tools:
        return MCPCoachingAgent()

    return CardCoachingAgent()
