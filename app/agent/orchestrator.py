from app.services.retry_policy import ProviderFailure

import json

from dataclasses import dataclass, field
from typing import Any

from app.config import get_settings

from app.agent.llm_client import (
    LLMClientProtocol,
    create_llm_client,
)

from app.agent.prompts import build_system_prompt

from app.agent.tool_registry import (
    ToolExecutorProtocol,
    ToolRegistry,
    ToolExecutionError,
)

from app.clients.exceptions import BarofitAPIError


@dataclass
class AgentResult:
    answer: str

    tools_used: list[str] = field(
        default_factory=list
    )

    iterations: int = 0
    success: bool = True
    mock_mode: bool = True
    error: str | None = None
    recommended_routines: list = field(default_factory=list)


class AgentOrchestrator:

    def __init__(
        self,
        llm_client: LLMClientProtocol | None = None,
        tool_registry: ToolExecutorProtocol | None = None,
        max_iterations: int | None = None,
    ):

        self.settings = get_settings()

        self.llm_client = (
            llm_client or create_llm_client()
        )

        self.tool_registry = (
            tool_registry or ToolRegistry()
        )

        self.max_iterations = (
            max_iterations
            if max_iterations is not None
            else self.settings.agent_max_iterations
        )

        if not 1 <= self.max_iterations <= 10:
            raise ValueError(
                "Invalid max_iterations"
            )

        self.max_tool_calls = 12
        self.max_history_messages = 10

    async def run(
        self,
        question: str,
        history: list[dict[str, str]] | None = None,
    ) -> AgentResult:

        if not question.strip():
            return AgentResult(
                answer="질문을 입력해 주세요.",
                success=False,
                error="empty_question",
            )

        if len(question) > 2000:
            return AgentResult(
                answer="질문을 2000자 이내로 입력해 주세요.",
                success=False,
                error="question_too_long",
            )

        if (
            self.settings.app_env != "local"
            or not self.settings.use_mock_api
        ):
            return AgentResult(
                answer="현재 로컬 테스트 환경만 지원합니다.",
                success=False,
                error="unsupported_environment",
            )

        instructions = build_system_prompt(
            mock_mode=True
        )

        input_items: list[Any] = []

        for message in (history or [])[
            -self.max_history_messages:
        ]:

            role = message.get("role")
            content = message.get("content")

            if (
                role not in ("user", "assistant")
                or not isinstance(content, str)
            ):
                return AgentResult(
                    answer="이전 대화 기록 형식이 올바르지 않습니다.",
                    success=False,
                    error="invalid_history",
                )

            input_items.append(
                {
                    "role": role,
                    "content": content[:6000],
                }
            )

        input_items.append(
            {
                "role": "user",
                "content": question,
            }
        )

        tools = self.tool_registry.list_tools()

        tools_used = []
        tool_call_count = 0

        for iteration in range(
            1,
            self.max_iterations + 1,
        ):

            try:
                response = await self.llm_client.generate(
                    instructions=instructions,
                    input_items=input_items,
                    tools=tools,
                )

            except ProviderFailure as failure:

                return AgentResult(
                    answer=failure.detail["message"],
                    tools_used=tools_used,
                    iterations=iteration,
                    success=False,
                    error=failure.code,
                )

            except Exception:
                return AgentResult(
                    answer=(
                        "AI 응답을 생성하지 못했습니다. "
                        "잠시 후 다시 시도해 주세요."
                    ),
                    tools_used=tools_used,
                    iterations=iteration,
                    success=False,
                    error="llm_error",
                )

            if not response.tool_calls:

                if not response.text.strip():
                    return AgentResult(
                        answer="AI 응답이 비어 있습니다.",
                        tools_used=tools_used,
                        iterations=iteration,
                        success=False,
                        error="empty_response",
                    )

                return AgentResult(
                    answer=response.text[:6000],
                    tools_used=tools_used,
                    iterations=iteration,
                )

            if (
                tool_call_count
                + len(response.tool_calls)
                > self.max_tool_calls
            ):
                return AgentResult(
                    answer="데이터 조회 요청 한도를 초과했습니다.",
                    tools_used=tools_used,
                    iterations=iteration,
                    success=False,
                    error="tool_call_limit",
                )

            input_items.extend(
                response.output_items
            )

            for tool_call in response.tool_calls:

                tool_call_count += 1

                try:
                    data = await self.tool_registry.execute(
                        name=tool_call.name,
                        arguments=tool_call.arguments,
                    )

                    payload = {
                        "ok": True,
                        "data": data,
                    }

                    tools_used.append(
                        tool_call.name
                    )

                except ToolExecutionError:
                    payload = {
                        "ok": False,
                        "error": "invalid_tool_request",
                    }

                except BarofitAPIError:
                    payload = {
                        "ok": False,
                        "error": "backend_request_failed",
                    }

                except Exception:
                    payload = {
                        "ok": False,
                        "error": "tool_execution_failed",
                    }

                input_items.append(
                    {
                        "type": "function_call_output",
                        "call_id": tool_call.call_id,
                        "output": json.dumps(
                            payload,
                            ensure_ascii=False,
                        ),
                    }
                )

        return AgentResult(
            answer=(
                "데이터 분석 요청이 복잡하여 "
                "응답을 완료하지 못했습니다. "
                "질문을 조금 더 구체적으로 입력해 주세요."
            ),
            tools_used=tools_used,
            iterations=self.max_iterations,
            success=False,
            error="max_iterations_reached",
        )
