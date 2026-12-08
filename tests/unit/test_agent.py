import json

import pytest

from app.agent.tool_registry import (
    ToolRegistry,
    ToolExecutionError,
)

from app.agent.llm_client import (
    LLMResult,
    ToolCall,
    MockLLMClient,
)

from app.agent.orchestrator import AgentOrchestrator


EXPECTED_TOOLS = {
    "get_user_profile",
    "get_exercise_catalog",
    "get_workout_history",
    "get_weekly_progress",
    "get_recommended_routines",
    "get_weekly_plan",
}


def test_tool_registry_count():

    registry = ToolRegistry()

    assert len(registry.list_tools()) == 6


def test_tool_registry_names():

    registry = ToolRegistry()

    names = {
        tool["name"]
        for tool in registry.list_tools()
    }

    assert names == EXPECTED_TOOLS


@pytest.mark.asyncio
async def test_execute_profile():

    registry = ToolRegistry()

    result = await registry.execute(
        "get_user_profile",
        {},
    )

    assert result["isOnboarded"] is True


@pytest.mark.asyncio
async def test_execute_weekly_progress():

    registry = ToolRegistry()

    result = await registry.execute(
        "get_weekly_progress",
        {"week_start": "2026-11-30"},
    )

    assert result["weeklyGoal"] == 3
    assert result["completedCount"] == 0


@pytest.mark.asyncio
async def test_unknown_tool():

    registry = ToolRegistry()

    with pytest.raises(ToolExecutionError):

        await registry.execute(
            "unknown_tool",
            {},
        )


@pytest.mark.asyncio
async def test_invalid_arguments():

    registry = ToolRegistry()

    with pytest.raises(ToolExecutionError):

        await registry.execute(
            "get_weekly_progress",
            {},
        )


@pytest.mark.asyncio
async def test_invalid_json():

    registry = ToolRegistry()

    with pytest.raises(ToolExecutionError):

        await registry.execute(
            "get_user_profile",
            "invalid json",
        )


@pytest.mark.asyncio
async def test_invalid_date_range():

    registry = ToolRegistry()

    with pytest.raises(ToolExecutionError):

        await registry.execute(
            "get_workout_history",
            {
                "start_date": "2026-12-03",
                "end_date": "2026-11-30",
            },
        )


@pytest.mark.asyncio
async def test_excessive_date_range():

    registry = ToolRegistry()

    with pytest.raises(ToolExecutionError):

        await registry.execute(
            "get_workout_history",
            {
                "start_date": "2026-01-01",
                "end_date": "2026-12-03",
            },
        )


@pytest.mark.asyncio
async def test_invalid_week_start():

    registry = ToolRegistry()

    with pytest.raises(ToolExecutionError):

        await registry.execute(
            "get_weekly_plan",
            {"week_start": "2026-12-03"},
        )


@pytest.mark.asyncio
async def test_extra_arguments_rejected():

    registry = ToolRegistry()

    with pytest.raises(ToolExecutionError):

        await registry.execute(
            "get_user_profile",
            {"user_id": "another-user"},
        )


@pytest.mark.asyncio
async def test_agent_greeting():

    agent = AgentOrchestrator(
        llm_client=MockLLMClient()
    )

    result = await agent.run("안녕하세요")

    assert result.success
    assert result.answer
    assert result.tools_used == []
    assert result.iterations == 1


@pytest.mark.asyncio
async def test_agent_weekly_progress():

    agent = AgentOrchestrator(
        llm_client=MockLLMClient()
    )

    result = await agent.run(
        "이번 주 운동 목표를 얼마나 달성했어?"
    )

    assert result.success
    assert "3회" in result.answer
    assert "0회" in result.answer

    assert (
        "get_weekly_progress"
        in result.tools_used
    )

    assert result.iterations == 2


@pytest.mark.asyncio
async def test_agent_workout_history():

    agent = AgentOrchestrator(
        llm_client=MockLLMClient()
    )

    result = await agent.run(
        "최근 운동 기록 알려줘"
    )

    assert result.success

    assert (
        "get_workout_history"
        in result.tools_used
    )


@pytest.mark.asyncio
async def test_agent_multiple_tools():

    agent = AgentOrchestrator(
        llm_client=MockLLMClient()
    )

    result = await agent.run(
        "내일 어떤 운동을 추천해?"
    )

    assert result.success

    assert len(result.tools_used) == 5

    assert (
        "get_user_profile"
        in result.tools_used
    )


@pytest.mark.asyncio
async def test_agent_empty_question():

    agent = AgentOrchestrator()

    result = await agent.run("")

    assert result.success is False
    assert result.error == "empty_question"


@pytest.mark.asyncio
async def test_agent_long_question():

    agent = AgentOrchestrator()

    result = await agent.run("가" * 2001)

    assert result.success is False
    assert result.error == "question_too_long"


@pytest.mark.asyncio
async def test_agent_tool_output_protocol():

    class ScriptedLLM:

        def __init__(self):
            self.calls = 0

        async def generate(
            self,
            instructions,
            input_items,
            tools=None,
        ):

            self.calls += 1

            if self.calls == 1:

                return LLMResult(
                    tool_calls=[
                        ToolCall(
                            call_id="test_call",
                            name="get_user_profile",
                            arguments="{}",
                        )
                    ],
                    output_items=[
                        {
                            "type": "function_call",
                            "call_id": "test_call",
                            "name": "get_user_profile",
                            "arguments": "{}",
                        }
                    ],
                )

            output = input_items[-1]

            assert output["type"] == "function_call_output"
            assert output["call_id"] == "test_call"

            payload = json.loads(output["output"])

            assert payload["ok"] is True

            assert (
                payload["data"]["isOnboarded"]
                is True
            )

            return LLMResult(
                text="Profile retrieved"
            )

    agent = AgentOrchestrator(
        llm_client=ScriptedLLM()
    )

    result = await agent.run("프로필 알려줘")

    assert result.success
    assert result.answer == "Profile retrieved"


@pytest.mark.asyncio
async def test_agent_max_iterations():

    class InfiniteToolLLM:

        async def generate(
            self,
            instructions,
            input_items,
            tools=None,
        ):

            return LLMResult(
                tool_calls=[
                    ToolCall(
                        call_id="test_call",
                        name="get_user_profile",
                        arguments="{}",
                    )
                ],
                output_items=[
                    {
                        "type": "function_call",
                        "call_id": "test_call",
                        "name": "get_user_profile",
                        "arguments": "{}",
                    }
                ],
            )

    agent = AgentOrchestrator(
        llm_client=InfiniteToolLLM(),
        max_iterations=2,
    )

    result = await agent.run("운동 추천")

    assert result.success is False

    assert (
        result.error
        == "max_iterations_reached"
    )


@pytest.mark.asyncio
async def test_agent_llm_failure():

    class FailingLLM:

        async def generate(
            self,
            instructions,
            input_items,
            tools=None,
        ):
            raise RuntimeError("Test failure")

    agent = AgentOrchestrator(
        llm_client=FailingLLM()
    )

    result = await agent.run("운동 추천")

    assert result.success is False
    assert result.error == "llm_error"


@pytest.mark.asyncio
async def test_agent_tool_call_limit():

    class ExcessiveToolLLM:

        async def generate(
            self,
            instructions,
            input_items,
            tools=None,
        ):

            return LLMResult(
                tool_calls=[
                    ToolCall(
                        call_id=f"call_{i}",
                        name="get_user_profile",
                        arguments="{}",
                    )
                    for i in range(13)
                ]
            )

    agent = AgentOrchestrator(
        llm_client=ExcessiveToolLLM()
    )

    result = await agent.run("운동 추천")

    assert result.success is False
    assert result.error == "tool_call_limit"
