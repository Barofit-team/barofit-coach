from app.repositories.ownership import (
    MOCK_USER_ID,
    validate_owner_id,
)

from datetime import datetime
from uuid import UUID
from contextlib import asynccontextmanager

from app.agent.session import (
    SessionManager,
    ConversationSession,
    SessionNotFoundError,
    SessionCapacityError,
    SessionBusyError,
    utc_now,
)

from app.repositories.session_repository import (
    SessionRepository,
    RepositorySessionNotFoundError,
)

from app.schemas.chat import (
    SessionResponse,
    SessionHistoryResponse,
)


class PersistentSessionManager(SessionManager):

    def __init__(
        self,
        repository: SessionRepository,
        **kwargs,
    ):

        super().__init__(**kwargs)

        self.repository = repository

    @staticmethod
    def _parse_datetime(value):

        return datetime.fromisoformat(value)

    def _load_session(
        self,
        session_id,
        *,
        user_id=MOCK_USER_ID,
    ):

        try:

            metadata = self.repository.get_session(
                session_id,
                user_id=user_id,
            )

            messages = (
                self.repository.get_recent_messages(
                    session_id,
                    limit=self.max_messages,
                    user_id=user_id,
                )
            )

        except RepositorySessionNotFoundError:

            raise SessionNotFoundError(
                "Session not found"
            ) from None

        return ConversationSession(
            session_id=UUID(metadata["session_id"]),

            created_at=self._parse_datetime(
                metadata["created_at"]
            ),

            updated_at=self._parse_datetime(
                metadata["updated_at"]
            ),

            messages=messages,
            user_id=user_id,
        )

    def cleanup_expired(self):

        # 캐시만 만료 처리하고 DB 기록은 보존
        return super().cleanup_expired()

    def _ensure_cache_capacity(self):

        self.cleanup_expired()

        if len(self._sessions) < self.max_sessions:
            return

        # 사용 중인 세션은 제거하지 않음
        candidates = [
            session
            for session in self._sessions.values()
            if session.active_requests == 0
        ]

        if not candidates:

            raise SessionCapacityError(
                "Active session capacity reached"
            )

        oldest = min(
            candidates,
            key=lambda session: session.updated_at,
        )

        del self._sessions[oldest.session_id]

    def create_session(
        self,
        *,
        user_id=MOCK_USER_ID,
    ):

        user_id = validate_owner_id(user_id)

        self._ensure_cache_capacity()

        metadata = self.repository.create_session(
            user_id=user_id,
        )

        session = ConversationSession(
            user_id=user_id,
            session_id=UUID(metadata["session_id"]),

            created_at=self._parse_datetime(
                metadata["created_at"]
            ),

            updated_at=self._parse_datetime(
                metadata["updated_at"]
            ),
        )

        self._sessions[
            session.session_id
        ] = session

        return session

    def get_session(
        self,
        session_id,
        *,
        user_id=MOCK_USER_ID,
    ):

        session_id = UUID(str(session_id))

        self.cleanup_expired()

        # 캐시 반환 전 DB 소유권 검증
        try:

            self.repository.get_session(
                session_id,
                user_id=user_id,
            )

        except RepositorySessionNotFoundError:

            raise SessionNotFoundError(
                "Session not found"
            ) from None

        cached = self._sessions.get(session_id)

        if cached is not None:

            if cached.user_id != user_id:

                raise SessionNotFoundError(
                    "Session not found"
                )

            return cached

        self._ensure_cache_capacity()

        session = self._load_session(
            session_id,
            user_id=user_id,
        )

        self._sessions[session_id] = session

        return session

    @asynccontextmanager
    async def use_session(
        self,
        session_id,
        *,
        user_id=MOCK_USER_ID,
    ):

        session = self.get_session(
            session_id,
            user_id=user_id,
        )

        session.active_requests += 1

        try:

            async with session.lock:

                # 요청 시작 시 최신 DB 문맥 복원
                fresh = self._load_session(
                    session.session_id,
                    user_id=user_id,
                )

                session.messages = fresh.messages
                session.updated_at = utc_now()

                yield session

        finally:

            session.active_requests -= 1
            session.updated_at = utc_now()

    def append_turn(
        self,
        session,
        question,
        answer,
        recommended_routines=None,
        usage_request_id=None,
        idempotency_completion=None,
        *,
        user_id=MOCK_USER_ID,
    ):

        if session.user_id != user_id:

            raise SessionNotFoundError(
                "Session not found"
            )

        # 질문, 답변, 카드를 한 트랜잭션으로 저장
        try:

            self.repository.append_turn(
                session_id=session.session_id,
                question=question,
                answer=answer,
                recommended_routines=(
                    recommended_routines or []
                ),
                usage_request_id=usage_request_id,
                idempotency_completion=idempotency_completion,
                user_id=user_id,
            )

        except RepositorySessionNotFoundError:

            raise SessionNotFoundError(
                "Session not found"
            ) from None

        fresh = self._load_session(
            session.session_id,
            user_id=user_id,
        )

        session.messages = fresh.messages
        session.updated_at = fresh.updated_at

    def describe_session(
        self,
        session_id,
        *,
        user_id=MOCK_USER_ID,
    ):

        try:

            metadata = self.repository.get_session(
                session_id,
                user_id=user_id,
            )

        except RepositorySessionNotFoundError:

            raise SessionNotFoundError(
                "Session not found"
            ) from None

        return SessionResponse(
            session_id=UUID(metadata["session_id"]),

            created_at=self._parse_datetime(
                metadata["created_at"]
            ),

            updated_at=self._parse_datetime(
                metadata["updated_at"]
            ),

            message_count=metadata["message_count"],
        )

    def get_history(
        self,
        session_id,
        limit=100,
        offset=0,
        *,
        user_id=MOCK_USER_ID,
    ):

        try:

            metadata = self.repository.get_session(
                session_id,
                user_id=user_id,
            )

            messages = self.repository.get_messages(
                session_id,
                limit=limit,
                offset=offset,
                user_id=user_id,
            )

        except RepositorySessionNotFoundError:

            raise SessionNotFoundError(
                "Session not found"
            ) from None

        return SessionHistoryResponse(
            session_id=UUID(metadata["session_id"]),

            created_at=self._parse_datetime(
                metadata["created_at"]
            ),

            updated_at=self._parse_datetime(
                metadata["updated_at"]
            ),

            message_count=metadata["message_count"],

            messages=messages,
        )

    def list_sessions(
        self,
        limit=20,
        offset=0,
        *,
        user_id=MOCK_USER_ID,
    ):

        return self.repository.list_sessions(
            limit=limit,
            offset=offset,
            user_id=user_id,
        )

    def delete_session(
        self,
        session_id,
        *,
        user_id=MOCK_USER_ID,
    ):

        session_id = UUID(str(session_id))

        # 타 사용자에게 세션의 busy 상태도 노출하지 않음
        try:

            self.repository.get_session(
                session_id,
                user_id=user_id,
            )

        except RepositorySessionNotFoundError:

            raise SessionNotFoundError(
                "Session not found"
            ) from None

        session = self._sessions.get(session_id)

        if (
            session is not None
            and session.active_requests > 0
        ):

            raise SessionBusyError(
                "Session is currently processing a request"
            )

        try:

            self.repository.delete_session(
                session_id,
                user_id=user_id,
            )

        except RepositorySessionNotFoundError:

            raise SessionNotFoundError(
                "Session not found"
            ) from None

        self._sessions.pop(session_id, None)
