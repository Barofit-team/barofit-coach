import time

from uuid import uuid4

import httpx
import pytest

from pydantic import SecretStr

from app.clients.secure_backend import SecureBackendClient

from app.clients.adapters.report import ReportAdapter

from app.clients.adapters.analytics import AnalyticsAdapter

from app.clients.exceptions import (
    BarofitAuthenticationError,
    BarofitNotFoundError,
)

from app.security.principal import AuthenticatedPrincipal

from app.security.credentials import BackendCredentials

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
async def test_authenticated_recent_scores(credentials):

    def handler(request):

        assert request.method == "GET"

        assert request.url.path == (
            "/api/v1/reports/recent-scores"
        )

        assert request.url.params["limit"] == "5"

        assert request.headers["Authorization"] == (
            f"Bearer {TOKEN}"
        )

        return httpx.Response(
            200,
            json={
                "weeklyWorkoutCount": 3,
                "recentScores": [],
            },
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, handler
        ) as client:

            result = await ReportAdapter(
                client
            ).get_recent_scores()

    assert result["weeklyWorkoutCount"] == 3
    assert TOKEN not in str(result)


@pytest.mark.asyncio
async def test_authenticated_exercise_scores(credentials):

    def handler(request):

        assert request.url.path == (
            "/api/v1/reports/exercises/push-up/scores"
        )

        assert request.headers["Authorization"] == (
            f"Bearer {TOKEN}"
        )

        return httpx.Response(200, json=[])

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, handler
        ) as client:

            result = await ReportAdapter(
                client
            ).get_exercise_scores("push-up")

    assert result["scores"] == []


@pytest.mark.asyncio
async def test_authenticated_analytics(credentials):

    def handler(request):

        assert request.url.path == (
            "/api/v1/statistics/weekly"
        )

        assert request.url.params["date"] == (
            "2026-12-09"
        )

        assert request.headers["Authorization"] == (
            f"Bearer {TOKEN}"
        )

        return httpx.Response(
            200,
            json={
                "sessionCount": 3,
                "totalDurationSeconds": 1800,
                "totalReps": 100,
            },
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, handler
        ) as client:

            result = await AnalyticsAdapter(
                client
            ).get_weekly_statistics("2026-12-09")

    assert result["sessionCount"] == 3
    assert result["startDate"] == "2026-12-07"
    assert result["endDate"] == "2026-12-13"


@pytest.mark.asyncio
async def test_missing_credentials(credentials):

    def handler(request):

        pytest.fail("Unauthenticated backend request")

    async with make_client(
        credentials, handler
    ) as client:

        with pytest.raises(BarofitAuthenticationError):

            await ReportAdapter(
                client
            ).get_recent_scores()


@pytest.mark.asyncio
async def test_report_404_no_generation(credentials):

    requests = []

    def handler(request):

        requests.append(request.method)

        return httpx.Response(
            404,
            json={
                "detail": "Report has not been generated",
            },
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, handler
        ) as client:

            with pytest.raises(BarofitNotFoundError):

                await ReportAdapter(
                    client
                ).get_generated_report(str(uuid4()))

    # GET 실패 후 POST 생성 요청을 보내지 않음
    assert requests == ["GET"]
