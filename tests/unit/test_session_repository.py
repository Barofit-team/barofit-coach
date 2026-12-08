import sqlite3

import pytest

from app.repositories.database import (
    SQLiteDatabase,
)

from app.repositories.session_repository import (
    SessionRepository,
    RepositorySessionNotFoundError,
    make_title,
)


@pytest.fixture
def repository(tmp_path):

    # 테스트마다 독립적인 DB 사용
    database = SQLiteDatabase(
        tmp_path / "chat.db"
    )

    return SessionRepository(database)


def test_database_health(repository):

    assert repository.database.health_check() == {
        "status": "ok",
        "schema_version": 1,
    }


def test_create_session(repository):

    session = repository.create_session()

    assert session["session_id"]
    assert session["title"] == "새로운 대화"
    assert session["message_count"] == 0


def test_missing_session(repository):

    with pytest.raises(
        RepositorySessionNotFoundError
    ):
        repository.get_session("missing")


def test_append_turn(repository):

    sid = repository.create_session()["session_id"]

    repository.append_turn(
        sid,
        "운동 추천해줘",
        "코어 운동을 추천해요.",
    )

    messages = repository.get_messages(sid)

    assert len(messages) == 2
    assert messages[0].role == "user"
    assert messages[1].role == "assistant"

    session = repository.get_session(sid)

    assert session["message_count"] == 2


def test_title_from_first_question(repository):

    sid = repository.create_session()["session_id"]

    repository.append_turn(
        sid,
        "첫 번째 질문",
        "첫 번째 답변",
    )

    repository.append_turn(
        sid,
        "두 번째 질문",
        "두 번째 답변",
    )

    assert repository.get_session(sid)["title"] == (
        "첫 번째 질문"
    )


def test_title_length():

    title = make_title("운동" * 100)

    assert len(title) == 40


def test_empty_answer_not_saved(repository):

    sid = repository.create_session()["session_id"]

    with pytest.raises(ValueError):
        repository.append_turn(
            sid,
            "운동 추천해줘",
            "",
        )

    assert repository.get_messages(sid) == []


def test_transaction_rollback(repository):

    sid = repository.create_session()["session_id"]

    # AI 메시지 저장 단계에서 강제 오류 발생
    with repository.database.connection() as conn:

        conn.executescript("""
        CREATE TRIGGER reject_assistant
        BEFORE INSERT ON chat_messages
        WHEN NEW.role = 'assistant'
        BEGIN
            SELECT RAISE(ABORT, 'forced failure');
        END;
        """)

    with pytest.raises(sqlite3.IntegrityError):

        repository.append_turn(
            sid,
            "질문",
            "답변",
        )

    assert repository.get_messages(sid) == []

    assert repository.get_session(sid)[
        "message_count"
    ] == 0


def test_persistence_after_reopen(repository):

    sid = repository.create_session()["session_id"]

    repository.append_turn(
        sid,
        "질문",
        "답변",
    )

    reopened = SessionRepository(
        SQLiteDatabase(repository.database.path)
    )

    assert len(
        reopened.get_messages(sid)
    ) == 2


def test_recent_context(repository):

    sid = repository.create_session()["session_id"]

    for index in range(15):

        repository.append_turn(
            sid,
            f"질문 {index}",
            f"답변 {index}",
        )

    assert len(
        repository.get_messages(sid)
    ) == 30

    context = repository.get_recent_messages(
        sid,
        limit=10,
    )

    assert len(context) == 10
    assert context[0].content == "질문 10"
    assert context[-1].content == "답변 14"


def test_list_sessions_pagination(repository):

    for _ in range(5):
        repository.create_session()

    first = repository.list_sessions(
        limit=2,
        offset=0,
    )

    second = repository.list_sessions(
        limit=2,
        offset=2,
    )

    assert first["total"] == 5
    assert len(first["items"]) == 2
    assert len(second["items"]) == 2

    first_ids = {
        item["session_id"]
        for item in first["items"]
    }

    second_ids = {
        item["session_id"]
        for item in second["items"]
    }

    assert first_ids.isdisjoint(second_ids)


def test_message_pagination(repository):

    sid = repository.create_session()["session_id"]

    repository.append_turn(sid, "질문 1", "답변 1")
    repository.append_turn(sid, "질문 2", "답변 2")

    messages = repository.get_messages(
        sid,
        limit=2,
        offset=2,
    )

    assert messages[0].content == "질문 2"
    assert messages[1].content == "답변 2"


def test_session_isolation(repository):

    first = repository.create_session()["session_id"]
    second = repository.create_session()["session_id"]

    repository.append_turn(
        first,
        "첫 번째 세션 질문",
        "첫 번째 세션 답변",
    )

    assert repository.get_messages(second) == []


def test_delete_session_cascade(repository):

    sid = repository.create_session()["session_id"]

    repository.append_turn(
        sid,
        "질문",
        "답변",
    )

    repository.delete_session(sid)

    assert repository.list_sessions()["total"] == 0

    with repository.database.connection() as conn:

        count = conn.execute(
            "SELECT COUNT(*) FROM chat_messages"
        ).fetchone()[0]

    assert count == 0


def test_routine_card_persistence(repository):

    sid = repository.create_session()["session_id"]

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

    repository.append_turn(
        sid,
        "운동 추천",
        "코어 루틴을 추천해요.",
        recommended_routines=[card],
    )

    assistant = repository.get_messages(sid)[-1]

    assert assistant.response_type == (
        "routine_recommendation"
    )

    assert len(
        assistant.recommended_routines
    ) == 1

    assert (
        assistant.recommended_routines[0]
        .model_dump()
        == card
    )
