from uuid import uuid4

import pytest

from app.agent.persistent_session import (
    PersistentSessionManager,
)

from app.agent.session import (
    SessionNotFoundError,
)

from app.repositories.database import SQLiteDatabase

from app.repositories.session_repository import (
    SessionRepository,
)

from app.repositories.ownership_migration import (
    migrate_ownership_schema,
)


USER_A = str(uuid4())
USER_B = str(uuid4())


@pytest.fixture
def manager(tmp_path):

    database = SQLiteDatabase(
        tmp_path / "persistent_ownership.db"
    )

    migrate_ownership_schema(database)

    return PersistentSessionManager(
        SessionRepository(database)
    )


def test_owner_attached_to_session(manager):

    session = manager.create_session(
        user_id=USER_A
    )

    assert session.user_id == USER_A


def test_cached_session_isolation(manager):

    session = manager.create_session(
        user_id=USER_A
    )

    with pytest.raises(SessionNotFoundError):

        manager.get_session(
            session.session_id,
            user_id=USER_B,
        )


def test_uncached_session_isolation(manager):

    session = manager.create_session(
        user_id=USER_A
    )

    manager._sessions.clear()

    with pytest.raises(SessionNotFoundError):

        manager.get_session(
            session.session_id,
            user_id=USER_B,
        )


def test_history_isolation(manager):

    session = manager.create_session(
        user_id=USER_A
    )

    with pytest.raises(SessionNotFoundError):

        manager.get_history(
            session.session_id,
            user_id=USER_B,
        )


def test_description_isolation(manager):

    session = manager.create_session(
        user_id=USER_A
    )

    with pytest.raises(SessionNotFoundError):

        manager.describe_session(
            session.session_id,
            user_id=USER_B,
        )


def test_list_isolation(manager):

    manager.create_session(user_id=USER_A)
    manager.create_session(user_id=USER_B)

    assert manager.list_sessions(
        user_id=USER_A
    )["total"] == 1

    assert manager.list_sessions(
        user_id=USER_B
    )["total"] == 1


def test_append_isolation(manager):

    session = manager.create_session(
        user_id=USER_A
    )

    with pytest.raises(SessionNotFoundError):

        manager.append_turn(
            session,
            "질문",
            "답변",
            user_id=USER_B,
        )


def test_owner_append(manager):

    session = manager.create_session(
        user_id=USER_A
    )

    manager.append_turn(
        session,
        "질문",
        "답변",
        user_id=USER_A,
    )

    assert len(session.messages) == 2


def test_delete_isolation(manager):

    session = manager.create_session(
        user_id=USER_A
    )

    with pytest.raises(SessionNotFoundError):

        manager.delete_session(
            session.session_id,
            user_id=USER_B,
        )


@pytest.mark.asyncio
async def test_use_session_isolation(manager):

    session = manager.create_session(
        user_id=USER_A
    )

    with pytest.raises(SessionNotFoundError):

        async with manager.use_session(
            session.session_id,
            user_id=USER_B,
        ):
            pytest.fail("Unexpected session access")


@pytest.mark.asyncio
async def test_busy_state_not_exposed(manager):

    session = manager.create_session(
        user_id=USER_A
    )

    async with manager.use_session(
        session.session_id,
        user_id=USER_A,
    ):

        with pytest.raises(SessionNotFoundError):

            manager.delete_session(
                session.session_id,
                user_id=USER_B,
            )


def test_owner_preserved_after_cache_reload(manager):

    session = manager.create_session(
        user_id=USER_A
    )

    manager._sessions.clear()

    restored = manager.get_session(
        session.session_id,
        user_id=USER_A,
    )

    assert restored.user_id == USER_A
