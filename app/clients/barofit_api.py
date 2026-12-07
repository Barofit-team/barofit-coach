from datetime import date
from typing import Any

import httpx

from app.config import get_settings
from app.clients.exceptions import (
    BarofitAPIError,
    BarofitAuthenticationError,
    BarofitPermissionError,
    BarofitNotFoundError,
    BarofitConnectionError,
    BarofitResponseError,
)


class BarofitAPIClient:
    def __init__(
        self,
        access_token: str | None = None,
        base_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        settings = get_settings()

        self.base_url = (
            base_url or settings.barofit_api_base_url
        ).rstrip("/")

        self.timeout = settings.api_timeout

        headers = {
            "Accept": "application/json",
        }

        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"

        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout,
            headers=headers,
            transport=transport,
            follow_redirects=False,
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        await self.close()

    async def close(self):
        await self._client.aclose()

    async def _request(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
        expected_type: type = dict,
    ):
        try:
            response = await self._client.get(
                endpoint,
                params=params,
            )

        except httpx.TimeoutException as exc:
            raise BarofitConnectionError(
                "Backend request timed out",
                endpoint=endpoint,
            ) from exc

        except httpx.RequestError as exc:
            raise BarofitConnectionError(
                "Backend connection failed",
                endpoint=endpoint,
            ) from exc

        status = response.status_code

        if status == 401:
            raise BarofitAuthenticationError(
                "Authentication required or token expired",
                status_code=status,
                endpoint=endpoint,
            )

        if status == 403:
            raise BarofitPermissionError(
                "Permission denied",
                status_code=status,
                endpoint=endpoint,
            )

        if status == 404:
            raise BarofitNotFoundError(
                "Requested resource not found",
                status_code=status,
                endpoint=endpoint,
            )

        if not response.is_success:
            raise BarofitAPIError(
                f"Backend returned HTTP {status}",
                status_code=status,
                endpoint=endpoint,
            )

        try:
            data = response.json()

        except ValueError as exc:
            raise BarofitResponseError(
                "Invalid JSON response",
                status_code=status,
                endpoint=endpoint,
            ) from exc

        if not isinstance(data, expected_type):
            raise BarofitResponseError(
                "Unexpected response structure",
                status_code=status,
                endpoint=endpoint,
            )

        return data

    async def get_user_profile(self) -> dict:
        return await self._request(
            "/api/v1/users/me",
        )

    async def get_exercise_catalog(self) -> list:
        return await self._request(
            "/api/v1/exercises",
            expected_type=list,
        )

    async def get_workout_history(
        self,
        start_date: date,
        end_date: date,
    ) -> list:

        if start_date > end_date:
            raise ValueError(
                "start_date must not be after end_date"
            )

        return await self._request(
            "/api/v1/workout-sessions/history",
            params={
                "startDate": start_date.isoformat(),
                "endDate": end_date.isoformat(),
            },
            expected_type=list,
        )

    async def get_weekly_progress(
        self,
        week_start: date,
    ) -> dict:

        return await self._request(
            "/api/v1/workout-plans/weekly-progress",
            params={
                "weekStart": week_start.isoformat(),
            },
        )

    async def get_recommended_routines(self) -> dict:
        return await self._request(
            "/api/v1/routine-templates/recommendations",
        )

    async def get_weekly_plan(
        self,
        week_start: date,
    ) -> dict:

        return await self._request(
            "/api/v1/workout-plans",
            params={
                "weekStart": week_start.isoformat(),
            },
        )
