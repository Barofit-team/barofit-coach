from app.services.retry_policy import ProviderFailure

from app.services.error_policy import build_error_detail

from services.mcp.client import (
    MCPConnectionError,
    MCPToolError,
    MCPTimeoutError,
    MCPResponseError,
)

import asyncio
import json

from contextlib import aclosing

from app.config import get_settings
from app.agent.prompts import build_system_prompt
from app.agent.gemini_stream_client import GeminiStreamingClient
from app.agent.mcp_executor import MCPToolExecutor

from services.mcp.client import open_mcp_client


QUESTION_TO_TOOL = {
    "내일 운동 루틴 추천해줘":
        "get_tomorrow_coaching",

    "내가 어려워하는 운동 개선점 알려줘":
        "get_posture_coaching",

    "이번 주 운동 계획 어떻게 해볼까":
        "get_weekly_coaching",
}


def normalize_question(question: str) -> str:

    return " ".join(
        question.strip()
        .rstrip("?!？。")
        .split()
    )


class StreamingCoachingAgent:

    async def stream(self, question, history=None):

        settings = get_settings()

        if (
            settings.app_env != "local"
            or not settings.use_mock_api
            or not settings.use_mcp_tools
        ):
            yield "error", {
                "code": "unsupported_environment",
                "message": "현재 로컬 MCP 환경만 지원합니다.",
            }
            return

        tool_name = QUESTION_TO_TOOL.get(
            normalize_question(question)
        )

        if tool_name is None:

            yield "error", {
                "code": "unsupported_stream_question",
                "message": "현재 스트리밍은 핵심 코칭 질문을 지원합니다.",
            }
            return

        try:

            yield "status", {
                "stage": "connecting",
                "message": "운동 데이터에 연결하고 있어요.",
            }

            async with open_mcp_client() as client:

                executor = MCPToolExecutor(client)

                async with asyncio.timeout(30):
                    await executor.initialize()

                    yield "status", {
                        "stage": "fetching_data",
                        "message": "운동 기록을 확인하고 있어요.",
                    }

                    result = await executor.execute(
                        tool_name,
                        {},
                    )

                cards = executor.get_cards()

            # 모델에는 조회된 데이터만 전달
            instructions = build_system_prompt(
                mock_mode=True
            )

            instructions += """

[스트리밍 답변 규칙]

- 제공된 코칭 데이터에 근거하여 답변한다.
- 새로운 데이터 조회가 필요하다고 주장하지 않는다.
- 데이터에 없는 점수나 운동 기록을 생성하지 않는다.
- 가상 데이터임을 명확히 안내한다.
- 운동 계획을 저장했다고 주장하지 않는다.
- 자연스러운 한국어로 답변한다.
"""

            messages = [
                {
                    "role": message["role"],
                    "content": message["content"][:6000],
                }
                for message in (history or [])[-10:]
                if message.get("role") in (
                    "user",
                    "assistant",
                )
                and isinstance(
                    message.get("content"),
                    str,
                )
            ]

            messages.append({
                "role": "user",
                "content": json.dumps(
                    {
                        "question": question,
                        "coaching_data": result,
                    },
                    ensure_ascii=False,
                ),
            })

            yield "status", {
                "stage": "generating",
                "message": "맞춤 운동 답변을 작성하고 있어요.",
            }

            chunks = []
            total_length = 0

            if settings.use_mock_llm:

                # 테스트용 Mock 답변
                text = result.get("answer", "")

                if not isinstance(text, str):
                    raise ValueError("Invalid mock answer")

                text = text[:6000]

                for index in range(0, len(text), 20):

                    chunk = text[index:index + 20]

                    chunks.append(chunk)

                    yield "delta", {
                        "text": chunk,
                    }

            else:

                if settings.llm_provider.lower() != "gemini":
                    raise RuntimeError(
                        "Streaming requires Gemini"
                    )

                llm = GeminiStreamingClient()

                # 실제 Gemini 생성 스트리밍
                async with aclosing(
                    llm.stream_answer(
                        instructions=instructions,
                        input_items=messages,
                    )
                ) as stream:

                    async for chunk in stream:

                        total_length += len(chunk)

                        if total_length > 6000:
                            raise RuntimeError(
                                "Streaming answer limit exceeded"
                            )

                        chunks.append(chunk)

                        yield "delta", {
                            "text": chunk,
                        }

            answer = "".join(chunks)

            if not answer.strip():
                raise RuntimeError("Empty streaming answer")

            yield "done", {
                "answer": answer,
                "tools_used": [tool_name],
                "recommended_routines": [
                    card.model_dump(mode="json")
                    for card in cards
                ],
                "success": True,
                "mock_mode": True,
                "mock_llm": settings.use_mock_llm,
            }

        except asyncio.CancelledError:

            # 사용자 연결 종료 시 취소 전파
            raise

        except ProviderFailure as failure:

            yield "error", failure.detail

        except MCPTimeoutError:

            yield "error", build_error_detail(
                "provider_timeout"
            )

        except MCPConnectionError:

            yield "error", build_error_detail(
                "mcp_connection_failed"
            )

        except MCPResponseError:

            yield "error", build_error_detail(
                "provider_invalid_response"
            )

        except MCPToolError:

            yield "error", build_error_detail(
                "mcp_tool_failed"
            )

        except TimeoutError:

            yield "error", {
                "code": "stream_timeout",
                "message": "응답 시간이 초과됐어요.",
            }

        except Exception:

            yield "error", {
                "code": "stream_failed",
                "message": "답변을 생성하지 못했어요. 다시 시도해 주세요.",
            }
