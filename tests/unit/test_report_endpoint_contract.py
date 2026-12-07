from uuid import uuid4

import pytest

from app.clients.backend_endpoints import (
    BackendEndpoint,
    resolve_endpoint,
)


@pytest.mark.parametrize(
    "exercise_id",
    ["pushup", "push-up", "push_up", "squat"],
)
def test_exercise_code_allowed(exercise_id):

    path, params, spec = resolve_endpoint(
        BackendEndpoint.REPORT_EXERCISE_SCORES,
        path_params={
            "exerciseId": exercise_id,
        },
        query_params={"limit": 3},
    )

    assert path == (
        f"/api/v1/reports/exercises/"
        f"{exercise_id}/scores"
    )

    assert params["limit"] == 3
    assert spec.response_type is list


@pytest.mark.parametrize(
    "exercise_id",
    [
        "../admin",
        "push/up",
        "%2fadmin",
        "PUSHUP",
        "push up",
        "pushup?userId=other",
        "",
        "a" * 51,
    ],
)
def test_exercise_code_rejected(exercise_id):

    with pytest.raises(ValueError):

        resolve_endpoint(
            BackendEndpoint.REPORT_EXERCISE_SCORES,
            path_params={
                "exerciseId": exercise_id,
            },
            query_params={"limit": 3},
        )


def test_summary_endpoint():

    sid = str(uuid4())

    path, _, spec = resolve_endpoint(
        BackendEndpoint.REPORT_SUMMARY,
        path_params={"sessionId": sid},
    )

    assert path == (
        f"/api/v1/reports/sessions/{sid}/summary"
    )

    assert spec.response_type is dict


def test_recent_score_response_type():

    _, _, spec = resolve_endpoint(
        BackendEndpoint.REPORT_RECENT_SCORES,
        query_params={"limit": 5},
    )

    assert spec.response_type is dict


def test_report_sets_response_type():

    _, _, spec = resolve_endpoint(
        BackendEndpoint.REPORT_SETS,
        path_params={
            "sessionId": str(uuid4()),
        },
    )

    assert spec.response_type is list
