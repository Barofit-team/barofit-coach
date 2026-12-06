from uuid import uuid4

import pytest

from app.repositories.database import SQLiteDatabase

from app.repositories.ownership_migration import (
    migrate_ownership_schema,
)

from app.repositories.session_repository import (
    SessionRepository,
    RepositorySessionNotFoundError,
)

from app.repositories.usage_repository import (
    UsageRepository,
    UsageStateError,
)

from app.repositories.ownership import (
    validate_owner_id,
)


USER_A = str(uuid4())
USER_B = str(uuid4())


@pytest.fixture
def repository(tmp_path):

    database = SQLiteDatabase(
        tmp_path / "ownership.db"
    )

    migrate_ownership_schema(database)

    return SessionRepository(database)


@pytest.fixture
def session_a(repository):

    return repository.create_session(
        user_id=USER_A
    )["session_id"]


def test_session_owner_saved(repository, session_a):

    assert repository.get_session(
        session_a,
        user_id=USER_A,
    )["user_id"] == USER_A


def test_other_owner_cannot_read(repository, session_a):

    with pytest.raises(
        RepositorySessionNotFoundError
    ):

        repository.get_session(
            session_a,
            user_id=USER_B,
        )


def test_other_owner_cannot_delete(repository, session_a):

    with pytest.raises(
        RepositorySessionNotFoundError
    ):

        repository.delete_session(
            session_a,
            user_id=USER_B,
        )

    assert repository.get_session(
        session_a,
        user_id=USER_A,
    )


def test_other_owner_cannot_read_messages(
    repository, session_a
):

    repository.append_turn(
        session_a,
        "개인 질문",
        "개인 답변",
        user_id=USER_A,
    )

    with pytest.raises(
        RepositorySessionNotFoundError
    ):

        repository.get_messages(
            session_a,
            user_id=USER_B,
        )


def test_other_owner_cannot_read_recent_messages(
    repository, session_a
):

    with pytest.raises(
        RepositorySessionNotFoundError
    ):

        repository.get_recent_messages(
            session_a,
            user_id=USER_B,
        )


def test_other_owner_cannot_append(
    repository, session_a
):

    with pytest.raises(
        RepositorySessionNotFoundError
    ):

        repository.append_turn(
            session_a,
            "다른 사용자 질문",
            "다른 사용자 답변",
            user_id=USER_B,
        )

    assert repository.get_messages(
        session_a,
        user_id=USER_A,
    ) == []


def test_session_list_isolation(repository):

    a = repository.create_session(
        user_id=USER_A
    )

    b = repository.create_session(
        user_id=USER_B
    )

    result_a = repository.list_sessions(
        user_id=USER_A
    )

    result_b = repository.list_sessions(
        user_id=USER_B
    )

    assert result_a["total"] == 1
    assert result_b["total"] == 1

    assert result_a["items"][0]["session_id"] == (
        a["session_id"]
    )

    assert result_b["items"][0]["session_id"] == (
        b["session_id"]
    )


def test_owner_can_append_and_read(
    repository, session_a
):

    repository.append_turn(
        session_a,
        "질문",
        "답변",
        user_id=USER_A,
    )

    assert len(
        repository.get_messages(
            session_a,
            user_id=USER_A,
        )
    ) == 2


def test_owner_can_delete(repository, session_a):

    repository.delete_session(
        session_a,
        user_id=USER_A,
    )

    assert repository.list_sessions(
        user_id=USER_A
    )["total"] == 0


def test_mock_cannot_read_authenticated_session(
    repository, session_a
):

    with pytest.raises(
        RepositorySessionNotFoundError
    ):

        repository.get_session(session_a)


def test_authenticated_user_cannot_read_mock_session(
    repository,
):

    sid = repository.create_session()["session_id"]

    with pytest.raises(
        RepositorySessionNotFoundError
    ):

        repository.get_session(
            sid,
            user_id=USER_A,
        )


def test_legacy_schema_rejects_authenticated_user(
    tmp_path,
):

    repository = SessionRepository(
        SQLiteDatabase(
            tmp_path / "legacy.db"
        )
    )

    with pytest.raises(RuntimeError):

        repository.create_session(
            user_id=USER_A
        )


def test_wrong_usage_owner_rolls_back(
    repository, session_a
):

    usage = UsageRepository(
        repository.database
    )

    request_id = usage.reserve(
        user_id=USER_B,
        week_start="2026-11-30",
        channel="rest",
    )

    with pytest.raises(UsageStateError):

        repository.append_turn(
            session_a,
            "질문",
            "답변",
            usage_request_id=request_id,
            user_id=USER_A,
        )

    assert repository.get_messages(
        session_a,
        user_id=USER_A,
    ) == []

    assert usage.get_request(
        request_id
    )["status"] == "reserved"


def test_wrong_idempotency_owner_rolls_back(
    repository, session_a
):

    with pytest.raises(
        ValueError,
        match="Idempotency ownership mismatch",
    ):

        repository.append_turn(
            session_a,
            "질문",
            "답변",
            idempotency_completion={
                "user_id": USER_B,
            },
            user_id=USER_A,
        )

    assert repository.get_messages(
        session_a,
        user_id=USER_A,
    ) == []


@pytest.mark.parametrize(
    "user_id",
    [
        "",
        None,
        "invalid-uuid",
        "another-user",
    ],
)
def test_invalid_owner_rejected(user_id):

    with pytest.raises(ValueError):

        validate_owner_id(user_id)
