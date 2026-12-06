import json

from uuid import uuid4

from app.config import get_settings

from app.agent.llm_client import (
    MockLLMClient,
    LLMResult,
    ToolCall,
)

from app.agent.orchestrator import AgentOrchestrator

from app.agent.tool_registry import (
    ToolRegistry,
    ToolExecutionError,
    build_tool,
)

from app.services.coaching import CoachingService


QUESTION_TO_TOOL = {
    "내일 운동 루틴 추천해줘":
        "get_tomorrow_coaching",

    "내가 어려워하는 운동 개선점 알려줘":
        "get_posture_coaching",

    "이번 주 운동 계획 어떻게 해볼까":
        "get_weekly_coaching",
}


COACHING_TOOLS = [
    build_tool(
        "get_tomorrow_coaching",
        "Recommend tomorrow's workout routine.",
        {},
    ),
    build_tool(
        "get_posture_coaching",
        "Analyze weak exercises and posture errors.",
        {},
    ),
    build_tool(
        "get_weekly_coaching",
        "Recommend a plan for the rest of this week.",
        {},
    ),
]


def normalize_question(question):
    return " ".join(
        question.strip()
        .rstrip("?!？。")
        .split()
    )


class CoachingRegistry(ToolRegistry):

    def list_tools(self):
        # 기존 Tool 6종과 코칭 Tool 3종 등록
        return super().list_tools() + COACHING_TOOLS

    async def execute(self, name, arguments):

        new_names = {
            item["name"]
            for item in COACHING_TOOLS
        }

        if name not in new_names:
            return await super().execute(
                name,
                arguments,
            )

        settings = get_settings()

        if (
            settings.app_env != "local"
            or not settings.use_mock_api
        ):
            raise ToolExecutionError(
                "Only local mock coaching is allowed"
            )

        try:
            if isinstance(arguments, str):
                arguments = json.loads(arguments)

            if not isinstance(arguments, dict):
                raise ValueError()

            if arguments:
                raise ValueError()

        except ValueError:
            raise ToolExecutionError(
                "Invalid coaching arguments"
            ) from None

        service = CoachingService()

        if name == "get_posture_coaching":
            return service.analyze_posture()

        profile = await super().execute(
            "get_user_profile",
            {},
        )

        if name == "get_tomorrow_coaching":
            return service.recommend_tomorrow(
                profile
            )

        week_args = {
            "week_start":
                service.week_start.isoformat()
        }

        progress = await super().execute(
            "get_weekly_progress",
            week_args,
        )

        existing_plan = await super().execute(
            "get_weekly_plan",
            week_args,
        )

        return service.recommend_weekly_plan(
            progress=progress,
            existing_plan=existing_plan,
            profile=profile,
        )


class CoachingMockLLM(MockLLMClient):

    async def generate(
        self,
        instructions,
        input_items,
        tools=None,
    ):
        # 코칭 Tool 실행 결과를 사용자 답변으로 반환
        coaching_names = {
            item["name"]
            for item in COACHING_TOOLS
        }

        call_names = {
            item.get("call_id"): item.get("name")
            for item in input_items
            if isinstance(item, dict)
            and item.get("type") == "function_call"
        }

        for item in reversed(input_items):

            if not isinstance(item, dict):
                continue

            if item.get("type") != "function_call_output":
                continue

            name = call_names.get(
                item.get("call_id")
            )

            if name not in coaching_names:
                continue

            payload = json.loads(
                item["output"]
            )

            if payload.get("ok"):
                return LLMResult(
                    text=payload["data"]["answer"]
                )

            # 기존 Orchestrator의 실패 응답 처리 활용
            return LLMResult(text="")

        question = next(
            (
                str(item.get("content", ""))
                for item in reversed(input_items)
                if isinstance(item, dict)
                and item.get("role") == "user"
            ),
            "",
        )

        name = QUESTION_TO_TOOL.get(
            normalize_question(question)
        )

        available_tools = {
            item["name"]
            for item in (tools or [])
        }

        if name and name in available_tools:

            call = ToolCall(
                call_id=f"call_{uuid4().hex}",
                name=name,
                arguments="{}",
            )

            return LLMResult(
                tool_calls=[call],
                output_items=[
                    {
                        "type": "function_call",
                        "call_id": call.call_id,
                        "name": call.name,
                        "arguments": call.arguments,
                    }
                ],
            )

        # 기존 질문 및 연속 대화 기능 유지
        return await super().generate(
            instructions,
            input_items,
            tools,
        )


class CoachingAgent(AgentOrchestrator):

    def __init__(self):

        settings = get_settings()

        # 운영 API 및 실제 사용자 데이터 접근 제한
        if (
            settings.app_env != "local"
            or not settings.use_mock_api
        ):
            raise RuntimeError(
                "CoachingAgent requires local mock API mode"
            )

        if settings.use_mock_llm:
            llm_client = CoachingMockLLM()

        else:
            from app.agent.llm_client import create_llm_client

            llm_client = create_llm_client()

        super().__init__(
            llm_client=llm_client,
            tool_registry=CoachingRegistry(),
        )
