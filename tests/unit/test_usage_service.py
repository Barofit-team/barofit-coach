from datetime import datetime, timezone

import pytest

from app.repositories.database import SQLiteDatabase

from app.repositories.usage_repository import (
    UsageRepository,
)

from app.services.usage_policy import (
    get_week_window,
)

from app.services.usage_service import UsageService


@pytest.fixture
def service(tmp_path):

    return UsageService(
        UsageRepository(
            SQLiteDatabase(
                tmp_path / "service.db"
            )
        )
    )


def test_sunday_week_window():

    now = datetime.fromisoformat(
        "2026-12-06T23:59:59+09:00"
    )

    window = get_week_window(now)

    assert window.week_start == "2026-11-30"

    assert window.resets_at.isoformat() == (
        "2026-12-07T00:00:00+09:00"
    )


def test_monday_reset_window():

    now = datetime.fromisoformat(
        "2026-12-07T00:00:00+09:00"
    )

    window = get_week_window(now)

    assert window.week_start == "2026-12-07"

    assert window.resets_at.isoformat() == (
        "2026-12-14T00:00:00+09:00"
    )


def test_utc_to_kst_boundary():

    now = datetime(
        2026, 12, 6, 15, 0,
        tzinfo=timezone.utc,
    )

    assert get_week_window(now).week_start == (
        "2026-12-07"
    )


def test_naive_datetime_rejected():

    with pytest.raises(ValueError):

        get_week_window(
            datetime(2026, 12, 6)
        )


def test_year_boundary():

    now = datetime.fromisoformat(
        "2027-01-01T12:00:00+09:00"
    )

    window = get_week_window(now)

    assert window.week_start == "2026-12-28"

    assert window.resets_at.isoformat() == (
        "2027-01-04T00:00:00+09:00"
    )


def test_service_initial_status(service):

    status = service.get_status()

    assert status["limit"] == 5
    assert status["used"] == 0
    assert status["reserved"] == 0
    assert status["remaining"] == 5
    assert status["mock_mode"] is True


def test_service_reserve_and_commit(service):

    rid = service.reserve("rest")

    assert service.get_status()[
        "reserved"
    ] == 1

    service.commit(rid)

    assert service.get_status()[
        "used"
    ] == 1


def test_service_failed_request(service):

    rid = service.reserve("sse")

    service.release(rid)

    assert service.get_status()[
        "remaining"
    ] == 5


def test_service_weekly_reset(service):

    sunday = datetime.fromisoformat(
        "2026-12-06T23:59:59+09:00"
    )

    monday = datetime.fromisoformat(
        "2026-12-07T00:00:00+09:00"
    )

    for _ in range(5):

        rid = service.reserve(
            "rest",
            now=sunday,
        )

        service.commit(rid)

    assert service.get_status(
        now=sunday
    )["remaining"] == 0

    assert service.get_status(
        now=monday
    )["remaining"] == 5


def test_request_crossing_week_boundary(service):

    sunday = datetime.fromisoformat(
        "2026-12-06T23:59:59+09:00"
    )

    monday = datetime.fromisoformat(
        "2026-12-07T00:00:01+09:00"
    )

    rid = service.reserve(
        "sse",
        now=sunday,
    )

    service.commit(rid)

    assert service.get_status(
        now=sunday
    )["used"] == 1

    assert service.get_status(
        now=monday
    )["used"] == 0
