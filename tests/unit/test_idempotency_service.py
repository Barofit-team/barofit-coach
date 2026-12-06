from uuid import uuid4

import pytest

from app.schemas.chat import ChatRequest, ChatResponse

from app.repositories.database import SQLiteDatabase

from app.repositories.idempotency_repository import (
    IdempotencyRepository,
)

from app.repositories.session_repository import (
    SessionRepository,
)

from app.services.idempotency_policy import (
    validate_idempotency_key,
    create_request_fingerprint,
)

from app.services.idempotency_service import (
    IdempotencyService,
)

from app.services.error_policy import (
    ChatRequestError,
    build_error_detail,
)


KEY = "request-123456789"
QUESTION = "내일 운동 루틴 추천해줘"


@pytest.fixture
def service(tmp_path):

    return IdempotencyService(
        IdempotencyRepository(
            SQLiteDatabase(
                tmp_path / "service.db"
            )
        )
    )


def test_optional_key():

    assert validate_idempotency_key(None) is None


def test_valid_uuid_key():

    key = str(uuid4())

    assert validate_idempotency_key(key) == key


@pytest.mark.parametrize(
    "key",
    [
        "",
        "short",
        "a" * 129,
        "invalid key 123456789",
        "한글요청키123456789012345",
    ],
)
def test_invalid_key(key):

    with pytest.raises(ChatRequestError) as error:

        validate_idempotency_key(key)

    assert error.value.status_code == 400

    assert error.value.detail["code"] == (
        "invalid_idempotency_key"
    )


def test_fingerprint_stable():

    first = create_request_fingerprint(
        QUESTION
    )

    second = create_request_fingerprint(
        QUESTION
    )

    assert first == second
    assert len(first) == 64


def test_fingerprint_message_change():

    assert create_request_fingerprint(
        QUESTION
    ) != create_request_fingerprint(
        "자세 개선점 알려줘"
    )


def test_fingerprint_session_change():

    assert create_request_fingerprint(
        QUESTION,
        uuid4(),
    ) != create_request_fingerprint(
        QUESTION,
        uuid4(),
    )


def test_fingerprint_trim():

    assert create_request_fingerprint(
        QUESTION
    ) == create_request_fingerprint(
        f"  {QUESTION}  "
    )


def test_service_without_key(service):

    result = service.begin(
        None,
        ChatRequest(message=QUESTION),
    )

    assert result["action"] == "execute"
    assert result["attempt_id"] is None


def test_service_new_request(service):

    result = service.begin(
        KEY,
        ChatRequest(message=QUESTION),
    )

    assert result["action"] == "execute"
    assert result["key"] == KEY


def test_service_processing_conflict(service):

    request = ChatRequest(
        message=QUESTION
    )

    service.begin(KEY, request)

    with pytest.raises(ChatRequestError) as error:

        service.begin(KEY, request)

    assert error.value.status_code == 409

    assert error.value.detail["code"] == (
        "request_in_progress"
    )

    assert error.value.detail["retryable"] is True


def test_service_different_payload_conflict(service):

    service.begin(
        KEY,
        ChatRequest(message=QUESTION),
    )

    with pytest.raises(ChatRequestError) as error:

        service.begin(
            KEY,
            ChatRequest(
                message="다른 질문"
            ),
        )

    assert error.value.detail["code"] == (
        "idempotency_conflict"
    )


def test_service_failed_request_retry(service):

    request = ChatRequest(
        message=QUESTION
    )

    first = service.begin(
        KEY, request
    )

    service.fail(
        KEY,
        first["attempt_id"],
    )

    second = service.begin(
        KEY, request
    )

    assert second["action"] == "execute"

    assert first["attempt_id"] != second["attempt_id"]


def test_service_response_replay(service):

    request = ChatRequest(
        message=QUESTION
    )

    result = service.begin(
        KEY, request
    )

    sessions = SessionRepository(
        service.repository.database
    )

    sid = sessions.create_session()["session_id"]

    service.bind_session(
        KEY,
        result["attempt_id"],
        sid,
    )

    expected = ChatResponse(
        session_id=sid,
        answer="운동을 추천해요.",
    )

    with service.repository.database.connection() as conn:

        conn.execute("BEGIN IMMEDIATE")

        service.repository.complete_in_transaction(
            conn,
            service.user_id,
            KEY,
            result["attempt_id"],
            sid,
            expected.model_dump(mode="json"),
        )

    replay = service.begin(
        KEY, request
    )

    assert replay["action"] == "replay"
    assert replay["response"] == expected


def test_unknown_error_is_sanitized():

    detail = build_error_detail(
        "private_database_error"
    )

    assert detail["code"] == "internal_error"
    assert detail["retryable"] is False
    assert "private_database_error" not in detail["message"]
