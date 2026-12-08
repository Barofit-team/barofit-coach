import pytest

from datetime import timedelta

from app.repositories.database import (
    SQLiteDatabase,
)

from app.repositories.session_repository import (
    SessionRepository,
)

from app.agent.persistent_session import (
    PersistentSessionManager,
)

from app.agent.session import (
    SessionNotFoundError,
    SessionBusyError,
    SessionCapacityError,
    utc_now,
)


@pytest.fixture
def manager(tmp_path):

    repository = SessionRepository(
        SQLiteDatabase(
            tmp_path / "session.db"
        )
    )

    return PersistentSessionManager(
        repository
    )


def test_create_persistent_session(manager):

    session = manager.create_session()

    metadata = manager.repository.get_session(
        session.session_id
    )

    assert metadata["message_count"] == 0


def test_append_and_restore(manager):

    session = manager.create_session()

    manager.append_turn(
        session,
        "운동 추천",
        "코어 운동을 추천해요.",
    )

    reopened = PersistentSessionManager(
        manager.repository
    )

    restored = reopened.get_session(
        session.session_id
    )

    assert len(restored.messages) == 2

    assert restored.messages[-1].content == (
        "코어 운동을 추천해요."
    )


def test_context_limit(manager):

    session = manager.create_session()

    for index in range(15):

        manager.append_turn(
            session,
            f"질문 {index}",
            f"답변 {index}",
        )

    context = manager.get_context(session)

    assert len(context) == 10

    assert context[0]["content"] == "질문 10"

    assert context[-1]["content"] == "답변 14"

    assert manager.get_history(
        session.session_id
    ).message_count == 30


def test_cache_expiry_preserves_database(manager):

    session = manager.create_session()

    manager.append_turn(
        session,
        "질문",
        "답변",
    )

    session.updated_at = (
        utc_now() - timedelta(hours=2)
    )

    manager.cleanup_expired()

    assert session.session_id not in (
        manager._sessions
    )

    restored = manager.get_session(
        session.session_id
    )

    assert len(restored.messages) == 2


def test_cache_capacity_preserves_history(manager):

    manager.max_sessions = 1

    first = manager.create_session()

    manager.append_turn(
        first,
        "첫 질문",
        "첫 답변",
    )

    second = manager.create_session()

    assert len(manager._sessions) == 1

    assert manager.get_history(
        first.session_id
    ).message_count == 2

    assert manager.get_history(
        second.session_id
    ).message_count == 0


def test_delete_persistent_session(manager):

    session = manager.create_session()

    manager.delete_session(
        session.session_id
    )

    with pytest.raises(SessionNotFoundError):

        manager.get_session(
            session.session_id
        )


@pytest.mark.asyncio
async def test_active_session_cannot_delete(manager):

    session = manager.create_session()

    async with manager.use_session(
        session.session_id
    ):

        with pytest.raises(SessionBusyError):

            manager.delete_session(
                session.session_id
            )


@pytest.mark.asyncio
async def test_active_session_capacity(manager):

    manager.max_sessions = 1

    session = manager.create_session()

    async with manager.use_session(
        session.session_id
    ):

        with pytest.raises(SessionCapacityError):

            manager.create_session()


@pytest.mark.asyncio
async def test_active_request_cleanup(manager):

    session = manager.create_session()

    with pytest.raises(RuntimeError):

        async with manager.use_session(
            session.session_id
        ):

            assert session.active_requests == 1

            raise RuntimeError("forced error")

    assert session.active_requests == 0

    assert not session.lock.locked()


def test_history_pagination(manager):

    session = manager.create_session()

    manager.append_turn(
        session,
        "질문 1",
        "답변 1",
    )

    manager.append_turn(
        session,
        "질문 2",
        "답변 2",
    )

    history = manager.get_history(
        session.session_id,
        limit=2,
        offset=2,
    )

    assert history.message_count == 4

    assert len(history.messages) == 2

    assert history.messages[0].content == (
        "질문 2"
    )


def test_persistent_routine_cards(manager):

    session = manager.create_session()

    card = {
        "routine_id": "mock-routine-002",
        "name": "초급 코어 루틴",
        "category": "CORE",
        "exercises": ["플랭크"],
        "exercise_count": 1,
        "estimated_minutes": 10,
        "estimated_kcal": None,
        "is_mock": True,
    }

    manager.append_turn(
        session,
        "운동 추천",
        "코어 운동을 추천해요.",
        recommended_routines=[card],
    )

    reopened = PersistentSessionManager(
        manager.repository
    )

    assistant = reopened.get_history(
        session.session_id
    ).messages[-1]

    assert assistant.response_type == (
        "routine_recommendation"
    )

    assert (
        assistant.recommended_routines[0]
        .model_dump()
        == card
    )


def test_session_description(manager):

    session = manager.create_session()

    manager.append_turn(
        session,
        "질문",
        "답변",
    )

    result = manager.describe_session(
        session.session_id
    )

    assert result.session_id == (
        session.session_id
    )

    assert result.message_count == 2


def test_list_persistent_sessions(manager):

    first = manager.create_session()
    second = manager.create_session()

    manager.append_turn(
        first,
        "첫 번째 대화",
        "첫 번째 답변",
    )

    result = manager.list_sessions()

    assert result["total"] == 2

    assert result["items"][0]["session_id"] == (
        str(first.session_id)
    )

    assert result["items"][0]["title"] == (
        "첫 번째 대화"
    )

    assert result["items"][1]["session_id"] == (
        str(second.session_id)
    )
