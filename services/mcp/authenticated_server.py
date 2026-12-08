from services.mcp.strict_server import (
    StrictAuthenticatedMCPServer,
)

from app.agent.tool_registry import ToolExecutionError

from app.clients.exceptions import (
    BarofitAPIError,
    BarofitAuthenticationError,
    BarofitPermissionError,
    BarofitConnectionError,
    BarofitNotFoundError,
)

from app.services.backend_coaching.executor import (
    BackendToolExecutor,
)

from services.mcp.auth_boundary import (
    MCPAuthBoundary,
)


def create_authenticated_server(
    executor: BackendToolExecutor,
    boundary: MCPAuthBoundary,
):

    boundary.verify()

    server = StrictAuthenticatedMCPServer(
        executor=executor,
        boundary=boundary,
        name="barofit-authenticated-coach",
        debug=False,
    )

    async def dispatch(name, arguments):

        try:

            boundary.verify()

            result = await executor.execute(
                name,
                arguments,
            )

            boundary.verify()

            return {
                "ok": True,
                "data": result,
            }

        except (
            BarofitAuthenticationError,
            BarofitPermissionError,
        ):

            return {
                "ok": False,
                "error": "AUTHORIZATION_FAILED",
            }

        except ToolExecutionError:

            return {
                "ok": False,
                "error": "INVALID_TOOL_ARGUMENTS",
            }

        except BarofitNotFoundError:

            return {
                "ok": False,
                "error": "RESOURCE_UNAVAILABLE",
            }

        except BarofitConnectionError:

            return {
                "ok": False,
                "error": "BACKEND_UNAVAILABLE",
            }

        except BarofitAPIError:

            return {
                "ok": False,
                "error": "BACKEND_REQUEST_FAILED",
            }

        except Exception:

            # 원본 예외 메시지 및 민감정보 반환 금지
            return {
                "ok": False,
                "error": "INTERNAL_TOOL_ERROR",
            }

    @server.tool()
    async def get_user_profile() -> dict:
        """현재 인증 사용자의 운동 프로필 조회."""

        return await dispatch(
            "get_user_profile",
            {},
        )

    @server.tool()
    async def get_exercise_catalog() -> dict:
        """운동 종목 및 자세 평가 지원 상태 조회."""

        return await dispatch(
            "get_exercise_catalog",
            {},
        )

    @server.tool()
    async def get_recommended_routines() -> dict:
        """현재 사용자의 맞춤 추천 루틴 조회."""

        return await dispatch(
            "get_recommended_routines",
            {},
        )

    @server.tool()
    async def get_weekly_plan(
        week_start: str,
    ) -> dict:
        """월요일 기준 주간 운동 계획 조회."""

        return await dispatch(
            "get_weekly_plan",
            {"week_start": week_start},
        )

    @server.tool()
    async def get_workout_history(
        start_date: str,
        end_date: str,
    ) -> dict:
        """최대 90일 범위의 운동 기록 조회."""

        return await dispatch(
            "get_workout_history",
            {
                "start_date": start_date,
                "end_date": end_date,
            },
        )

    @server.tool()
    async def get_weekly_progress(
        week_start: str,
    ) -> dict:
        """주간 운동 목표 및 수행 현황 조회."""

        return await dispatch(
            "get_weekly_progress",
            {"week_start": week_start},
        )

    @server.tool()
    async def get_tomorrow_coaching() -> dict:
        """내일 운동 루틴 추천."""

        return await dispatch(
            "get_tomorrow_coaching",
            {},
        )

    @server.tool()
    async def get_posture_coaching() -> dict:
        """최근 자세 평가 및 개선 대상 분석."""

        return await dispatch(
            "get_posture_coaching",
            {},
        )

    @server.tool()
    async def get_weekly_coaching() -> dict:
        """이번 주 운동 계획 초안 추천."""

        return await dispatch(
            "get_weekly_coaching",
            {},
        )

    return server
