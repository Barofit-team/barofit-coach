import json

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol
from uuid import uuid4
from zoneinfo import ZoneInfo

from openai import AsyncOpenAI

from app.config import get_settings


@dataclass
class ToolCall:
    call_id: str
    name: str
    arguments: str


@dataclass
class LLMResult:
    text: str = ""

    tool_calls: list[ToolCall] = field(
        default_factory=list
    )

    output_items: list[Any] = field(
        default_factory=list
    )

    usage: dict[str, int] = field(
        default_factory=dict
    )


class LLMClientProtocol(Protocol):

    async def generate(
        self,
        instructions: str,
        input_items: list[Any],
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResult:
        ...


class MockLLMClient:

    def _create_tool_call(
        self,
        name: str,
        arguments: dict[str, Any],
    ) -> ToolCall:

        return ToolCall(
            call_id=f"call_{uuid4().hex}",
            name=name,
            arguments=json.dumps(
                arguments,
                ensure_ascii=False,
            ),
        )

    def _select_tools(
        self,
        question: str,
    ) -> list[ToolCall]:

        today = datetime.now(
            ZoneInfo("Asia/Seoul")
        ).date()

        week_start = today - timedelta(
            days=today.weekday()
        )

        week_arguments = {
            "week_start": week_start.isoformat()
        }

        history_arguments = {
            "start_date": (
                today - timedelta(days=6)
            ).isoformat(),
            "end_date": today.isoformat(),
        }

        if any(
            word in question
            for word in ["추천", "내일"]
        ):
            return [
                self._create_tool_call(
                    "get_user_profile", {}
                ),
                self._create_tool_call(
                    "get_workout_history",
                    history_arguments,
                ),
                self._create_tool_call(
                    "get_weekly_plan",
                    {
                        "week_start": (
                            today + timedelta(days=1)
                            - timedelta(
                                days=(
                                    today + timedelta(days=1)
                                ).weekday()
                            )
                        ).isoformat()
                    },
                ),
                self._create_tool_call(
                    "get_recommended_routines", {}
                ),
                self._create_tool_call(
                    "get_exercise_catalog", {}
                ),
            ]

        if any(
            word in question
            for word in ["진행률", "달성", "목표"]
        ):
            return [
                self._create_tool_call(
                    "get_weekly_progress",
                    week_arguments,
                ),
            ]

        if any(
            word in question
            for word in ["주간 계획", "일정"]
        ):
            return [
                self._create_tool_call(
                    "get_weekly_plan",
                    week_arguments,
                ),
            ]

        if any(
            word in question
            for word in ["기록", "수행"]
        ):
            return [
                self._create_tool_call(
                    "get_workout_history",
                    history_arguments,
                ),
            ]

        if any(
            word in question
            for word in ["프로필", "신체 정보"]
        ):
            return [
                self._create_tool_call(
                    "get_user_profile", {}
                ),
            ]

        if any(
            word in question
            for word in ["종목", "운동 종류"]
        ):
            return [
                self._create_tool_call(
                    "get_exercise_catalog", {}
                ),
            ]

        return []

    def _generate_tool_answer(
        self,
        input_items: list[Any],
    ) -> str:

        results = []

        call_names = {
            item.get("call_id"): item.get("name")
            for item in input_items
            if isinstance(item, dict)
            and item.get("type") == "function_call"
        }

        for item in input_items:

            if not isinstance(item, dict):
                continue

            if item.get("type") != "function_call_output":
                continue

            try:
                payload = json.loads(item["output"])

                name = call_names.get(
                    item.get("call_id")
                )

                if payload.get("ok"):
                    results.append(
                        (name, payload["data"])
                    )

            except (ValueError, KeyError, TypeError):
                continue

        if not results:
            return (
                "[Mock] 운동 데이터를 조회하지 못했습니다. "
                "잠시 후 다시 시도해 주세요."
            )

        for name, data in results:

            if name == "get_weekly_progress":

                latest_question = next(
                    (
                        str(item.get("content", ""))
                        for item in reversed(input_items)
                        if isinstance(item, dict)
                        and item.get("role") == "user"
                    ),
                    "",
                )

                if "남았" in latest_question:

                    goal = data.get("weeklyGoal")
                    completed = data.get("completedCount")

                    if (
                        type(goal) is int
                        and type(completed) is int
                    ):
                        remaining = max(
                            0,
                            goal - completed,
                        )

                        return (
                            "[Mock] 이번 주 운동 목표까지 "
                            f"{remaining}회 남았습니다."
                        )

                return (
                    "[Mock] 이번 주 운동 목표는 "
                    f"{data.get('weeklyGoal')}회이며, "
                    f"현재 {data.get('completedCount')}회를 "
                    "완료했습니다."
                )

        names = [
            name for name, _ in results
            if name
        ]

        return (
            "[Mock] 요청에 필요한 운동 데이터를 "
            f"{len(names)}개 Tool에서 조회했습니다. "
            f"조회 기능: {', '.join(names)}. "
            "실제 운동 추천은 LLM 연동 이후 제공됩니다."
        )

    async def generate(
        self,
        instructions: str,
        input_items: list[Any],
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResult:

        if any(
            isinstance(item, dict)
            and item.get("type") == "function_call_output"
            for item in input_items
        ):
            return LLMResult(
                text=self._generate_tool_answer(
                    input_items
                )
            )

        if not tools:
            return LLMResult(
                text=(
                    "바로핏 AI Coach의 Mock LLM이 "
                    "정상적으로 동작하고 있습니다."
                )
            )

        question = ""

        for item in reversed(input_items):

            if (
                isinstance(item, dict)
                and item.get("role") == "user"
            ):
                question = str(
                    item.get("content", "")
                )
                break

        available_tools = {
            tool["name"] for tool in tools
        }

        selected_calls = self._select_tools(question)

        is_follow_up = any(
            word in question
            for word in ["그럼", "그러면", "얼마나 남았", "이어서"]
        )

        if not selected_calls and is_follow_up:

            previous_questions = [
                str(item.get("content", ""))
                for item in input_items
                if isinstance(item, dict)
                and item.get("role") == "user"
            ][:-1]

            for previous_question in reversed(
                previous_questions
            ):

                selected_calls = self._select_tools(
                    previous_question
                )

                if selected_calls:
                    break

        calls = [
            call
            for call in selected_calls
            if call.name in available_tools
        ]

        if not calls:
            return LLMResult(
                text=(
                    "[Mock] 안녕하세요. 바로핏 AI Coach입니다. "
                    "운동 기록, 운동 목표, 추천 루틴, "
                    "주간 운동 계획을 질문해 주세요."
                )
            )

        return LLMResult(
            tool_calls=calls,
            output_items=[
                {
                    "type": "function_call",
                    "call_id": call.call_id,
                    "name": call.name,
                    "arguments": call.arguments,
                }
                for call in calls
            ],
        )


class OpenAILLMClient:

    def __init__(self):
        settings = get_settings()

        if settings.app_env != "local" or (
            not settings.use_mock_api
            and settings.enable_live_backend is not True
        ):
            raise RuntimeError(
                "Real LLM is restricted to local mock data "
                "or approved live backend"
            )

        if (
            settings.openai_api_key is None
            or not settings.openai_api_key.get_secret_value()
        ):
            raise RuntimeError(
                "OPENAI_API_KEY is required"
            )

        self.model = settings.llm_model
        self.max_output_tokens = settings.llm_max_output_tokens
        self.timeout = settings.llm_timeout

        self.api_key = (
            settings.openai_api_key.get_secret_value()
        )

    async def generate(
        self,
        instructions: str,
        input_items: list[Any],
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResult:

        request = {
            "model": self.model,
            "instructions": instructions,
            "input": input_items,
            "max_output_tokens": self.max_output_tokens,
            "store": False,
        }

        if tools:
            request["tools"] = tools

        async with AsyncOpenAI(
            api_key=self.api_key,
            timeout=self.timeout,
            max_retries=1,
        ) as client:

            response = await client.responses.create(
                **request
            )

        if response.status != "completed":
            raise RuntimeError(
                "LLM response did not complete"
            )

        tool_calls = []

        for item in response.output:

            if item.type == "function_call":

                tool_calls.append(
                    ToolCall(
                        call_id=item.call_id,
                        name=item.name,
                        arguments=item.arguments,
                    )
                )

        return LLMResult(
            text=response.output_text,
            tool_calls=tool_calls,
            output_items=(
                [
                    item.model_dump(
                        mode="json",
                        exclude_none=True,
                    )
                    for item in response.output
                ]
                if tools
                else []
            ),
        )


def create_llm_client():
    settings = get_settings()

    if settings.app_env != "local" or (
        not settings.use_mock_api
        and settings.enable_live_backend is not True
    ):
        raise RuntimeError(
            "LLM client requires local mock API or approved live backend mode"
        )

    if settings.use_mock_llm:
        return MockLLMClient()

    provider = settings.llm_provider.lower().strip()

    if provider == "openai":
        return OpenAILLMClient()

    if provider == "gemini":
        from app.agent.gemini_client import GeminiLLMClient

        return GeminiLLMClient()

    raise RuntimeError("Unsupported LLM provider")
