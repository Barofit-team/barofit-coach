from dataclasses import dataclass
from types import MappingProxyType
from enum import Enum
from uuid import UUID
import re
from datetime import date


class BackendEndpoint(str, Enum):

    USER_PROFILE = "user_profile"

    EXERCISE_CATALOG = "exercise_catalog"
    ROUTINE_RECOMMENDATIONS = "routine_recommendations"

    WORKOUT_HISTORY = "workout_history"
    WORKOUT_WEEKLY_PROGRESS = "workout_weekly_progress"

    WEEKLY_PLAN = "weekly_plan"
    WEEKLY_GOAL_PROGRESS = "weekly_goal_progress"

    REPORT_RESULT = "report_result"
    REPORT_SUMMARY = "report_summary"
    REPORT_GENERATED = "report_generated"
    REPORT_SETS = "report_sets"
    REPORT_RECENT_SCORES = "report_recent_scores"
    REPORT_EXERCISE_SCORES = "report_exercise_scores"

    STATISTICS_WEEKLY = "statistics_weekly"
    STATISTICS_DAILY = "statistics_daily"
    STATISTICS_SUMMARY = "statistics_summary"


@dataclass(frozen=True)
class EndpointSpec:

    path: str

    response_type: type | tuple

    query_fields: tuple[str, ...] = ()

    path_fields: tuple[str, ...] = ()

    public: bool = False


ENDPOINTS = MappingProxyType({

    BackendEndpoint.USER_PROFILE: EndpointSpec(
        "/api/v1/users/me",
        dict,
    ),

    BackendEndpoint.EXERCISE_CATALOG: EndpointSpec(
        "/api/v1/exercises",
        list,
        public=True,
    ),

    BackendEndpoint.ROUTINE_RECOMMENDATIONS: EndpointSpec(
        "/api/v1/routine-templates/recommendations",
        dict,
    ),

    BackendEndpoint.WORKOUT_HISTORY: EndpointSpec(
        "/api/v1/workout-sessions/history",
        list,
        query_fields=("startDate", "endDate"),
    ),

    BackendEndpoint.WORKOUT_WEEKLY_PROGRESS: EndpointSpec(
        "/api/v1/workout-sessions/weekly-progress",
        dict,
        query_fields=("weekStart",),
    ),

    BackendEndpoint.WEEKLY_PLAN: EndpointSpec(
        "/api/v1/workout-plans",
        dict,
        query_fields=("weekStart",),
    ),

    BackendEndpoint.WEEKLY_GOAL_PROGRESS: EndpointSpec(
        "/api/v1/workout-plans/weekly-progress",
        dict,
        query_fields=("weekStart",),
    ),

    BackendEndpoint.REPORT_RESULT: EndpointSpec(
        "/api/v1/reports/sessions/{sessionId}/result",
        dict,
        path_fields=("sessionId",),
    ),

    BackendEndpoint.REPORT_SUMMARY: EndpointSpec(
        "/api/v1/reports/sessions/{sessionId}/summary",
        dict,
        path_fields=("sessionId",),
    ),

    BackendEndpoint.REPORT_GENERATED: EndpointSpec(
        "/api/v1/reports/sessions/{sessionId}/generated",
        dict,
        path_fields=("sessionId",),
    ),

    BackendEndpoint.REPORT_SETS: EndpointSpec(
        "/api/v1/reports/sessions/{sessionId}/sets",
        list,
        path_fields=("sessionId",),
    ),

    BackendEndpoint.REPORT_RECENT_SCORES: EndpointSpec(
        "/api/v1/reports/recent-scores",
        dict,
        query_fields=("limit",),
    ),

    BackendEndpoint.REPORT_EXERCISE_SCORES: EndpointSpec(
        "/api/v1/reports/exercises/{exerciseId}/scores",
        list,
        query_fields=("limit",),
        path_fields=("exerciseId",),
    ),

    BackendEndpoint.STATISTICS_WEEKLY: EndpointSpec(
        "/api/v1/statistics/weekly",
        dict,
        query_fields=("date",),
    ),

    BackendEndpoint.STATISTICS_DAILY: EndpointSpec(
        "/api/v1/statistics/daily",
        list,
        query_fields=("startDate", "endDate"),
    ),

    BackendEndpoint.STATISTICS_SUMMARY: EndpointSpec(
        "/api/v1/statistics/summary",
        dict,
        query_fields=("startDate", "endDate"),
    ),
})


def resolve_endpoint(
    endpoint,
    *,
    path_params=None,
    query_params=None,
):

    if not isinstance(endpoint, BackendEndpoint):

        raise ValueError("Unsupported backend endpoint")

    spec = ENDPOINTS[endpoint]

    path_params = path_params or {}
    query_params = query_params or {}

    if set(path_params) != set(spec.path_fields):

        raise ValueError("Invalid path parameters")

    if set(query_params) != set(spec.query_fields):

        raise ValueError("Invalid query parameters")

    normalized_path = {}

    # 동적 경로는 UUID만 허용
    for key, value in path_params.items():

        # 운동 종목 ID는 UUID가 아닌 카탈로그 코드
        if key == "exerciseId":

            if (
                not isinstance(value, str)
                or re.fullmatch(
                    r"[a-z][a-z0-9_-]{0,49}",
                    value,
                ) is None
            ):
                raise ValueError(
                    "Invalid exercise identifier"
                )

            normalized_path[key] = value
            continue

        try:

            normalized = str(UUID(str(value)))

        except (ValueError, TypeError, AttributeError):

            raise ValueError(
                "Invalid resource identifier"
            ) from None

        if normalized != str(value):

            raise ValueError(
                "Non-canonical resource identifier"
            )

        normalized_path[key] = normalized

    normalized_query = {}

    for key, value in query_params.items():

        if key == "limit":

            if type(value) is not int or not 1 <= value <= 20:

                raise ValueError("Invalid result limit")

            normalized_query[key] = value

        else:

            # 날짜 파라미터의 형식 제한
            if type(value) is date:

                parsed = value

            elif isinstance(value, str):

                try:

                    parsed = date.fromisoformat(value)

                except ValueError:

                    raise ValueError(
                        "Invalid date parameter"
                    ) from None

                if parsed.isoformat() != value:

                    raise ValueError(
                        "Invalid date format"
                    )

            else:

                raise ValueError("Invalid date parameter")

            if key == "weekStart" and parsed.weekday() != 0:

                raise ValueError(
                    "weekStart must be Monday"
                )

            normalized_query[key] = parsed.isoformat()

    if "startDate" in normalized_query:

        start = date.fromisoformat(
            normalized_query["startDate"]
        )

        end = date.fromisoformat(
            normalized_query["endDate"]
        )

        if start > end:

            raise ValueError("Invalid date range")

        days = (end - start).days + 1

        if endpoint == BackendEndpoint.WORKOUT_HISTORY:

            if days > 31:

                raise ValueError(
                    "Workout history cannot exceed 31 days"
                )

        elif days > 90:

            raise ValueError(
                "Date range cannot exceed 90 days"
            )

    return (
        spec.path.format(**normalized_path),
        normalized_query,
        spec,
    )
