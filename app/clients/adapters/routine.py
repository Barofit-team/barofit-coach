from app.clients.adapters.routine_normalizer import (
    normalize_recommendations,
    normalize_weekly_plan,
    normalize_weekly_goal_progress,
)

from pydantic import ValidationError

from app.clients.backend_endpoints import (
    BackendEndpoint,
)

from app.clients.exceptions import (
    BarofitResponseError,
)

from app.clients.secure_backend import (
    SecureBackendClient,
)

from app.schemas.backend_routine import (
    ExerciseSummaryResponse,
)


MAX_CATALOG_ITEMS = 1000


def normalize_exercise_catalog(payload):

    if not isinstance(payload, list):

        raise BarofitResponseError(
            "Invalid exercise catalog",
            endpoint="exercise_catalog",
        )

    if len(payload) > MAX_CATALOG_ITEMS:

        raise BarofitResponseError(
            "Exercise catalog too large",
            endpoint="exercise_catalog",
        )

    result = []
    seen = set()

    for raw in payload:

        try:

            exercise = (
                ExerciseSummaryResponse.model_validate(
                    raw
                )
            )

        except ValidationError:

            raise BarofitResponseError(
                "Invalid exercise response",
                endpoint="exercise_catalog",
            ) from None

        if exercise.id in seen:

            raise BarofitResponseError(
                "Duplicate exercise identifier",
                endpoint="exercise_catalog",
            )

        seen.add(exercise.id)

        # 필요한 운동 데이터만 선별
        result.append({
            "id": exercise.id,
            "name": exercise.name,
            "measurementType": exercise.measurementType,
            "category": exercise.category,
            "equipment": exercise.equipment,
            "assessmentStatus": exercise.assessmentStatus,
        })

    return result


class RoutineAdapter:

    def __init__(
        self,
        client: SecureBackendClient,
    ):

        self.client = client

    async def get_exercise_catalog(self):

        payload = await self.client.get(
            BackendEndpoint.EXERCISE_CATALOG
        )

        return normalize_exercise_catalog(
            payload
        )

    async def get_recommended_routines(self):

        payload = await self.client.get(
            BackendEndpoint.ROUTINE_RECOMMENDATIONS
        )

        return normalize_recommendations(payload)

    async def get_weekly_plan(self, week_start):

        payload = await self.client.get(
            BackendEndpoint.WEEKLY_PLAN,
            query_params={"weekStart": week_start},
        )

        return normalize_weekly_plan(
            payload,
            expected_week_start=week_start,
        )

    async def get_weekly_goal_progress(self, week_start):

        payload = await self.client.get(
            BackendEndpoint.WEEKLY_GOAL_PROGRESS,
            query_params={"weekStart": week_start},
        )

        return normalize_weekly_goal_progress(
            payload,
            expected_week_start=week_start,
        )
