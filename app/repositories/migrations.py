from app.repositories.database import SQLiteDatabase


USAGE_SCHEMA_VERSION = 2


USAGE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS chat_usage_requests (
    request_id TEXT PRIMARY KEY,

    user_id TEXT NOT NULL,

    week_start TEXT NOT NULL,

    channel TEXT NOT NULL
        CHECK (channel IN ('rest', 'sse')),

    status TEXT NOT NULL
        CHECK (
            status IN (
                'reserved',
                'committed',
                'released'
            )
        ),

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""


USAGE_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_usage_user_week_status
ON chat_usage_requests (
    user_id,
    week_start,
    status
)
"""


def migrate_usage_schema(database: SQLiteDatabase):

    # 기존 대화 테이블 초기화 및 버전 검증
    database.initialize()

    if getattr(database, "dialect", "sqlite") == "postgresql":
        return USAGE_SCHEMA_VERSION

    with database.connection() as connection:

        # 마이그레이션 전체를 하나의 트랜잭션으로 처리
        connection.execute("BEGIN IMMEDIATE")

        version = connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        if version not in (1, 2, 3, 4):
            raise RuntimeError(
                "Unsupported database schema version"
            )

        connection.execute(USAGE_TABLE_SQL)

        connection.execute(USAGE_INDEX_SQL)

        if version == 1:

            connection.execute(
                "PRAGMA user_version = 2"
            )

    return USAGE_SCHEMA_VERSION


IDEMPOTENCY_SCHEMA_VERSION = 3


IDEMPOTENCY_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS chat_idempotency_requests (
    user_id TEXT NOT NULL,

    idempotency_key TEXT NOT NULL,

    request_hash TEXT NOT NULL
        CHECK (length(request_hash) = 64),

    attempt_id TEXT NOT NULL,

    status TEXT NOT NULL
        CHECK (
            status IN (
                'processing',
                'completed',
                'failed',
                'deleted'
            )
        ),

    session_id TEXT,

    response_json TEXT,

    created_at TEXT NOT NULL,

    updated_at TEXT NOT NULL,

    PRIMARY KEY (user_id, idempotency_key),

    FOREIGN KEY (session_id)
        REFERENCES chat_sessions(session_id)
        ON DELETE SET NULL,

    CHECK (
        (
            status = 'completed'
            AND response_json IS NOT NULL
        )
        OR
        (
            status != 'completed'
            AND response_json IS NULL
        )
    )
)
"""


IDEMPOTENCY_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_idempotency_status_updated
ON chat_idempotency_requests (
    status,
    updated_at
)
"""


IDEMPOTENCY_SESSION_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_idempotency_session
ON chat_idempotency_requests (
    session_id
)
"""


IDEMPOTENCY_DELETE_TRIGGER_SQL = """
CREATE TRIGGER IF NOT EXISTS trg_idempotency_session_delete
BEFORE DELETE ON chat_sessions
BEGIN
    UPDATE chat_idempotency_requests
    SET status = 'deleted',
        response_json = NULL,
        updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
    WHERE session_id = OLD.session_id;
END
"""


def migrate_idempotency_schema(database: SQLiteDatabase):

    # Version 1 및 Version 2 기반 구조 보장
    migrate_usage_schema(database)

    if getattr(database, "dialect", "sqlite") == "postgresql":
        return IDEMPOTENCY_SCHEMA_VERSION

    with database.connection() as connection:

        connection.execute("BEGIN IMMEDIATE")

        version = connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        if version not in (2, 3, 4):

            raise RuntimeError(
                "Unsupported database schema version"
            )

        connection.execute(IDEMPOTENCY_TABLE_SQL)
        connection.execute(IDEMPOTENCY_INDEX_SQL)
        connection.execute(IDEMPOTENCY_SESSION_INDEX_SQL)
        connection.execute(IDEMPOTENCY_DELETE_TRIGGER_SQL)

        if version == 2:

            connection.execute(
                "PRAGMA user_version = 3"
            )

    return IDEMPOTENCY_SCHEMA_VERSION
