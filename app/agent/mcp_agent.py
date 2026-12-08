import asyncio

from app.config import get_settings

from app.agent.orchestrator import (
    AgentOrchestrator,
    AgentResult,
)

from app.agent.coaching_agent import CoachingMockLLM

from app.agent.llm_client import create_llm_client

from app.agent.mcp_executor import MCPToolExecutor

from services.mcp.client import open_mcp_client


class MCPCoachingAgent:

    async def run(self, question, history=None):

        settings = get_settings()

        if (
            settings.app_env != "local"
            or not settings.use_mock_api
        ):
            return AgentResult(
                answer="현재 사용할 수 없는 환경입니다.",
                success=False,
                mock_mode=True,
                error="mcp_environment_blocked",
            )

        try:

            # 질문 처리 전체 시간 제한
            async with asyncio.timeout(120):

                async with open_mcp_client() as client:

                    executor = MCPToolExecutor(client)

                    await executor.initialize()

                    llm = (
                        CoachingMockLLM()
                        if settings.use_mock_llm
                        else create_llm_client()
                    )

                    agent = AgentOrchestrator(
                        llm_client=llm,
                        tool_registry=executor,
                    )

                    result = await agent.run(
                        question,
                        history=history,
                    )

                    # 데이터 조회가 필요한 핵심 질문이
                    # 성공한 Tool 호출 없이 끝나는 경우 차단
                    required_tool = {
                        "내일 운동 루틴 추천해줘":
                            "get_tomorrow_coaching",
                        "내가 어려워하는 운동 개선점 알려줘":
                            "get_posture_coaching",
                        "이번 주 운동 계획 어떻게 해볼까":
                            "get_weekly_coaching",
                    }.get(
                        " ".join(
                            question.strip()
                            .rstrip("?!？。")
                            .split()
                        )
                    )

                    if (
                        result.success
                        and required_tool
                        and required_tool not in result.tools_used
                    ):
                        return AgentResult(
                            answer=(
                                "운동 데이터를 정상적으로 "
                                "확인하지 못했어요. "
                                "다시 시도해 주세요."
                            ),
                            success=False,
                            mock_mode=True,
                            error="mcp_required_tool_missing",
                        )

                    result.recommended_routines = (
                        executor.get_cards()
                        if result.success
                        else []
                    )

                    return result

        except TimeoutError:
            return AgentResult(
                answer=(
                    "운동 데이터를 불러오는 데 "
                    "시간이 오래 걸리고 있어요. "
                    "다시 시도해 주세요."
                ),
                success=False,
                mock_mode=True,
                error="mcp_timeout",
            )

        except Exception:
            # 연결 및 실행 오류를 외부에 상세 노출하지 않음
            return AgentResult(
                answer=(
                    "운동 코칭 서비스에 "
                    "일시적인 문제가 발생했어요. "
                    "다시 시도해 주세요."
                ),
                success=False,
                mock_mode=True,
                error="mcp_execution_failed",
            )
