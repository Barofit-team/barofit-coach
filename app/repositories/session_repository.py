import json

from app.repositories.ownership import (
    MOCK_USER_ID,
    validate_owner_id,
    has_ownership_schema,
    owner_condition,
    find_owned_session,
)

from datetime import datetime, timezone
from uuid import UUID, uuid4

from app.repositories.database import SQLiteDatabase

from app.repositories.usage_repository import (
    UsageRepository,
    UsageStateError,
)
from app.repositories.idempotency_repository import (
    IdempotencyRepository,
)

from app.schemas.chat import ChatMessage
from app.schemas.routine import RoutineCard


class RepositorySessionNotFoundError(LookupError):
    pass


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def make_title(question: str) -> str:

    # 첫 질문을 대화 제목으로 사용
    normalized = " ".join(question.split())

    if len(normalized) > 40:
        return normalized[:39] + "…"

    return normalized or "새로운 대화"


class SessionRepository:

    def __init__(self, database=None):

        self.database = (
            database or SQLiteDatabase()
        )

        self.database.initialize()

    def create_session(
        self,
        session_id=None,
        *,
        user_id=MOCK_USER_ID,
    ):

        user_id = validate_owner_id(user_id)

        session_id = (
            UUID(str(session_id))
            if session_id is not None
            else uuid4()
        )

        timestamp = utc_now()

        with self.database.connection() as connection:

            condition, parameters = owner_condition(
                connection, user_id
            )

            if has_ownership_schema(connection):

                connection.execute(
                    """
                    INSERT INTO chat_sessions (
                        session_id,
                        created_at,
                        updated_at,
                        user_id
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        str(session_id),
                        timestamp,
                        timestamp,
                        user_id,
                    ),
                )

            else:

                connection.execute(
                    """
                    INSERT INTO chat_sessions (
                    session_id,
                    title,
                    created_at,
                    updated_at,
                    last_message,
                    message_count
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    str(session_id),
                    "새로운 대화",
                    timestamp,
                    timestamp,
                    "",
                    0,
                ),
            )

        return self.get_session(session_id, user_id=user_id)

    def get_session(
        self,
        session_id,
        *,
        user_id=MOCK_USER_ID,
    ):

        with self.database.connection() as connection:

            row = find_owned_session(
                connection,
                session_id,
                user_id,
            )

        if row is None:
            raise RepositorySessionNotFoundError(
                "Session not found"
            )

        return dict(row)

    def append_turn(
        self,
        session_id,
        question: str,
        answer: str,
        recommended_routines=None,
        usage_request_id=None,
        idempotency_completion=None,
        *,
        user_id=MOCK_USER_ID,
    ):

        if not question.strip():
            raise ValueError("Empty question")

        if not answer.strip():
            raise ValueError("Empty answer")

        if len(question) > 2000:
            raise ValueError("Question too long")

        if len(answer) > 6000:
            raise ValueError("Answer too long")

        cards = [
            RoutineCard.model_validate(card)
            for card in (
                recommended_routines or []
            )
        ]

        cards_json = json.dumps(
            [
                card.model_dump(mode="json")
                for card in cards
            ],
            ensure_ascii=False,
            allow_nan=False,
        )

        response_type = (
            "routine_recommendation"
            if cards
            else "text"
        )

        timestamp = utc_now()

        with self.database.connection() as connection:

            # 쓰기 잠금을 먼저 획득하여 순서 중복 방지
            connection.execute("BEGIN IMMEDIATE")

            session = find_owned_session(
                connection,
                session_id,
                user_id,
            )

            if session is None:
                raise RepositorySessionNotFoundError(
                    "Session not found"
                )

            if has_ownership_schema(connection):

                if usage_request_id is not None:

                    reservation = connection.execute(
                        """
                        SELECT user_id
                        FROM chat_usage_requests
                        WHERE request_id = ?
                        """,
                        (str(usage_request_id),),
                    ).fetchone()

                    if (
                        reservation is None
                        or reservation["user_id"] != user_id
                    ):

                        raise UsageStateError(
                            "Usage ownership mismatch"
                        )

                if idempotency_completion is not None:

                    if (
                        idempotency_completion["user_id"]
                        != user_id
                    ):

                        raise ValueError(
                            "Idempotency ownership mismatch"
                        )

            count = session["message_count"]

            title = (
                make_title(question)
                if count == 0
                else session["title"]
            )

            # 사용자 질문과 AI 답변을 원자적으로 저장
            connection.executemany(
                """
                INSERT INTO chat_messages (
                    session_id,
                    sequence,
                    role,
                    content,
                    created_at,
                    response_type,
                    recommended_routines
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        str(session_id),
                        count + 1,
                        "user",
                        question,
                        timestamp,
                        "text",
                        "[]",
                    ),
                    (
                        str(session_id),
                        count + 2,
                        "assistant",
                        answer,
                        timestamp,
                        response_type,
                        cards_json,
                    ),
                ],
            )

            connection.execute(
                """
                UPDATE chat_sessions
                SET title = ?,
                    updated_at = ?,
                    last_message = ?,
                    message_count = ?
                WHERE session_id = ?
                """,
                (
                    title,
                    timestamp,
                    answer[:120],
                    count + 2,
                    str(session_id),
                ),
            )

            # 대화 저장과 사용량 확정을 동일한 트랜잭션으로 처리
            if usage_request_id is not None:

                changed = UsageRepository.transition_in_transaction(
                    connection,
                    usage_request_id,
                    "committed",
                    user_id=(
                        user_id
                        if has_ownership_schema(connection)
                        else None
                    ),
                )

                if not changed:
                    raise UsageStateError(
                        "Usage request was already committed"
                    )

            # 완료 응답도 대화 및 사용량과 함께 저장
            if idempotency_completion is not None:

                IdempotencyRepository.complete_in_transaction(
                    connection,
                    user_id=idempotency_completion["user_id"],
                    key=idempotency_completion["key"],
                    attempt_id=idempotency_completion["attempt_id"],
                    session_id=session_id,
                    response=idempotency_completion["response"],
                )

    def get_messages(
        self,
        session_id,
        limit=100,
        offset=0,
        *,
        user_id=MOCK_USER_ID,
    ):

        if not 1 <= limit <= 200:
            raise ValueError("Invalid message limit")

        if offset < 0:
            raise ValueError("Invalid message offset")

        with self.database.connection() as connection:

            connection.execute("BEGIN")

            self._ensure_session(
                connection,
                session_id,
                user_id=user_id,
            )

            rows = connection.execute(
                """
                SELECT *
                FROM chat_messages
                WHERE session_id = ?
                ORDER BY sequence ASC
                LIMIT ? OFFSET ?
                """,
                (
                    str(session_id),
                    limit,
                    offset,
                ),
            ).fetchall()

        return [
            self._to_message(row)
            for row in rows
        ]

    def get_recent_messages(
        self,
        session_id,
        limit=10,
        *,
        user_id=MOCK_USER_ID,
    ):

        if not 1 <= limit <= 200:
            raise ValueError("Invalid message limit")

        with self.database.connection() as connection:

            connection.execute("BEGIN")

            self._ensure_session(
                connection,
                session_id,
                user_id=user_id,
            )

            rows = connection.execute(
                """
                SELECT *
                FROM chat_messages
                WHERE session_id = ?
                ORDER BY sequence DESC
                LIMIT ?
                """,
                (str(session_id), limit),
            ).fetchall()

        return [
            self._to_message(row)
            for row in reversed(rows)
        ]

    def list_sessions(
        self,
        limit=20,
        offset=0,
        *,
        user_id=MOCK_USER_ID,
    ):

        if not 1 <= limit <= 100:
            raise ValueError("Invalid session limit")

        if offset < 0:
            raise ValueError("Invalid session offset")

        with self.database.connection() as connection:

            connection.execute("BEGIN")

            condition, parameters = owner_condition(
                connection,
                user_id,
            )

            total = connection.execute(
                f"""
                SELECT COUNT(*)
                FROM chat_sessions
                WHERE {condition}
                """,
                parameters,
            ).fetchone()[0]

            rows = connection.execute(
                f"""
                SELECT *
                FROM chat_sessions
                WHERE {condition}
                ORDER BY
                    updated_at DESC,
                    session_id DESC
                LIMIT ? OFFSET ?
                """,
                (*parameters, limit, offset),
            ).fetchall()

        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "items": [
                dict(row)
                for row in rows
            ],
        }

    def delete_session(
        self,
        session_id,
        *,
        user_id=MOCK_USER_ID,
    ):

        with self.database.connection() as connection:

            condition, parameters = owner_condition(
                connection,
                user_id,
            )

            cursor = connection.execute(
                f"""
                DELETE FROM chat_sessions
                WHERE session_id = ?
                  AND {condition}
                """,
                (str(session_id), *parameters),
            )

            if cursor.rowcount == 0:
                raise RepositorySessionNotFoundError(
                    "Session not found"
                )

    @staticmethod
    def _ensure_session(
        connection,
        session_id,
        *,
        user_id=MOCK_USER_ID,
    ):

        row = find_owned_session(
            connection,
            session_id,
            user_id,
        )

        if row is None:
            raise RepositorySessionNotFoundError(
                "Session not found"
            )

    @staticmethod
    def _to_message(row):

        return ChatMessage(
            role=row["role"],
            content=row["content"],
            created_at=row["created_at"],
            response_type=row["response_type"],
            recommended_routines=json.loads(
                row["recommended_routines"]
            ),
        )
