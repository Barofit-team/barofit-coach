from uuid import uuid4
from datetime import datetime
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.repositories.database import SQLiteDatabase

from app.repositories.ownership_migration import (
    migrate_ownership_schema,
)

from app.repositories.usage_repository import (
    UsageRepository,
    UsageRequestNotFoundError,
    UsageLimitExceededError,
)

from app.services.usage_service import UsageService


USER_A = str(uuid4())
USER_B = str(uuid4())

NOW = datetime(
    2026, 12, 6, 12, 0,
    tzinfo=ZoneInfo("Asia/Seoul"),
)


@pytest.fixture
def services(tmp_path):

    database = SQLiteDatabase(
        tmp_path / "usage_ownership.db"
    )

    migrate_ownership_schema(database)

    repository = UsageRepository(database)

    a = UsageService(
        repository,
        user_id=USER_A,
    )

    b = UsageService(
        repository,
        user_id=USER_B,
    )

    return repository, a, b


def test_independent_initial_usage(services):

    _, a, b = services

    assert a.get_status(NOW)["remaining"] == 5
    assert b.get_status(NOW)["remaining"] == 5


def test_reservation_owner(services):

    repository, a, _ = services

    rid = a.reserve("rest", NOW)

    assert repository.get_request(
        rid,
        user_id=USER_A,
    )["user_id"] == USER_A


def test_usage_isolation(services):

    _, a, b = services

    rid = a.reserve("rest", NOW)

    a.commit(rid)

    assert a.get_status(NOW)["used"] == 1
    assert b.get_status(NOW)["used"] == 0


def test_reservation_isolation(services):

    _, a, b = services

    a.reserve("rest", NOW)

    assert a.get_status(NOW)["reserved"] == 1
    assert b.get_status(NOW)["reserved"] == 0


def test_exhausted_user_does_not_block_other(services):

    _, a, b = services

    for _ in range(5):

        a.commit(
            a.reserve("rest", NOW)
        )

    with pytest.raises(UsageLimitExceededError):

        a.reserve("rest", NOW)

    assert b.get_status(NOW)["remaining"] == 5

    b.commit(
        b.reserve("rest", NOW)
    )

    assert b.get_status(NOW)["used"] == 1


def test_cross_user_reservation_read_blocked(services):

    repository, a, _ = services

    rid = a.reserve("rest", NOW)

    with pytest.raises(UsageRequestNotFoundError):

        repository.get_request(
            rid,
            user_id=USER_B,
        )


def test_cross_user_commit_blocked(services):

    repository, a, b = services

    rid = a.reserve("rest", NOW)

    with pytest.raises(UsageRequestNotFoundError):

        b.commit(rid)

    assert repository.get_request(
        rid
    )["status"] == "reserved"


def test_cross_user_release_blocked(services):

    repository, a, b = services

    rid = a.reserve("rest", NOW)

    with pytest.raises(UsageRequestNotFoundError):

        b.release(rid)

    assert repository.get_request(
        rid
    )["status"] == "reserved"


def test_cross_user_cleanup_blocked(services):

    repository, a, b = services

    rid = a.reserve("sse", NOW)

    assert b.release_if_reserved(rid) is False

    assert repository.get_request(
        rid
    )["status"] == "reserved"


def test_owner_cleanup(services):

    _, a, b = services

    rid = a.reserve("sse", NOW)

    assert a.release_if_reserved(rid) is True

    assert a.get_status(NOW)["remaining"] == 5
    assert b.get_status(NOW)["remaining"] == 5


def test_duplicate_cleanup_safe(services):

    _, a, _ = services

    rid = a.reserve("rest", NOW)

    assert a.release_if_reserved(rid) is True
    assert a.release_if_reserved(rid) is False


def test_committed_request_not_refunded(services):

    _, a, _ = services

    rid = a.reserve("rest", NOW)

    a.commit(rid)

    assert a.release_if_reserved(rid) is False
    assert a.get_status(NOW)["used"] == 1


def test_rest_sse_share_user_limit(services):

    _, a, b = services

    a.commit(a.reserve("rest", NOW))
    a.commit(a.reserve("sse", NOW))

    assert a.get_status(NOW)["used"] == 2
    assert b.get_status(NOW)["used"] == 0


def test_weekly_reset_isolated(services):

    _, a, b = services

    a.commit(a.reserve("rest", NOW))

    next_week = datetime(
        2026, 12, 7, 0, 0,
        tzinfo=ZoneInfo("Asia/Seoul"),
    )

    assert a.get_status(next_week)["used"] == 0
    assert b.get_status(next_week)["used"] == 0

    assert a.get_status(NOW)["used"] == 1


def test_concurrent_user_usage(services):

    _, a, b = services

    def reserve_and_commit(service):

        rid = service.reserve("rest", NOW)
        service.commit(rid)

    # 두 사용자의 요청을 동시에 처리
    with ThreadPoolExecutor(max_workers=10) as pool:

        futures = [
            pool.submit(reserve_and_commit, service)
            for service in [a, b] * 5
        ]

        for future in futures:
            future.result()

    assert a.get_status(NOW)["used"] == 5
    assert b.get_status(NOW)["used"] == 5

    assert a.get_status(NOW)["reserved"] == 0
    assert b.get_status(NOW)["reserved"] == 0


def test_user_identity_read_only(services):

    _, a, _ = services

    with pytest.raises(AttributeError):

        a.user_id = USER_B

    assert a.user_id == USER_A


def test_mock_user_remains_isolated(services):

    repository, a, b = services

    mock = UsageService(repository)

    mock.commit(
        mock.reserve("rest", NOW)
    )

    assert mock.get_status(NOW)["used"] == 1
    assert a.get_status(NOW)["used"] == 0
    assert b.get_status(NOW)["used"] == 0


@pytest.mark.parametrize(
    "user_id",
    ["", None, "invalid-user"],
)
def test_invalid_service_owner(services, user_id):

    repository, _, _ = services

    with pytest.raises(ValueError):

        UsageService(
            repository,
            user_id=user_id,
        )
