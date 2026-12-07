import time
from uuid import uuid4

import httpx
import pytest

from pydantic import SecretStr

from app.clients.secure_backend import (
    SecureBackendClient,
)

from app.clients.adapters.identity import (
    IdentityAdapter,
)

from app.clients.adapters.routine import (
    RoutineAdapter,
)

from app.clients.exceptions import (
    BarofitAuthenticationError,
    BarofitPermissionError,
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


def make_profile(user_id):

    return {
        "id": user_id,
        "nickname": "테스트 사용자",
        "role": "USER",
        "isOnboarded": True,
        "profile": {
            "goal": "STRENGTH",
            "experienceLevel": "BEGINNER",
            "weeklyWorkoutDays": 4,
            "discomfortAreas": [],
            "coachingStyle": "FRIENDLY",
            "birthDate": "2001-01-01",
        },
    }


@pytest.mark.asyncio
async def test_authenticated_identity(credentials):

    def handler(request):

        assert request.url.path == "/api/v1/users/me"

        assert request.headers["Authorization"] == (
            f"Bearer {TOKEN}"
        )

        return httpx.Response(
            200,
            json=make_profile(
                credentials.user_id
            ),
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, handler
        ) as client:

            result = await IdentityAdapter(
                client
            ).get_user_profile()

    assert result["isOnboarded"] is True

    assert result["profile"]["weeklyWorkoutDays"] == 4

    assert credentials.user_id not in str(result)

    assert TOKEN not in str(result)

    assert "birthDate" not in result["profile"]


@pytest.mark.asyncio
async def test_identity_owner_mismatch(credentials):

    def handler(request):

        return httpx.Response(
            200,
            json=make_profile(
                str(uuid4())
            ),
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, handler
        ) as client:

            with pytest.raises(
                BarofitPermissionError
            ):

                await IdentityAdapter(
                    client
                ).get_user_profile()


@pytest.mark.asyncio
async def test_public_catalog_no_bearer(credentials):

    def handler(request):

        assert request.url.path == "/api/v1/exercises"

        assert "Authorization" not in request.headers

        return httpx.Response(
            200,
            json=[
                {
                    "id": "push_up",
                    "name": "푸시업",
                    "measurementType": "REPS",
                    "description": "설명",
                    "category": "UPPER_BODY",
                    "equipment": "NONE",
                    "assessmentStatus": "READY",
                }
            ],
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, handler
        ) as client:

            result = await RoutineAdapter(
                client
            ).get_exercise_catalog()

    assert result[0]["id"] == "push_up"


@pytest.mark.asyncio
async def test_missing_credentials_blocked(credentials):

    def handler(request):

        pytest.fail(
            "Unexpected backend request"
        )

    async with make_client(
        credentials, handler
    ) as client:

        with pytest.raises(
            BarofitAuthenticationError
        ):

            await IdentityAdapter(
                client
            ).get_user_profile()


@pytest.mark.asyncio
async def test_multiple_service_requests(credentials):

    requested = []

    def handler(request):

        requested.append(request.url.path)

        if request.url.path == "/api/v1/users/me":

            return httpx.Response(
                200,
                json=make_profile(
                    credentials.user_id
                ),
            )

        if request.url.path == "/api/v1/exercises":

            assert "Authorization" not in request.headers

            return httpx.Response(
                200, json=[]
            )

        pytest.fail("Unexpected endpoint")

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, handler
        ) as client:

            profile = await IdentityAdapter(
                client
            ).get_user_profile()

            catalog = await RoutineAdapter(
                client
            ).get_exercise_catalog()

    assert profile["isOnboarded"] is True

    assert catalog == []

    assert requested == [
        "/api/v1/users/me",
        "/api/v1/exercises",
    ]
