import asyncio

from app.agent.coaching_agent import COACHING_TOOLS

from app.services.backend_coaching.tomorrow import (
    recommend_tomorrow,
)

from app.services.backend_coaching.posture import (
    analyze_posture,
)

from app.services.backend_coaching.weekly import (
    recommend_weekly,
)
import json

from copy import deepcopy

from app.agent.tool_registry import (
    TOOL_DEFINITIONS,
    ToolExecutionError,
)

from app.clients.adapters.workout_normalizer import (
    parse_date,
    validate_history_range,
)

from app.clients.exceptions import (
    BarofitConnectionError,
)

from app.services.backend_coaching.facade import (
    BackendCoachingFacade,
)


TOOL_TIMEOUT = 35.0

MAX_ARGUMENT_BYTES = 4096


def reject_duplicate_keys(pairs):

    result = {}

    for key, value in pairs:

        if key in result:
            raise ValueError("Duplicate argument")

        result[key] = value

    return result


class BackendToolExecutor:

    def __init__(
        self,
        facade: BackendCoachingFacade,
    ):

        self._facade = facade

        self._definitions = {
            tool["name"]: deepcopy(tool)
            for tool in (TOOL_DEFINITIONS + COACHING_TOOLS)
        }

        self._handlers = {
            "get_user_profile":
                facade.get_user_profile,

            "get_exercise_catalog":
                facade.get_exercise_catalog,

            "get_recommended_routines":
                facade.get_recommended_routines,

            "get_weekly_plan":
                facade.get_weekly_plan,

            "get_workout_history":
                facade.get_workout_history,

            "get_weekly_progress":
                facade.get_weekly_progress,

            "get_tomorrow_coaching":
                self._recommend_tomorrow,

            "get_posture_coaching":
                self._analyze_posture,

            "get_weekly_coaching":
                self._recommend_weekly,
        }

        if set(self._handlers) != set(self._definitions):

            raise RuntimeError(
                "Backend tool contract mismatch"
            )

    def list_tools(self):

        return deepcopy(
            list(self._definitions.values())
        )

    def validate_arguments(self, name, arguments):

        if name not in self._definitions:

            raise ToolExecutionError(
                "Unsupported backend tool"
            )

        try:

            if isinstance(arguments, str):

                if len(arguments.encode("utf-8")) > MAX_ARGUMENT_BYTES:

                    raise ValueError("Arguments too large")

                arguments = json.loads(
                    arguments,
                    object_pairs_hook=reject_duplicate_keys,
                )

            if type(arguments) is not dict:

                raise ValueError(
                    "Arguments must be an object"
                )

            schema = self._definitions[name]["parameters"]

            required = set(schema.get("required", []))
            allowed = set(schema.get("properties", {}))

            # 인증 정보 및 임의의 파라미터 전달 차단
            if not required <= set(arguments) <= allowed:

                raise ValueError(
                    "Unexpected or missing arguments"
                )

            for value in arguments.values():

                if type(value) is not str:

                    raise ValueError(
                        "Invalid argument type"
                    )

            if name == "get_workout_history":

                validate_history_range(
                    arguments["start_date"],
                    arguments["end_date"],
                )

            elif name in {
                "get_weekly_plan",
                "get_weekly_progress",
            }:

                start = parse_date(
                    arguments["week_start"]
                )

                if start.weekday() != 0:

                    raise ValueError(
                        "Week must start on Monday"
                    )

        except (
            ValueError,
            TypeError,
            RecursionError,
        ):

            raise ToolExecutionError(
                "Invalid backend tool arguments"
            ) from None

        return dict(arguments)

    async def execute(self, name, arguments):

        validated = self.validate_arguments(
            name,
            arguments,
        )

        self._facade._require_owner()

        try:

            async with asyncio.timeout(TOOL_TIMEOUT):

                result = await self._handlers[name](
                    **validated
                )

        except TimeoutError:

            raise BarofitConnectionError(
                "Backend tool timed out"
            ) from None

        # 실행 종료 시에도 인증 유효성 확인
        self._facade._require_owner()

        return result


    async def _recommend_tomorrow(self):

        return await recommend_tomorrow(
            self._facade
        )

    async def _analyze_posture(self):

        return await analyze_posture(
            self._facade
        )

    async def _recommend_weekly(self):

        return await recommend_weekly(
            self._facade
        )
