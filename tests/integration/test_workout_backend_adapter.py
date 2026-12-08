import time
from uuid import uuid4

import httpx
import pytest

from pydantic import SecretStr

from app.clients.secure_backend import (
    SecureBackendClient,
)

from app.clients.adapters.workout import (
    WorkoutAdapter,
)

from app.security.principal import (
    AuthenticatedPrincipal,
)

from app.security.credentials import (
    BackendCredentials,
)

from app.security.credential_context import (
    bind_backend_credentials,
)


ORIGIN = "https://gateway.barofit.test"

TOKEN = "test-header.test-payload.test-signature"


@pytest.fixture
def credentials():

    now = int(time.time())

    return BackendCredentials(
        principal=AuthenticatedPrincipal(
            user_id=uuid4(),
            role="USER",
            token_id=uuid4(),
            issued_at=now,
            expires_at=now + 900,
        ),
        access_token=SecretStr(TOKEN),
    )


def make_client(credentials, handler):

    return SecureBackendClient(
        base_url=ORIGIN,
        trusted_origins=[ORIGIN],
        user_id=credentials.user_id,
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.asyncio
async def test_authenticated_history(credentials):

    def handler(request):

        assert request.method == "GET"

        assert request.url.path == (
            "/api/v1/workout-sessions/history"
        )

        assert request.headers["Authorization"] == (
            f"Bearer {TOKEN}"
        )

        assert dict(request.url.params) == {
            "startDate": "2026-12-01",
            "endDate": "2026-12-07",
        }

        return httpx.Response(
            200,
            json=[],
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, handler
        ) as client:

            result = await WorkoutAdapter(
                client
            ).get_workout_history(
                "2026-12-01",
                "2026-12-07",
            )

    assert result == []


@pytest.mark.asyncio
async def test_authenticated_weekly_progress(
    credentials,
):

    def handler(request):

        assert request.url.path == (
            "/api/v1/workout-sessions/weekly-progress"
        )

        assert request.headers["Authorization"] == (
            f"Bearer {TOKEN}"
        )

        assert request.url.params["weekStart"] == (
            "2026-12-07"
        )

        return httpx.Response(
            200,
            json={
                "weekStart": "2026-12-07",
                "completedDates": [
                    "2026-12-07",
                ],
            },
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, handler
        ) as client:

            result = await WorkoutAdapter(
                client
            ).get_weekly_progress(
                "2026-12-07"
            )

    assert result["completedDays"] == 1
    assert TOKEN not in str(result)
