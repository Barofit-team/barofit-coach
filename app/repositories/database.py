import os
import sqlite3

from pathlib import Path
from contextlib import contextmanager

try:
    import psycopg as _psycopg
    DB_ERRORS = (sqlite3.Error, _psycopg.Error)
except ImportError:
    DB_ERRORS = (sqlite3.Error,)


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_DATABASE_PATH = (
    PROJECT_ROOT / "data" / "chat_history.db"
)

SCHEMA_VERSION = 1
SUPPORTED_SCHEMA_VERSIONS = (1, 2, 3, 4)


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS chat_sessions (
    session_id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '새로운 대화',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_message TEXT NOT NULL DEFAULT '',
    message_count INTEGER NOT NULL DEFAULT 0
        CHECK (message_count >= 0)
);

CREATE TABLE IF NOT EXISTS chat_messages (
    message_id INTEGER PRIMARY KEY AUTOINCREMENT,

    session_id TEXT NOT NULL,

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

    FOREIGN KEY (session_id)
        REFERENCES chat_sessions(session_id)
        ON DELETE CASCADE,

    UNIQUE (session_id, sequence)
);

CREATE INDEX IF NOT EXISTS idx_sessions_updated
ON chat_sessions (
    updated_at DESC,
    session_id DESC
);
"""


class SQLiteDatabase:
    dialect = "sqlite"

    def __init__(self, database_path=None):

        self.path = Path(
            database_path or DEFAULT_DATABASE_PATH
        ).expanduser().resolve()

    def prepare_path(self):

        # 신규 DB 디렉터리와 파일의 접근 권한 제한
        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
            mode=0o700,
        )

        descriptor = os.open(
            self.path,
            os.O_CREAT | os.O_RDWR,
            0o600,
        )

        os.close(descriptor)

        os.chmod(self.path, 0o600)

    @contextmanager
    def connection(self):

        connection = sqlite3.connect(
            str(self.path),
            timeout=5.0,
        )

        connection.row_factory = sqlite3.Row

        try:

            # 연결마다 외래키 검증 활성화
            connection.execute(
                "PRAGMA foreign_keys = ON"
            )

            connection.execute(
                "PRAGMA busy_timeout = 5000"
            )

            with connection:
                yield connection

        finally:

            connection.close()

    def initialize(self):

        self.prepare_path()

        with self.connection() as connection:

            version = connection.execute(
                "PRAGMA user_version"
            ).fetchone()[0]

            if version not in (0, *SUPPORTED_SCHEMA_VERSIONS):
                raise RuntimeError(
                    "Unsupported database schema version"
                )

            connection.execute(
                "PRAGMA journal_mode = WAL"
            )

            # 쓰기 잠금 내부에서 현재 스키마 버전 확인
            connection.execute("BEGIN IMMEDIATE")

            version = connection.execute(
                "PRAGMA user_version"
            ).fetchone()[0]

            if version not in (0, *SUPPORTED_SCHEMA_VERSIONS):
                raise RuntimeError(
                    "Unsupported database schema version"
                )

            for statement in SCHEMA_SQL.split(";"):
                if statement.strip():
                    connection.execute(statement)

            if version == 0:
                connection.execute(
                    f"PRAGMA user_version = {SCHEMA_VERSION}"
                )

    def health_check(self):

        with self.connection() as connection:

            integrity = connection.execute(
                "PRAGMA quick_check"
            ).fetchone()[0]

            version = connection.execute(
                "PRAGMA user_version"
            ).fetchone()[0]

            return {
                "status": (
                    "ok"
                    if integrity == "ok"
                    and version in SUPPORTED_SCHEMA_VERSIONS
                    else "error"
                ),
                "schema_version": version,
            }
