from app.repositories.database import SQLiteDatabase

from app.repositories.migrations import (
    migrate_idempotency_schema,
)


OWNERSHIP_SCHEMA_VERSION = 4
LEGACY_USER_ID = "mock-user"


def migrate_ownership_schema(database: SQLiteDatabase):

    # 기존 Version 1~3 구조 보장
    migrate_idempotency_schema(database)

    if getattr(database, "dialect", "sqlite") == "postgresql":
        return OWNERSHIP_SCHEMA_VERSION

    with database.connection() as conn:

        conn.execute("BEGIN IMMEDIATE")

        version = conn.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        if version not in (3, 4):
            raise RuntimeError(
                "Unsupported ownership schema version"
            )

        columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(chat_sessions)"
            )
        }

        if version == 3:

            if "user_id" in columns:
                raise RuntimeError(
                    "Unexpected ownership column"
                )

            # 기존 Mock 대화의 소유권 유지
            conn.execute("""
                ALTER TABLE chat_sessions
                ADD COLUMN user_id TEXT NOT NULL
                DEFAULT 'mock-user'
                CHECK (
                    length(trim(user_id)) > 0
                    AND length(user_id) <= 128
                )
            """)

        elif "user_id" not in columns:

            raise RuntimeError(
                "Missing ownership column"
            )

        # 사용자별 대화 목록 조회 인덱스
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_sessions_owner_updated
            ON chat_sessions (
                user_id,
                updated_at DESC,
                session_id DESC
            )
        """)

        # 생성된 세션의 소유권 변경 금지
        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS trg_session_owner_immutable
            BEFORE UPDATE OF user_id ON chat_sessions
            WHEN NEW.user_id != OLD.user_id
            BEGIN
                SELECT RAISE(
                    ABORT,
                    'Session ownership is immutable'
                );
            END
        """)

        conn.execute(
            "PRAGMA user_version = 4"
        )

    return OWNERSHIP_SCHEMA_VERSION
