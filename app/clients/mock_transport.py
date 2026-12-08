import copy
import json
from pathlib import Path

import httpx


DEFAULT_FIXTURE_PATH = (
    Path(__file__).resolve().parents[2]
    / "tests"
    / "fixtures"
    / "barofit_mock.json"
)


def create_mock_transport(
    fixture_path: Path | None = None,
) -> httpx.MockTransport:

    path = fixture_path or DEFAULT_FIXTURE_PATH

    with path.open(encoding="utf-8") as file:
        fixtures = json.load(file)

    routes = {
        "/api/v1/users/me": "user_profile",
        "/api/v1/exercises": "exercise_catalog",
        "/api/v1/workout-sessions/history": "workout_history",
        "/api/v1/workout-plans/weekly-progress": "weekly_progress",
        "/api/v1/routine-templates/recommendations": "recommended_routines",
        "/api/v1/workout-plans": "weekly_plan",
    }

    def handler(request: httpx.Request) -> httpx.Response:

        if request.method != "GET":
            return httpx.Response(
                405,
                json={"message": "Method not allowed"},
            )

        if request.headers.get("Authorization") != "Bearer mock-token":
            return httpx.Response(
                401,
                json={"message": "Unauthorized"},
            )

        endpoint = request.url.path

        if endpoint not in routes:
            return httpx.Response(
                404,
                json={"message": "Endpoint not found"},
            )

        data = copy.deepcopy(fixtures[routes[endpoint]])

        if endpoint == "/api/v1/workout-sessions/history":
            if not all(
                key in request.url.params
                for key in ("startDate", "endDate")
            ):
                return httpx.Response(
                    400,
                    json={"message": "Date range required"},
                )

        if endpoint in (
            "/api/v1/workout-plans",
            "/api/v1/workout-plans/weekly-progress",
        ):
            week_start = request.url.params.get("weekStart")

            if not week_start:
                return httpx.Response(
                    400,
                    json={"message": "weekStart required"},
                )

            data["weekStart"] = week_start

        return httpx.Response(
            200,
            json=data,
        )

    return httpx.MockTransport(handler)
