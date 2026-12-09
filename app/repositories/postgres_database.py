"""PostgreSQL (AWS RDS) database adapter compatible with SQLiteDatabase."""

from contextlib import contextmanager
import threading

try:
    import psycopg
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool
except ImportError:  # pragma: no cover - optional in SQLite-only local test env
    psycopg = None
    dict_row = None
    ConnectionPool = None


POSTGRES_SCHEMA_VERSION = 4

POSTGRES_INIT_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS chat_sessions (
        session_id TEXT PRIMARY KEY,
        title TEXT NOT NULL DEFAULT '새로운 대화',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        last_message TEXT NOT NULL DEFAULT '',
        message_count INTEGER NOT NULL DEFAULT 0
            CHECK (message_count >= 0),
        user_id TEXT NOT NULL DEFAULT 'mock-user'
            CHECK (
                length(trim(user_id)) > 0
                AND length(user_id) <= 128
            )
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chat_messages (
        message_id BIGSERIAL PRIMARY KEY,
        session_id TEXT NOT NULL
            REFERENCES chat_sessions(session_id)
            ON DELETE CASCADE,
        sequence INTEGER NOT NULL
            CHECK (sequence > 0),
        role TEXT NOT NULL
            CHECK (role IN ('user', 'assistant')),
        content TEXT NOT NULL,
        created_at TEXT NOT NULL,
        response_type TEXT NOT NULL DEFAULT 'text'
            CHECK (
                response_type IN (
                    'text',
                    'routine_recommendation'
                )
            ),
        recommended_routines TEXT NOT NULL DEFAULT '[]',
        UNIQUE (session_id, sequence)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_sessions_updated
    ON chat_sessions (updated_at DESC, session_id DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_sessions_owner_updated
    ON chat_sessions (user_id, updated_at DESC, session_id DESC)
    """,
    """
    CREATE TABLE IF NOT EXISTS chat_usage_requests (
        request_id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        week_start TEXT NOT NULL,
        channel TEXT NOT NULL
            CHECK (channel IN ('rest', 'sse')),
        status TEXT NOT NULL
            CHECK (status IN ('reserved', 'committed', 'released')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_usage_user_week_status
    ON chat_usage_requests (user_id, week_start, status)
    """,
    """
    CREATE TABLE IF NOT EXISTS chat_idempotency_requests (
        user_id TEXT NOT NULL,
        idempotency_key TEXT NOT NULL,
        request_hash TEXT NOT NULL
            CHECK (length(request_hash) = 64),
        attempt_id TEXT NOT NULL,
        status TEXT NOT NULL
            CHECK (status IN ('processing', 'completed', 'failed', 'deleted')),
        session_id TEXT
            REFERENCES chat_sessions(session_id)
            ON DELETE SET NULL,
        response_json TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (user_id, idempotency_key),
        CHECK (
            (status = 'completed' AND response_json IS NOT NULL)
            OR
            (status != 'completed' AND response_json IS NULL)
        )
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_idempotency_status_updated
    ON chat_idempotency_requests (status, updated_at)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_idempotency_session
    ON chat_idempotency_requests (session_id)
    """,
    """
    CREATE OR REPLACE FUNCTION fn_idempotency_session_delete()
    RETURNS TRIGGER AS $$
    BEGIN
        UPDATE chat_idempotency_requests
        SET status = 'deleted',
            response_json = NULL,
            updated_at = to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')
        WHERE session_id = OLD.session_id;
        RETURN OLD;
    END;
    $$ LANGUAGE plpgsql
    """,
    """
    DROP TRIGGER IF EXISTS trg_idempotency_session_delete ON chat_sessions
    """,
    """
    CREATE TRIGGER trg_idempotency_session_delete
    BEFORE DELETE ON chat_sessions
    FOR EACH ROW
    EXECUTE FUNCTION fn_idempotency_session_delete()
    """,
    """
    CREATE OR REPLACE FUNCTION fn_session_owner_immutable()
    RETURNS TRIGGER AS $$
    BEGIN
        IF NEW.user_id IS DISTINCT FROM OLD.user_id THEN
            RAISE EXCEPTION 'Session ownership is immutable';
        END IF;
        RETURN NEW;
    END;
    $$ LANGUAGE plpgsql
    """,
    """
    DROP TRIGGER IF EXISTS trg_session_owner_immutable ON chat_sessions
    """,
    """
    CREATE TRIGGER trg_session_owner_immutable
    BEFORE UPDATE OF user_id ON chat_sessions
    FOR EACH ROW
    EXECUTE FUNCTION fn_session_owner_immutable()
    """,
)


class HybridRow(dict):
    """Row supporting both column-name (row['col']) and positional (row[0]) lookup."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


def _hybrid_row_factory(cursor):
    if cursor.description is None:
        return None
    columns = [col.name for col in cursor.description]

    def make_row(values):
        return HybridRow(zip(columns, values))

    return make_row


def translate_qmark_to_pyformat(sql: str) -> str:
    """Convert SQLite '?' placeholders outside single-quoted literals to psycopg '%s'."""
    out = []
    in_single_quote = False
    i = 0
    length = len(sql)
    while i < length:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single_quote and i + 1 < length and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single_quote = not in_single_quote
        elif ch == "?" and not in_single_quote:
            out.append("%s")
        elif ch == "%":
            out.append("%%")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class _StaticCursor:
    def __init__(self, rows):
        self._rows = list(rows)
        self._index = 0
        self.rowcount = len(self._rows)

    def fetchone(self):
        if self._index >= len(self._rows):
            return None
        row = self._rows[self._index]
        self._index += 1
        return row

    def fetchall(self):
        remaining = self._rows[self._index:]
        self._index = len(self._rows)
        return remaining

    def __iter__(self):
        return iter(self.fetchall())


class _PgConnectionAdapter:
    """Adapts a psycopg connection to match the sqlite3.Connection subset used by repositories."""

    def __init__(self, raw_connection):
        self._conn = raw_connection

    def execute(self, sql: str, params=()):
        normalized = " ".join(sql.strip().split()).upper()

        if normalized == "BEGIN":
            return _StaticCursor([])

        if normalized == "BEGIN IMMEDIATE":
            # Transaction-scoped advisory lock mirrors SQLite's BEGIN IMMEDIATE serialization
            # safely across multiple EKS replicas without table locks or deadlocks.
            return self._conn.execute(
                "SELECT pg_advisory_xact_lock(hashtext('barofit_coach_write'))"
            )

        if normalized == "PRAGMA USER_VERSION":
            return _StaticCursor([HybridRow(user_version=POSTGRES_SCHEMA_VERSION)])

        if normalized.startswith("PRAGMA "):
            return _StaticCursor([])

        translated = translate_qmark_to_pyformat(sql)
        if params:
            return self._conn.execute(translated, tuple(params))
        return self._conn.execute(translated)

    def executemany(self, sql: str, seq_of_params):
        translated = translate_qmark_to_pyformat(sql)
        with self._conn.cursor() as cur:
            cur.executemany(translated, [tuple(p) for p in seq_of_params])
            return cur


class PostgresDatabase:
    dialect = "postgresql"

    def __init__(self, dsn: str, *, min_size: int = 1, max_size: int = 4):
        if not dsn or not dsn.strip():
            raise ValueError("PostgreSQL DSN must not be empty")
        self._dsn = dsn
        self._min_size = min_size
        self._max_size = max_size
        self._pool = None
        self._pool_lock = threading.Lock()
        self._initialized = False
        self._init_lock = threading.Lock()

    def _get_pool(self):
        if self._pool is None:
            with self._pool_lock:
                if self._pool is None:
                    if ConnectionPool is None:
                        raise RuntimeError(
                            "psycopg[binary,pool] is required for PostgreSQL mode"
                        )
                    self._pool = ConnectionPool(
                        conninfo=self._dsn,
                        min_size=self._min_size,
                        max_size=self._max_size,
                        kwargs={"row_factory": _hybrid_row_factory},
                        open=True,
                    )
        return self._pool

    @contextmanager
    def connection(self):
        pool = self._get_pool()
        with pool.connection() as raw_conn:
            with raw_conn.transaction():
                yield _PgConnectionAdapter(raw_conn)

    def initialize(self):
        if self._initialized:
            return
        with self._init_lock:
            if self._initialized:
                return
            with self.connection() as conn:
                conn.execute("BEGIN IMMEDIATE")
                for stmt in POSTGRES_INIT_STATEMENTS:
                    conn._conn.execute(stmt)
            self._initialized = True

    def health_check(self):
        with self.connection() as conn:
            row = conn.execute("SELECT 1 AS ok").fetchone()
            return {
                "status": "ok" if row and row[0] == 1 else "error",
                "schema_version": POSTGRES_SCHEMA_VERSION,
            }

    def close(self):
        with self._pool_lock:
            if self._pool is not None:
                self._pool.close()
                self._pool = None
