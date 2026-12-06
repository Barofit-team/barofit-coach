from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app.repositories.database import SQLiteDatabase

from app.repositories.session_repository import (
    SessionRepository,
)

from app.repositories.migrations import (
    migrate_usage_schema,
)

from app.repositories.usage_repository import (
    UsageRepository,
    UsageLimitExceededError,
    UsageRequestNotFoundError,
    UsageStateError,
)


USER = "mock-user"
WEEK = "2026-11-30"


@pytest.fixture
def repository(tmp_path):

    return UsageRepository(
        SQLiteDatabase(
            tmp_path / "usage.db"
        )
    )


def test_migration_preserves_chat_data(tmp_path):

    database = SQLiteDatabase(
        tmp_path / "migration.db"
    )

    sessions = SessionRepository(database)

    sid = sessions.create_session()["session_id"]

    sessions.append_turn(
        sid,
        "운동 추천",
        "코어 운동을 추천해요.",
    )

    assert database.health_check()[
        "schema_version"
    ] == 1

    assert migrate_usage_schema(database) == 2

    reopened = SessionRepository(database)

    assert database.health_check()[
        "schema_version"
    ] == 2

    assert len(reopened.get_messages(sid)) == 2


def test_migration_idempotent(repository):

    rid = repository.reserve(USER, WEEK, "rest")

    migrate_usage_schema(repository.database)

    assert repository.get_request(rid)[
        "status"
    ] == "reserved"


def test_initial_usage(repository):

    assert repository.get_usage(USER, WEEK) == {
        "limit": 5,
        "used": 0,
        "reserved": 0,
        "remaining": 5,
    }


def test_reserve(repository):

    rid = repository.reserve(USER, WEEK, "rest")

    usage = repository.get_usage(USER, WEEK)

    assert usage["reserved"] == 1
    assert usage["remaining"] == 4

    assert repository.get_request(rid)[
        "status"
    ] == "reserved"


def test_commit(repository):

    rid = repository.reserve(USER, WEEK, "rest")

    repository.commit(rid)

    usage = repository.get_usage(USER, WEEK)

    assert usage["used"] == 1
    assert usage["reserved"] == 0
    assert usage["remaining"] == 4


def test_release(repository):

    rid = repository.reserve(USER, WEEK, "sse")

    repository.release(rid)

    usage = repository.get_usage(USER, WEEK)

    assert usage["used"] == 0
    assert usage["reserved"] == 0
    assert usage["remaining"] == 5


def test_commit_is_idempotent(repository):

    rid = repository.reserve(USER, WEEK, "rest")

    assert repository.commit(rid) is True
    assert repository.commit(rid) is False

    assert repository.get_usage(USER, WEEK)[
        "used"
    ] == 1


def test_release_is_idempotent(repository):

    rid = repository.reserve(USER, WEEK, "sse")

    assert repository.release(rid) is True
    assert repository.release(rid) is False

    assert repository.get_usage(USER, WEEK)[
        "remaining"
    ] == 5


def test_committed_request_cannot_release(repository):

    rid = repository.reserve(USER, WEEK, "rest")

    repository.commit(rid)

    with pytest.raises(UsageStateError):

        repository.release(rid)


def test_released_request_cannot_commit(repository):

    rid = repository.reserve(USER, WEEK, "sse")

    repository.release(rid)

    with pytest.raises(UsageStateError):

        repository.commit(rid)


def test_missing_request(repository):

    with pytest.raises(UsageRequestNotFoundError):

        repository.commit("missing")


def test_weekly_limit(repository):

    for _ in range(5):

        rid = repository.reserve(
            USER,
            WEEK,
            "rest",
        )

        repository.commit(rid)

    with pytest.raises(UsageLimitExceededError):

        repository.reserve(USER, WEEK, "sse")


def test_reserved_requests_count_toward_limit(repository):

    for _ in range(5):

        repository.reserve(
            USER,
            WEEK,
            "sse",
        )

    with pytest.raises(UsageLimitExceededError):

        repository.reserve(USER, WEEK, "rest")


def test_shared_rest_sse_quota(repository):

    first = repository.reserve(
        USER,
        WEEK,
        "rest",
    )

    second = repository.reserve(
        USER,
        WEEK,
        "sse",
    )

    repository.commit(first)
    repository.commit(second)

    assert repository.get_usage(USER, WEEK)[
        "used"
    ] == 2


def test_user_isolation(repository):

    rid = repository.reserve(USER, WEEK, "rest")

    repository.commit(rid)

    assert repository.get_usage(
        "another-user",
        WEEK,
    )["remaining"] == 5


def test_week_isolation(repository):

    rid = repository.reserve(USER, WEEK, "rest")

    repository.commit(rid)

    assert repository.get_usage(
        USER,
        "2026-12-07",
    )["remaining"] == 5


def test_usage_persists_after_reopen(repository):

    rid = repository.reserve(USER, WEEK, "rest")

    repository.commit(rid)

    reopened = UsageRepository(
        SQLiteDatabase(
            repository.database.path
        )
    )

    assert reopened.get_usage(USER, WEEK)[
        "used"
    ] == 1


def test_delete_session_does_not_reset_usage(repository):

    sessions = SessionRepository(
        repository.database
    )

    sid = sessions.create_session()["session_id"]

    rid = repository.reserve(USER, WEEK, "rest")

    repository.commit(rid)

    sessions.delete_session(sid)

    assert repository.get_usage(USER, WEEK)[
        "used"
    ] == 1


def test_concurrent_reservations(repository):

    barrier = Barrier(10)

    def attempt(index):

        barrier.wait(timeout=10)

        try:

            repository.reserve(
                USER,
                WEEK,
                "rest" if index % 2 == 0 else "sse",
            )

            return True

        except UsageLimitExceededError:

            return False

    # 10개 동시 요청에서 최대 5개만 예약 성공
    with ThreadPoolExecutor(max_workers=10) as pool:

        results = list(
            pool.map(attempt, range(10))
        )

    assert results.count(True) == 5
    assert results.count(False) == 5

    usage = repository.get_usage(USER, WEEK)

    assert usage["reserved"] == 5
    assert usage["remaining"] == 0


def test_invalid_channel(repository):

    with pytest.raises(ValueError):

        repository.reserve(
            USER,
            WEEK,
            "invalid",
        )


def test_invalid_week_start(repository):

    with pytest.raises(ValueError):

        repository.reserve(
            USER,
            "2026-12-06",
            "rest",
        )
