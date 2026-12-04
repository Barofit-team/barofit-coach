import json

from copy import deepcopy
from datetime import date
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict

from app.clients.factory import create_api_client


class ToolExecutionError(Exception):
    pass


class EmptyArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HistoryArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_date: date
    end_date: date


class WeeklyArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    week_start: date


def build_tool(
    name: str,
    description: str,
    properties: dict[str, Any],
) -> dict[str, Any]:

    return {
        "type": "function",
        "name": name,
        "description": description,
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": list(properties.keys()),
            "additionalProperties": False,
        },
    }


DATE_FIELD = {
    "type": "string",
    "description": "Date in YYYY-MM-DD format, Asia/Seoul.",
}


TOOL_DEFINITIONS = [
    build_tool(
        "get_user_profile",
        (
            "Retrieve the current user's exercise profile, "
            "fitness goals, experience and discomfort areas."
        ),
        {},
    ),
    build_tool(
        "get_exercise_catalog",
        "Retrieve available exercise types in Barofit.",
        {},
    ),
    build_tool(
        "get_workout_history",
        (
            "Retrieve workout history within a date range. "
            "Maximum range is 90 calendar days."
        ),
        {
            "start_date": DATE_FIELD,
            "end_date": DATE_FIELD,
        },
    ),
    build_tool(
        "get_weekly_progress",
        (
            "Retrieve weekly workout goals and progress. "
            "The week must start on Monday."
        ),
        {
            "week_start": DATE_FIELD,
        },
    ),
    build_tool(
        "get_recommended_routines",
        "Retrieve personalized routine recommendations.",
        {},
    ),
    build_tool(
        "get_weekly_plan",
        (
            "Retrieve an existing weekly workout plan. "
            "The week must start on Monday. Read-only."
        ),
        {
            "week_start": DATE_FIELD,
        },
    ),
]


ARGUMENT_MODELS = {
    "get_user_profile": EmptyArguments,
    "get_exercise_catalog": EmptyArguments,
    "get_workout_history": HistoryArguments,
    "get_weekly_progress": WeeklyArguments,
    "get_recommended_routines": EmptyArguments,
    "get_weekly_plan": WeeklyArguments,
}


class ToolExecutorProtocol(Protocol):

    def list_tools(self) -> list[dict[str, Any]]:
        ...

    async def execute(
        self,
        name: str,
        arguments: str | dict[str, Any],
    ) -> Any:
        ...


class ToolRegistry:

    def list_tools(self) -> list[dict[str, Any]]:
        return deepcopy(TOOL_DEFINITIONS)

    async def execute(
        self,
        name: str,
        arguments: str | dict[str, Any],
    ) -> Any:

        if name not in ARGUMENT_MODELS:
            raise ToolExecutionError(
                f"Unknown tool: {name}"
            )

        try:
            if isinstance(arguments, str):
                arguments = json.loads(arguments)

            if not isinstance(arguments, dict):
                raise ValueError(
                    "Arguments must be a JSON object"
                )

            validated = ARGUMENT_MODELS[
                name
            ].model_validate(arguments)

        except ValueError:
            raise ToolExecutionError(
                "Invalid tool arguments"
            ) from None

        if isinstance(validated, HistoryArguments):

            if validated.start_date > validated.end_date:
                raise ToolExecutionError(
                    "Invalid date range"
                )

            days = (
                validated.end_date
                - validated.start_date
            ).days + 1

            if days > 90:
                raise ToolExecutionError(
                    "Date range cannot exceed 90 days"
                )

        if isinstance(validated, WeeklyArguments):

            if validated.week_start.weekday() != 0:
                raise ToolExecutionError(
                    "week_start must be a Monday"
                )

        async with create_api_client() as client:

            if name == "get_user_profile":
                return await client.get_user_profile()

            if name == "get_exercise_catalog":
                return await client.get_exercise_catalog()

            if name == "get_workout_history":
                return await client.get_workout_history(
                    start_date=validated.start_date,
                    end_date=validated.end_date,
                )

            if name == "get_weekly_progress":
                return await client.get_weekly_progress(
                    week_start=validated.week_start,
                )

            if name == "get_recommended_routines":
                return await client.get_recommended_routines()

            if name == "get_weekly_plan":
                return await client.get_weekly_plan(
                    week_start=validated.week_start,
                )

        raise ToolExecutionError(
            "Tool execution failed"
        )
