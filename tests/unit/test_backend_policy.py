from datetime import date
from uuid import uuid4

import pytest

from app.clients.backend_endpoints import (
    BackendEndpoint,
    resolve_endpoint,
)

from app.clients.backend_policy import (
    normalize_backend_origin,
    validate_backend_origin,
)


ORIGIN = "https://gateway.barofit.test"


@pytest.mark.parametrize(
    "url",
    [
        "http://gateway.barofit.test",
        "https://user:password@gateway.barofit.test",
        "https://gateway.barofit.test/api",
        "https://gateway.barofit.test?token=test",
        "https://gateway.barofit.test#fragment",
        "https://gateway.barofit.test:8443",
        "https://gateway.barofit.test.",
        "https://gateway.barofit.test\\evil",
        " https://gateway.barofit.test",
        "https://gateway.barofit.test\n",
    ],
)
def test_invalid_backend_origins(url):

    with pytest.raises(ValueError):

        normalize_backend_origin(url)


def test_normalize_trusted_origin():

    assert normalize_backend_origin(
        ORIGIN + ":443/"
    ) == ORIGIN


@pytest.mark.parametrize(
    "url",
    [
        "https://untrusted.test",
        "https://gateway.barofit.test.evil.test",
        "https://evil-barofit.test",
    ],
)
def test_untrusted_origins(url):

    with pytest.raises(ValueError):

        validate_backend_origin(
            url,
            [ORIGIN],
        )


def test_trusted_origin():

    assert validate_backend_origin(
        ORIGIN,
        [ORIGIN],
    ) == ORIGIN


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://evil.test",
        "/api/v1/admin/identity/members",
        "/internal/workout-completions",
        "user_profile",
    ],
)
def test_arbitrary_endpoint_rejected(endpoint):

    with pytest.raises(ValueError):

        resolve_endpoint(endpoint)


def test_user_profile_path():

    path, params, spec = resolve_endpoint(
        BackendEndpoint.USER_PROFILE
    )

    assert path == "/api/v1/users/me"
    assert params == {}
    assert spec.public is False


def test_public_exercise_catalog():

    _, _, spec = resolve_endpoint(
        BackendEndpoint.EXERCISE_CATALOG
    )

    assert spec.public is True


def test_report_uuid_path():

    sid = str(uuid4())

    path, _, _ = resolve_endpoint(
        BackendEndpoint.REPORT_RESULT,
        path_params={"sessionId": sid},
    )

    assert path == (
        f"/api/v1/reports/sessions/{sid}/result"
    )


@pytest.mark.parametrize(
    "value",
    [
        "../admin",
        "https://evil.test",
        "%2e%2e",
        "invalid-uuid",
    ],
)
def test_path_injection_rejected(value):

    with pytest.raises(ValueError):

        resolve_endpoint(
            BackendEndpoint.REPORT_RESULT,
            path_params={"sessionId": value},
        )


def test_unexpected_user_id_rejected():

    with pytest.raises(ValueError):

        resolve_endpoint(
            BackendEndpoint.USER_PROFILE,
            query_params={
                "userId": str(uuid4()),
            },
        )


def test_missing_query_rejected():

    with pytest.raises(ValueError):

        resolve_endpoint(
            BackendEndpoint.WORKOUT_HISTORY
        )


def test_history_31_days_allowed():

    _, params, _ = resolve_endpoint(
        BackendEndpoint.WORKOUT_HISTORY,
        query_params={
            "startDate": "2026-12-01",
            "endDate": "2026-12-31",
        },
    )

    assert params["startDate"] == "2026-12-01"


def test_history_32_days_rejected():

    with pytest.raises(ValueError):

        resolve_endpoint(
            BackendEndpoint.WORKOUT_HISTORY,
            query_params={
                "startDate": "2026-11-30",
                "endDate": "2026-12-31",
            },
        )


def test_reverse_date_range_rejected():

    with pytest.raises(ValueError):

        resolve_endpoint(
            BackendEndpoint.WORKOUT_HISTORY,
            query_params={
                "startDate": "2026-12-31",
                "endDate": "2026-12-01",
            },
        )


def test_week_start_must_be_monday():

    with pytest.raises(ValueError):

        resolve_endpoint(
            BackendEndpoint.WEEKLY_PLAN,
            query_params={
                "weekStart": date(2026, 12, 8),
            },
        )


def test_valid_week_start():

    _, params, _ = resolve_endpoint(
        BackendEndpoint.WEEKLY_PLAN,
        query_params={
            "weekStart": date(2026, 12, 7),
        },
    )

    assert params["weekStart"] == "2026-12-07"


@pytest.mark.parametrize(
    "value",
    [0, -1, 21, True, "5"],
)
def test_invalid_report_limit(value):

    with pytest.raises(ValueError):

        resolve_endpoint(
            BackendEndpoint.REPORT_RECENT_SCORES,
            query_params={"limit": value},
        )


def test_valid_report_limit():

    _, params, _ = resolve_endpoint(
        BackendEndpoint.REPORT_RECENT_SCORES,
        query_params={"limit": 5},
    )

    assert params["limit"] == 5
