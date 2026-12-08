import hashlib
import json
import re

from app.services.error_policy import ChatRequestError


KEY_PATTERN = re.compile(
    r"[A-Za-z0-9_-]{16,128}"
)


def validate_idempotency_key(key):

    # 키가 없는 요청은 기존 API와 호환
    if key is None:
        return None

    if not isinstance(key, str):

        raise ChatRequestError(
            "invalid_idempotency_key"
        )

    if KEY_PATTERN.fullmatch(key) is None:

        raise ChatRequestError(
            "invalid_idempotency_key"
        )

    return key


def create_request_fingerprint(
    message: str,
    session_id=None,
):

    # 요청 본문과 세션 ID를 기준으로 Hash 생성
    canonical = {
        "operation": "chat",
        "version": 1,
        "message": message.strip(),
        "session_id": (
            str(session_id)
            if session_id is not None
            else None
        ),
    }

    payload = json.dumps(
        canonical,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")

    return hashlib.sha256(payload).hexdigest()
