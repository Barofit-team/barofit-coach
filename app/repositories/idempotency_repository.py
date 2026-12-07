import json

from app.repositories.ownership import (
    has_ownership_schema,
    find_owned_session,
)

from datetime import datetime, timezone
from uuid import uuid4

from app.repositories.database import SQLiteDatabase

from app.repositories.migrations import (
    migrate_idempotency_schema,
)


class IdempotencyConflictError(RuntimeError):
    pass


class IdempotencyStateError(RuntimeError):
    pass


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class IdempotencyRepository:

    def __init__(self, database=None):

        self.database = database or SQLiteDatabase()

        migrate_idempotency_schema(self.database)

    @staticmethod
    def _find(connection, user_id, key):

        return connection.execute(
            """
            SELECT *
            FROM chat_idempotency_requests
            WHERE user_id = ?
              AND idempotency_key = ?
            """,
            (user_id, key),
        ).fetchone()

    def get_request(self, user_id, key):

        with self.database.connection() as conn:

            row = self._find(
                conn, user_id, key
            )

            return dict(row) if row else None

    def begin(self, user_id, key, request_hash):

        attempt_id = str(uuid4())
        timestamp = utc_now()

        with self.database.connection() as conn:

            # 동일 키의 동시 실행 방지
            conn.execute("BEGIN IMMEDIATE")

            row = self._find(
                conn, user_id, key
            )

            if row is None:

                conn.execute(
                    """
                    INSERT INTO chat_idempotency_requests (
                        user_id,
                        idempotency_key,
                        request_hash,
                        attempt_id,
                        status,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, 'processing', ?, ?)
                    """,
                    (
                        user_id,
                        key,
                        request_hash,
                        attempt_id,
                        timestamp,
                        timestamp,
                    ),
                )

                return {
                    "action": "execute",
                    "attempt_id": attempt_id,
                }

            if has_ownership_schema(conn):

                if row["session_id"] is not None:

                    if find_owned_session(
                        conn,
                        row["session_id"],
                        user_id,
                    ) is None:

                        raise IdempotencyStateError(
                            "Session ownership mismatch"
                        )

            if row["request_hash"] != request_hash:

                raise IdempotencyConflictError(
                    "Request fingerprint mismatch"
                )

            if row["status"] == "completed":

                response = json.loads(
                    row["response_json"]
                )

                if has_ownership_schema(conn):

                    if (
                        row["session_id"] is None
                        or str(response.get("session_id"))
                        != row["session_id"]
                    ):

                        raise IdempotencyStateError(
                            "Invalid stored response"
                        )

                return {
                    "action": "replay",
                    "response": response,
                }

            if row["status"] == "processing":

                return {
                    "action": "in_progress",
                }

            if row["status"] == "deleted":

                return {
                    "action": "deleted",
                }

            if row["status"] != "failed":

                raise IdempotencyStateError(
                    "Invalid request state"
                )

            # 실패 요청의 재실행은 새로운 attempt_id 사용
            conn.execute(
                """
                UPDATE chat_idempotency_requests
                SET attempt_id = ?,
                    status = 'processing',
                    response_json = NULL,
                    updated_at = ?
                WHERE user_id = ?
                  AND idempotency_key = ?
                """,
                (
                    attempt_id,
                    timestamp,
                    user_id,
                    key,
                ),
            )

            return {
                "action": "execute",
                "attempt_id": attempt_id,
                "session_id": row["session_id"],
            }

    def bind_session(
        self,
        user_id,
        key,
        attempt_id,
        session_id,
    ):

        with self.database.connection() as conn:

            conn.execute("BEGIN IMMEDIATE")

            if has_ownership_schema(conn):

                if find_owned_session(
                    conn,
                    session_id,
                    user_id,
                ) is None:

                    raise IdempotencyStateError(
                        "Session ownership mismatch"
                    )

            cursor = conn.execute(
                """
                UPDATE chat_idempotency_requests
                SET session_id = ?,
                    updated_at = ?
                WHERE user_id = ?
                  AND idempotency_key = ?
                  AND attempt_id = ?
                  AND status = 'processing'
                  AND (
                      session_id IS NULL
                      OR session_id = ?
                  )
                """,
                (
                    str(session_id),
                    utc_now(),
                    user_id,
                    key,
                    attempt_id,
                    str(session_id),
                ),
            )

            if cursor.rowcount != 1:

                raise IdempotencyStateError(
                    "Session binding rejected"
                )

    @staticmethod
    def complete_in_transaction(
        connection,
        user_id,
        key,
        attempt_id,
        session_id,
        response,
    ):

        if has_ownership_schema(connection):

            if find_owned_session(
                connection,
                session_id,
                user_id,
            ) is None:

                raise IdempotencyStateError(
                    "Session ownership mismatch"
                )

        # 검증된 성공 응답만 저장
        if response.get("success") is not True:
            raise ValueError("Successful response required")

        if str(response.get("session_id")) != str(session_id):
            raise ValueError("Response session mismatch")

        response_json = json.dumps(
            response,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )

        cursor = connection.execute(
            """
            UPDATE chat_idempotency_requests
            SET status = 'completed',
                response_json = ?,
                updated_at = ?
            WHERE user_id = ?
              AND idempotency_key = ?
              AND attempt_id = ?
              AND session_id = ?
              AND status = 'processing'
            """,
            (
                response_json,
                utc_now(),
                user_id,
                key,
                attempt_id,
                str(session_id),
            ),
        )

        if cursor.rowcount != 1:

            raise IdempotencyStateError(
                "Completion rejected"
            )

    def fail(self, user_id, key, attempt_id):

        with self.database.connection() as conn:

            conn.execute("BEGIN IMMEDIATE")

            cursor = conn.execute(
                """
                UPDATE chat_idempotency_requests
                SET status = 'failed',
                    updated_at = ?
                WHERE user_id = ?
                  AND idempotency_key = ?
                  AND attempt_id = ?
                  AND status = 'processing'
                """,
                (
                    utc_now(),
                    user_id,
                    key,
                    attempt_id,
                ),
            )

            return cursor.rowcount == 1

    def recover_interrupted_requests(self):

        # 서버 독점 잠금을 획득한 시작 시점에만 호출
        with self.database.connection() as conn:

            conn.execute("BEGIN IMMEDIATE")

            cursor = conn.execute(
                """
                UPDATE chat_idempotency_requests
                SET status = 'failed',
                    updated_at = ?
                WHERE status = 'processing'
                """,
                (utc_now(),),
            )

            return cursor.rowcount
