from unittest.mock import AsyncMock

import pytest

from app.clients.adapters.analytics import (
    AnalyticsAdapter,
)

from app.clients.adapters.analytics_normalizer import (
    normalize_daily_statistics,
    normalize_statistics_summary,
    normalize_weekly_statistics,
)

from app.clients.backend_endpoints import BackendEndpoint

from app.clients.exceptions import (
    BarofitResponseError,
    BarofitConnectionError,
)


START = "2026-12-07"
END = "2026-12-13"


@pytest.fixture
def summary():

    return {
        "sessionCount": 3,
        "totalDurationSeconds": 1800,
        "totalReps": 100,
    }


@pytest.fixture
def daily():

    return [
        {
            "workoutDate": START,
            "sessionCount": 2,
            "totalDurationSeconds": 1200,
            "totalReps": 70,
        }
    ]


def test_summary(summary):

    result = normalize_statistics_summary(
        summary, START, END
    )

    assert result["sessionCount"] == 3
    assert result["totalDurationSeconds"] == 1800
    assert result["totalReps"] == 100


def test_source_preserved(summary):

    result = normalize_statistics_summary(
        summary, START, END
    )

    assert result["source"] == "analytics"

    assert result["aggregationMayBeDelayed"] is True


def test_no_fabricated_calories(summary):

    result = normalize_statistics_summary(
        summary, START, END
    )

    assert "estimatedKcal" not in result

    assert "postureScore" not in result


def test_zero_aggregation():

    result = normalize_statistics_summary(
        {
            "sessionCount": 0,
            "totalDurationSeconds": 0,
            "totalReps": 0,
        },
        START,
        END,
    )

    assert result["sessionCount"] == 0

    assert result["aggregationMayBeDelayed"] is True


@pytest.mark.parametrize(
    "field",
    [
        "sessionCount",
        "totalDurationSeconds",
        "totalReps",
    ],
)
def test_negative_values(summary, field):

    summary[field] = -1

    with pytest.raises(BarofitResponseError):

        normalize_statistics_summary(
            summary, START, END
        )


@pytest.mark.parametrize(
    "value",
    [True, "3", 3.5, None],
)
def test_invalid_statistic_type(summary, value):

    summary["sessionCount"] = value

    with pytest.raises(BarofitResponseError):

        normalize_statistics_summary(
            summary, START, END
        )


def test_daily_statistics(daily):

    result = normalize_daily_statistics(
        daily, START, END
    )

    assert len(result["days"]) == 1

    assert result["days"][0]["sessionCount"] == 2


def test_no_missing_date_fabrication(daily):

    result = normalize_daily_statistics(
        daily, START, END
    )

    assert len(result["days"]) == 1


def test_empty_daily_statistics():

    result = normalize_daily_statistics(
        [], START, END
    )

    assert result["days"] == []


def test_duplicate_date(daily):

    with pytest.raises(BarofitResponseError):

        normalize_daily_statistics(
            daily * 2, START, END
        )


def test_outside_period(daily):

    daily[0]["workoutDate"] = "2026-12-14"

    with pytest.raises(BarofitResponseError):

        normalize_daily_statistics(
            daily, START, END
        )


def test_daily_sorting(daily):

    daily.insert(
        0,
        {
            **daily[0],
            "workoutDate": END,
        },
    )

    result = normalize_daily_statistics(
        daily, START, END
    )

    assert [
        item["workoutDate"]
        for item in result["days"]
    ] == [START, END]


@pytest.mark.parametrize(
    "requested",
    [START, "2026-12-09", END],
)
def test_weekly_monday_to_sunday(
    summary,
    requested,
):

    result = normalize_weekly_statistics(
        summary, requested
    )

    assert result["startDate"] == START
    assert result["endDate"] == END


@pytest.mark.asyncio
async def test_daily_endpoint(daily):

    client = AsyncMock()
    client.get.return_value = daily

    await AnalyticsAdapter(
        client
    ).get_daily_statistics(START, END)

    client.get.assert_awaited_once_with(
        BackendEndpoint.STATISTICS_DAILY,
        query_params={
            "startDate": START,
            "endDate": END,
        },
    )


@pytest.mark.asyncio
async def test_summary_endpoint(summary):

    client = AsyncMock()
    client.get.return_value = summary

    await AnalyticsAdapter(
        client
    ).get_statistics_summary(START, END)

    client.get.assert_awaited_once_with(
        BackendEndpoint.STATISTICS_SUMMARY,
        query_params={
            "startDate": START,
            "endDate": END,
        },
    )


@pytest.mark.asyncio
async def test_weekly_endpoint(summary):

    client = AsyncMock()
    client.get.return_value = summary

    await AnalyticsAdapter(
        client
    ).get_weekly_statistics("2026-12-09")

    client.get.assert_awaited_once_with(
        BackendEndpoint.STATISTICS_WEEKLY,
        query_params={
            "date": "2026-12-09",
        },
    )


@pytest.mark.asyncio
async def test_invalid_range_no_request():

    client = AsyncMock()

    with pytest.raises(ValueError):

        await AnalyticsAdapter(
            client
        ).get_daily_statistics(END, START)

    client.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_mock_fallback():

    client = AsyncMock()

    client.get.side_effect = BarofitConnectionError(
        "Backend unavailable"
    )

    with pytest.raises(BarofitConnectionError):

        await AnalyticsAdapter(
            client
        ).get_weekly_statistics(START)
