from datetime import date, datetime, timezone
from uuid import uuid4

from app.repositories.database import SQLiteDatabase

from app.repositories.migrations import (
    migrate_usage_schema,
)


DEFAULT_WEEKLY_LIMIT = 5


class UsageLimitExceededError(Exception):
    pass


class UsageRequestNotFoundError(LookupError):
    pass


class UsageStateError(RuntimeError):
    pass


def utc_now():

    return datetime.now(timezone.utc).isoformat()


class UsageRepository:

    def __init__(self, database=None):

        self.database = database or SQLiteDatabase()

        migrate_usage_schema(self.database)

    @staticmethod
    def _validate_scope(user_id, week_start, limit):

        if not isinstance(user_id, str):
            raise ValueError("Invalid user ID")

        if not user_id.strip() or len(user_id) > 128:
            raise ValueError("Invalid user ID")

        parsed = date.fromisoformat(week_start)

        if (
            parsed.isoformat() != week_start
            or parsed.weekday() != 0
        ):
            raise ValueError(
                "Week start must be an ISO Monday date"
            )

        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Invalid usage limit")

    @staticmethod
    def _snapshot(
        connection,
        user_id,
        week_start,
        limit,
    ):

        rows = connection.execute(
            """
            SELECT status, COUNT(*) AS count
            FROM chat_usage_requests
            WHERE user_id = ?
              AND week_start = ?
            GROUP BY status
            """,
            (user_id, week_start),
        ).fetchall()

        counts = {
            row["status"]: row["count"]
            for row in rows
        }

        used = counts.get("committed", 0)
        reserved = counts.get("reserved", 0)

        return {
            "limit": limit,
            "used": used,
            "reserved": reserved,
            "remaining": max(
                0,
                limit - used - reserved,
            ),
        }

    def get_usage(
        self,
        user_id,
        week_start,
        limit=DEFAULT_WEEKLY_LIMIT,
    ):

        self._validate_scope(
            user_id,
            week_start,
            limit,
        )

        with self.database.connection() as connection:

            return self._snapshot(
                connection,
                user_id,
                week_start,
                limit,
            )

    def reserve(
        self,
        user_id,
        week_start,
        channel,
        limit=DEFAULT_WEEKLY_LIMIT,
    ):

        self._validate_scope(
            user_id,
            week_start,
            limit,
        )

        if channel not in ("rest", "sse"):
            raise ValueError("Invalid channel")

        request_id = str(uuid4())

        with self.database.connection() as connection:

            # 집계와 예약을 동일한 쓰기 트랜잭션으로 처리
            connection.execute("BEGIN IMMEDIATE")

            usage = self._snapshot(
                connection,
                user_id,
                week_start,
                limit,
            )

            if usage["remaining"] == 0:

                raise UsageLimitExceededError(
                    "Weekly chat usage limit exceeded"
                )

            timestamp = utc_now()

            connection.execute(
                """
                INSERT INTO chat_usage_requests (
                    request_id,
                    user_id,
                    week_start,
                    channel,
                    status,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    request_id,
                    user_id,
                    week_start,
                    channel,
                    "reserved",
                    timestamp,
                    timestamp,
                ),
            )

        return request_id

    def get_request(
        self,
        request_id,
        *,
        user_id=None,
    ):

        with self.database.connection() as connection:

            row = connection.execute(
                """
                SELECT *
                FROM chat_usage_requests
                WHERE request_id = ?
                  AND (CAST(? AS TEXT) IS NULL OR user_id = ?)
                """,
                (
                    str(request_id),
                    user_id,
                    user_id,
                ),
            ).fetchone()

        if row is None:

            raise UsageRequestNotFoundError(
                "Usage request not found"
            )

        return dict(row)

    @staticmethod
    def transition_in_transaction(
        connection,
        request_id,
        target,
        *,
        user_id=None,
    ):

        # 이후 대화 저장 트랜잭션에서도 재사용
        if target not in ("committed", "released"):
            raise ValueError("Invalid target status")

        row = connection.execute(
            """
            SELECT status
            FROM chat_usage_requests
            WHERE request_id = ?
              AND (CAST(? AS TEXT) IS NULL OR user_id = ?)
            """,
            (
                str(request_id),
                user_id,
                user_id,
            ),
        ).fetchone()

        if row is None:

            raise UsageRequestNotFoundError(
                "Usage request not found"
            )

        current = row["status"]

        # 같은 상태로 반복 요청하면 아무 작업도 하지 않음
        if current == target:
            return False

        if current != "reserved":

            raise UsageStateError(
                f"Cannot change {current} to {target}"
            )

        connection.execute(
            """
            UPDATE chat_usage_requests
            SET status = ?,
                updated_at = ?
            WHERE request_id = ?
              AND status = 'reserved'
              AND (CAST(? AS TEXT) IS NULL OR user_id = ?)
            """,
            (
                target,
                utc_now(),
                str(request_id),
                user_id,
                user_id,
            ),
        )

        return True

    def _transition(
        self,
        request_id,
        target,
        *,
        user_id=None,
    ):

        with self.database.connection() as connection:

            connection.execute("BEGIN IMMEDIATE")

            return self.transition_in_transaction(
                connection,
                request_id,
                target,
                user_id=user_id,
            )

    def commit(
        self,
        request_id,
        *,
        user_id=None,
    ):

        return self._transition(
            request_id,
            "committed",
            user_id=user_id,
        )

    def release(
        self,
        request_id,
        *,
        user_id=None,
    ):

        return self._transition(
            request_id,
            "released",
            user_id=user_id,
        )

    def release_if_reserved(
        self,
        request_id,
        *,
        user_id=None,
    ):

        with self.database.connection() as connection:

            connection.execute("BEGIN IMMEDIATE")

            cursor = connection.execute(
                """
                UPDATE chat_usage_requests
                SET status = 'released',
                    updated_at = ?
                WHERE request_id = ?
                  AND status = 'reserved'
                  AND (CAST(? AS TEXT) IS NULL OR user_id = ?)
                """,
                (
                    utc_now(),
                    str(request_id),
                    user_id,
                    user_id,
                ),
            )

            return cursor.rowcount == 1

    def recover_interrupted_requests(self):

        # 단일 서버의 시작 시점에만 호출
        with self.database.connection() as connection:

            connection.execute("BEGIN IMMEDIATE")

            cursor = connection.execute(
                """
                UPDATE chat_usage_requests
                SET status = 'released',
                    updated_at = ?
                WHERE status = 'reserved'
                """,
                (utc_now(),),
            )

            return cursor.rowcount
