import sqlite3

import pytest

from app.repositories.database import SQLiteDatabase

from app.repositories.session_repository import (
    SessionRepository,
)

from app.repositories.migrations import (
    migrate_usage_schema,
    migrate_idempotency_schema,
)

from app.repositories.ownership_migration import (
    migrate_ownership_schema,
)


@pytest.fixture
def database(tmp_path):

    return SQLiteDatabase(
        tmp_path / "ownership.db"
    )


def test_schema_version_four(database):

    assert migrate_ownership_schema(database) == 4

    assert database.health_check() == {
        "status": "ok",
        "schema_version": 4,
    }


def test_existing_session_preserved(database):

    repository = SessionRepository(database)

    sid = repository.create_session()["session_id"]

    repository.append_turn(
        sid,
        "기존 질문",
        "기존 답변",
    )

    before = repository.get_session(sid)

    messages = [
        message.model_dump(mode="json")
        for message in repository.get_messages(sid)
    ]

    migrate_ownership_schema(database)

    after = repository.get_session(sid)

    assert after.pop("user_id") == "mock-user"
    assert after == before

    assert [
        message.model_dump(mode="json")
        for message in repository.get_messages(sid)
    ] == messages


def test_migration_idempotent(database):

    migrate_ownership_schema(database)
    migrate_ownership_schema(database)

    with database.connection() as conn:

        columns = [
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(chat_sessions)"
            )
        ]

        assert columns.count("user_id") == 1


def test_schema_does_not_downgrade(database):

    migrate_ownership_schema(database)

    database.initialize()
    migrate_usage_schema(database)
    migrate_idempotency_schema(database)

    assert database.health_check()[
        "schema_version"
    ] == 4


def test_legacy_session_defaults_to_mock(database):

    migrate_ownership_schema(database)

    repository = SessionRepository(database)

    metadata = repository.create_session()

    assert metadata["user_id"] == "mock-user"


def test_ownership_is_immutable(database):

    migrate_ownership_schema(database)

    repository = SessionRepository(database)

    sid = repository.create_session()["session_id"]

    with pytest.raises(sqlite3.IntegrityError):

        with database.connection() as conn:

            conn.execute(
                """
                UPDATE chat_sessions
                SET user_id = ?
                WHERE session_id = ?
                """,
                ("another-user", sid),
            )

    assert repository.get_session(sid)[
        "user_id"
    ] == "mock-user"


def test_empty_owner_is_rejected(database):

    migrate_ownership_schema(database)

    with pytest.raises(sqlite3.IntegrityError):

        with database.connection() as conn:

            conn.execute("""
                INSERT INTO chat_sessions (
                    session_id,
                    created_at,
                    updated_at,
                    user_id
                )
                VALUES (
                    'test-session',
                    '2026-12-06T00:00:00Z',
                    '2026-12-06T00:00:00Z',
                    ''
                )
            """)


def test_owner_index_exists(database):

    migrate_ownership_schema(database)

    with database.connection() as conn:

        indexes = {
            row["name"]
            for row in conn.execute(
                "PRAGMA index_list(chat_sessions)"
            )
        }

        assert "idx_sessions_owner_updated" in indexes


def test_foreign_key_integrity(database):

    migrate_ownership_schema(database)

    with database.connection() as conn:

        assert not conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"


def test_legacy_repository_remains_compatible(database):

    migrate_ownership_schema(database)

    repository = SessionRepository(database)

    sid = repository.create_session()["session_id"]

    repository.append_turn(
        sid,
        "질문",
        "답변",
    )

    assert len(repository.get_messages(sid)) == 2

    assert repository.list_sessions()["total"] == 1

    repository.delete_session(sid)

    assert repository.list_sessions()["total"] == 0
