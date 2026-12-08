import asyncio

from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from app.schemas.chat import (
    ChatMessage,
    SessionResponse,
    SessionHistoryResponse,
)


class SessionNotFoundError(Exception):
    pass


class SessionCapacityError(Exception):
    pass


class SessionBusyError(Exception):
    pass


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class ConversationSession:
    session_id: UUID = field(
        default_factory=uuid4
    )

    created_at: datetime = field(
        default_factory=utc_now
    )

    updated_at: datetime = field(
        default_factory=utc_now
    )

    messages: list[ChatMessage] = field(
        default_factory=list
    )

    lock: asyncio.Lock = field(
        default_factory=asyncio.Lock
    )

    active_requests: int = 0

    # 인증된 세션의 소유자
    user_id: str = "mock-user"


class SessionManager:

    def __init__(
        self,
        max_sessions: int = 100,
        max_messages: int = 20,
        context_messages: int = 10,
        ttl_minutes: int = 60,
    ):
        if (
            max_sessions < 1
            or max_messages < 2
            or max_messages % 2 != 0
            or context_messages < 2
            or context_messages % 2 != 0
            or context_messages > max_messages
            or ttl_minutes < 1
        ):
            raise ValueError(
                "Invalid session configuration"
            )

        self.max_sessions = max_sessions
        self.max_messages = max_messages
        self.context_messages = context_messages

        self.ttl = timedelta(
            minutes=ttl_minutes
        )

        self._sessions: dict[
            UUID, ConversationSession
        ] = {}

    def cleanup_expired(self) -> int:
        now = utc_now()

        expired = [
            session_id
            for session_id, session
            in self._sessions.items()
            if (
                session.active_requests == 0
                and now - session.updated_at >= self.ttl
            )
        ]

        for session_id in expired:
            del self._sessions[session_id]

        return len(expired)

    def create_session(
        self,
    ) -> ConversationSession:

        self.cleanup_expired()

        if len(self._sessions) >= self.max_sessions:
            raise SessionCapacityError(
                "Session capacity reached"
            )

        session = ConversationSession()

        self._sessions[
            session.session_id
        ] = session

        return session

    def get_session(
        self,
        session_id: UUID,
    ) -> ConversationSession:

        self.cleanup_expired()

        session = self._sessions.get(
            session_id
        )

        if session is None:
            raise SessionNotFoundError(
                "Session not found"
            )

        return session

    @asynccontextmanager
    async def use_session(
        self,
        session_id: UUID,
    ):
        session = self.get_session(
            session_id
        )

        session.active_requests += 1

        try:
            async with session.lock:
                session.updated_at = utc_now()
                yield session
        finally:
            session.active_requests -= 1
            session.updated_at = utc_now()

    def get_context(
        self,
        session: ConversationSession,
    ) -> list[dict[str, str]]:

        return [
            {
                "role": message.role,
                "content": message.content,
            }
            for message in session.messages[
                -self.context_messages:
            ]
        ]

    def append_turn(
        self,
        session: ConversationSession,
        question: str,
        answer: str,
    ) -> None:

        session.messages.extend(
            [
                ChatMessage(
                    role="user",
                    content=question,
                    created_at=utc_now(),
                ),
                ChatMessage(
                    role="assistant",
                    content=answer,
                    created_at=utc_now(),
                ),
            ]
        )

        session.messages = session.messages[
            -self.max_messages:
        ]

        session.updated_at = utc_now()

    def describe_session(
        self,
        session_id: UUID,
    ) -> SessionResponse:

        session = self.get_session(
            session_id
        )

        return SessionResponse(
            session_id=session.session_id,
            created_at=session.created_at,
            updated_at=session.updated_at,
            message_count=len(
                session.messages
            ),
        )

    def get_history(
        self,
        session_id: UUID,
    ) -> SessionHistoryResponse:

        session = self.get_session(
            session_id
        )

        return SessionHistoryResponse(
            session_id=session.session_id,
            created_at=session.created_at,
            updated_at=session.updated_at,
            message_count=len(
                session.messages
            ),
            messages=[
                message.model_copy(deep=True)
                for message in session.messages
            ],
        )

    def delete_session(
        self,
        session_id: UUID,
    ) -> None:

        session = self.get_session(
            session_id
        )

        if session.active_requests > 0:
            raise SessionBusyError(
                "Session is currently processing a request"
            )

        del self._sessions[session_id]


session_manager = SessionManager()
