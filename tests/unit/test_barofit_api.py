from datetime import date

import httpx
import pytest

from app.clients.barofit_api import BarofitAPIClient
from app.clients.factory import create_api_client
from app.clients.mock_transport import create_mock_transport
from app.clients.exceptions import (
    BarofitAPIError,
    BarofitAuthenticationError,
    BarofitPermissionError,
    BarofitNotFoundError,
    BarofitConnectionError,
    BarofitResponseError,
)


@pytest.mark.asyncio
async def test_get_user_profile():
    async with create_api_client() as client:
        result = await client.get_user_profile()

        assert result["isOnboarded"] is True
        assert result["profile"]["weeklyWorkoutDays"] == 3


@pytest.mark.asyncio
async def test_get_exercise_catalog():
    async with create_api_client() as client:
        result = await client.get_exercise_catalog()

        assert isinstance(result, list)
        assert len(result) == 3


@pytest.mark.asyncio
async def test_get_workout_history():
    async with create_api_client() as client:
        result = await client.get_workout_history(
            date(2026, 11, 23),
            date(2026, 12, 2),
        )

        assert isinstance(result, list)


@pytest.mark.asyncio
async def test_get_weekly_progress():
    async with create_api_client() as client:
        result = await client.get_weekly_progress(
            date(2026, 11, 30)
        )

        assert result["weekStart"] == "2026-11-30"
        assert result["weeklyGoal"] == 3
        assert result["completedCount"] == 0


@pytest.mark.asyncio
async def test_get_recommended_routines():
    async with create_api_client() as client:
        result = await client.get_recommended_routines()

        assert isinstance(result["recommendations"], list)


@pytest.mark.asyncio
async def test_get_weekly_plan():
    async with create_api_client() as client:
        result = await client.get_weekly_plan(
            date(2026, 11, 30)
        )

        assert result["weekStart"] == "2026-11-30"
        assert isinstance(result["days"], list)


@pytest.mark.asyncio
async def test_invalid_date_range():
    async with create_api_client() as client:
        with pytest.raises(ValueError):
            await client.get_workout_history(
                date(2026, 12, 2),
                date(2026, 11, 23),
            )


@pytest.mark.asyncio
async def test_missing_token():
    async with BarofitAPIClient(
        base_url="http://mock.barofit.invalid",
        transport=create_mock_transport(),
    ) as client:
        with pytest.raises(BarofitAuthenticationError):
            await client.get_user_profile()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status_code,exception_type",
    [
        (401, BarofitAuthenticationError),
        (403, BarofitPermissionError),
        (404, BarofitNotFoundError),
        (500, BarofitAPIError),
    ],
)
async def test_http_errors(status_code, exception_type):

    def handler(request):
        return httpx.Response(
            status_code,
            json={"message": "Test error"},
        )

    async with BarofitAPIClient(
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(exception_type):
            await client.get_user_profile()


@pytest.mark.asyncio
async def test_invalid_json():

    def handler(request):
        return httpx.Response(
            200,
            text="invalid json",
        )

    async with BarofitAPIClient(
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(BarofitResponseError):
            await client.get_user_profile()


@pytest.mark.asyncio
async def test_timeout():

    def handler(request):
        raise httpx.ReadTimeout(
            "Test timeout",
            request=request,
        )

    async with BarofitAPIClient(
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(BarofitConnectionError):
            await client.get_user_profile()


@pytest.mark.asyncio
async def test_invalid_response_structure():

    def handler(request):
        return httpx.Response(
            200,
            json=[],
        )

    async with BarofitAPIClient(
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(BarofitResponseError):
            await client.get_user_profile()
