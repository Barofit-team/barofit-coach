import time
import tempfile
import json

from pathlib import Path
from uuid import uuid4

import jwt
import pytest

from fastapi.testclient import TestClient

from cryptography.hazmat.primitives.asymmetric import rsa

from app.main import app
from app.config import get_settings

from app.agent.session_factory import (
    create_persistent_manager,
)

from app.api.auth_dependencies import (
    get_jwt_validator,
)

from app.security.jwt_validator import JWTValidator


BASE = "/api/v1/chat"

USER_A = str(uuid4())
USER_B = str(uuid4())

QUESTION = "내일 운동 루틴 추천해줘"

KEY = "authenticated-request-key-001"


class MockKeyProvider:

    def __init__(self, public_key):

        self.public_key = public_key

    async def get_key(self, kid):

        return self.public_key


@pytest.fixture(scope="module")
def signing_key():

    return rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )


def make_headers(
    signing_key,
    user_id,
    **extra_claims,
):

    now = int(time.time())

    claims = {
        "sub": user_id,
        "iss": "barofit-identity",
        "aud": ["barofit-api"],
        "iat": now,
        "exp": now + 900,
        "jti": str(uuid4()),
        "role": "USER",
    }

    claims.update(extra_claims)

    token = jwt.encode(
        claims,
        signing_key,
        algorithm="RS256",
        headers={"kid": "local-test"},
    )

    return {
        "Authorization": f"Bearer {token}",
    }


@pytest.fixture
def authenticated_client(monkeypatch, signing_key):

    root = Path.cwd() / "data"

    root.mkdir(exist_ok=True)

    with tempfile.TemporaryDirectory(
        prefix="authenticated-chat-",
        dir=root,
    ) as directory:

        database = Path(directory) / "chat.db"

        settings = {
            "APP_ENV": "local",
            "USE_MOCK_API": "true",
            "USE_MOCK_LLM": "true",
            "USE_MCP_TOOLS": "true",
            "USE_PERSISTENT_SESSIONS": "true",
            "USE_USAGE_LIMITS": "true",
            "USE_IDEMPOTENCY": "true",
            "USE_JWT_AUTH": "true",
            "SESSION_DATABASE_PATH": str(database),
            "JWT_JWKS_URL": (
                "https://identity.test/.well-known/jwks.json"
            ),
        }

        for key, value in settings.items():
            monkeypatch.setenv(key, value)

        get_settings.cache_clear()
        create_persistent_manager.cache_clear()

        validator = JWTValidator(
            MockKeyProvider(
                signing_key.public_key()
            )
        )

        old_overrides = app.dependency_overrides.copy()

        app.dependency_overrides[
            get_jwt_validator
        ] = lambda: validator

        # 시작 시 인증 설정 검증도 테스트용 공개키 사용
        monkeypatch.setattr(
            "app.services.usage_runtime.get_jwt_validator",
            lambda: validator,
        )

        try:

            with TestClient(app) as client:

                yield client

        finally:

            app.dependency_overrides.clear()

            app.dependency_overrides.update(
                old_overrides
            )

            create_persistent_manager.cache_clear()
            get_settings.cache_clear()


@pytest.fixture
def headers_a(signing_key):

    return make_headers(signing_key, USER_A)


@pytest.fixture
def headers_b(signing_key):

    return make_headers(signing_key, USER_B)


def create_session(client, headers):

    response = client.post(
        f"{BASE}/sessions",
        headers=headers,
    )

    assert response.status_code == 201, response.text

    return response.json()["session_id"]


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("POST", BASE, {"message": QUESTION}),
        ("POST", BASE + "/stream", {"message": QUESTION}),
        ("POST", BASE + "/sessions", None),
        ("GET", BASE + "/sessions", None),
        ("GET", BASE + "/usage", None),
        (
            "GET",
            BASE + "/sessions/" + str(uuid4()),
            None,
        ),
        (
            "DELETE",
            BASE + "/sessions/" + str(uuid4()),
            None,
        ),
    ],
)
def test_all_endpoints_require_auth(
    authenticated_client,
    method,
    path,
    body,
):

    response = authenticated_client.request(
        method,
        path,
        json=body,
    )

    assert response.status_code == 401


def test_invalid_token_rejected(authenticated_client):

    response = authenticated_client.get(
        f"{BASE}/usage",
        headers={
            "Authorization": "Bearer invalid-token"
        },
    )

    assert response.status_code == 401


def test_expired_token_rejected(
    authenticated_client,
    signing_key,
):

    now = int(time.time())

    response = authenticated_client.get(
        f"{BASE}/usage",
        headers=make_headers(
            signing_key,
            USER_A,
            iat=now - 1000,
            exp=now - 100,
        ),
    )

    assert response.status_code == 401


def test_independent_session_lists(
    authenticated_client,
    headers_a,
    headers_b,
):

    client = authenticated_client

    sid_a = create_session(client, headers_a)
    sid_b = create_session(client, headers_b)

    result_a = client.get(
        f"{BASE}/sessions",
        headers=headers_a,
    ).json()

    result_b = client.get(
        f"{BASE}/sessions",
        headers=headers_b,
    ).json()

    assert result_a["total"] == 1
    assert result_b["total"] == 1

    assert result_a["items"][0]["session_id"] == sid_a
    assert result_b["items"][0]["session_id"] == sid_b


def test_cross_user_history_blocked(
    authenticated_client,
    headers_a,
    headers_b,
):

    client = authenticated_client

    sid = create_session(client, headers_a)

    response = client.get(
        f"{BASE}/sessions/{sid}",
        headers=headers_b,
    )

    assert response.status_code == 404


def test_cross_user_delete_blocked(
    authenticated_client,
    headers_a,
    headers_b,
):

    client = authenticated_client

    sid = create_session(client, headers_a)

    response = client.delete(
        f"{BASE}/sessions/{sid}",
        headers=headers_b,
    )

    assert response.status_code == 404

    assert client.get(
        f"{BASE}/sessions/{sid}",
        headers=headers_a,
    ).status_code == 200


@pytest.mark.parametrize(
    "endpoint",
    [BASE, BASE + "/stream"],
)
def test_cross_user_chat_blocked(
    authenticated_client,
    headers_a,
    headers_b,
    endpoint,
):

    client = authenticated_client

    sid = create_session(client, headers_a)

    response = client.post(
        endpoint,
        headers=headers_b,
        json={
            "message": QUESTION,
            "session_id": sid,
        },
    )

    assert response.status_code == 404

    usage = client.get(
        f"{BASE}/usage",
        headers=headers_b,
    ).json()

    assert usage["used"] == 0
    assert usage["reserved"] == 0


def test_user_usage_isolated(
    authenticated_client,
    headers_a,
    headers_b,
):

    client = authenticated_client

    response = client.post(
        BASE,
        headers=headers_a,
        json={"message": QUESTION},
    )

    assert response.status_code == 200
    assert response.json()["success"] is True

    a = client.get(
        f"{BASE}/usage",
        headers=headers_a,
    ).json()

    b = client.get(
        f"{BASE}/usage",
        headers=headers_b,
    ).json()

    assert a["used"] == 1
    assert b["used"] == 0


def test_same_idempotency_key_independent_users(
    authenticated_client,
    headers_a,
    headers_b,
):

    client = authenticated_client

    headers_a = {
        **headers_a,
        "Idempotency-Key": KEY,
    }

    headers_b = {
        **headers_b,
        "Idempotency-Key": KEY,
    }

    payload = {"message": QUESTION}

    first = client.post(
        BASE,
        headers=headers_a,
        json=payload,
    )

    second = client.post(
        BASE,
        headers=headers_b,
        json=payload,
    )

    assert first.status_code == 200
    assert second.status_code == 200

    assert first.json()["success"] is True
    assert second.json()["success"] is True

    assert (
        first.json()["session_id"]
        != second.json()["session_id"]
    )

    replay = client.post(
        BASE,
        headers=headers_a,
        json=payload,
    )

    assert replay.json() == first.json()

    assert client.get(
        f"{BASE}/usage",
        headers=headers_a,
    ).json()["used"] == 1

    assert client.get(
        f"{BASE}/usage",
        headers=headers_b,
    ).json()["used"] == 1


def test_authenticated_sse(
    authenticated_client,
    headers_a,
    headers_b,
):

    client = authenticated_client

    response = client.post(
        f"{BASE}/stream",
        headers=headers_a,
        json={"message": QUESTION},
    )

    assert response.status_code == 200

    done = None

    for block in response.text.split("\n\n"):

        if block.startswith("event: done\n"):

            data = block.split("data: ", 1)[1]
            done = json.loads(data)

    assert done is not None
    assert done["success"] is True

    sid = done["session_id"]

    assert client.get(
        f"{BASE}/sessions/{sid}",
        headers=headers_a,
    ).status_code == 200

    assert client.get(
        f"{BASE}/sessions/{sid}",
        headers=headers_b,
    ).status_code == 404

    assert client.get(
        f"{BASE}/usage",
        headers=headers_a,
    ).json()["used"] == 1

    assert client.get(
        f"{BASE}/usage",
        headers=headers_b,
    ).json()["used"] == 0


def test_security_quota_exhaustion_isolation(
    authenticated_client,
    headers_a,
    headers_b,
):

    client = authenticated_client

    # 사용자 A의 주간 사용량 소진
    for _ in range(5):

        response = client.post(
            BASE,
            headers=headers_a,
            json={"message": QUESTION},
        )

        assert response.status_code == 200
        assert response.json()["success"] is True

    blocked = client.post(
        BASE,
        headers=headers_a,
        json={"message": QUESTION},
    )

    assert blocked.status_code == 429

    # 사용자 B는 독립적으로 이용 가능
    response_b = client.post(
        BASE,
        headers=headers_b,
        json={"message": QUESTION},
    )

    assert response_b.status_code == 200
    assert response_b.json()["success"] is True

    a = client.get(
        BASE + "/usage",
        headers=headers_a,
    ).json()

    b = client.get(
        BASE + "/usage",
        headers=headers_b,
    ).json()

    assert a["used"] == 5
    assert b["used"] == 1

    assert a["reserved"] == 0
    assert b["reserved"] == 0


def test_security_replay_after_quota_exhaustion(
    authenticated_client,
    headers_a,
):

    client = authenticated_client

    keyed_headers = {
        **headers_a,
        "Idempotency-Key": "security-replay-quota-001",
    }

    payload = {"message": QUESTION}

    first = client.post(
        BASE,
        headers=keyed_headers,
        json=payload,
    )

    assert first.status_code == 200
    assert first.json()["success"] is True

    for _ in range(4):

        result = client.post(
            BASE,
            headers=headers_a,
            json=payload,
        )

        assert result.status_code == 200
        assert result.json()["success"] is True

    replay = client.post(
        BASE,
        headers=keyed_headers,
        json=payload,
    )

    assert replay.status_code == 200
    assert replay.json() == first.json()

    status = client.get(
        BASE + "/usage",
        headers=headers_a,
    ).json()

    assert status["used"] == 5
    assert status["reserved"] == 0


def test_security_rest_to_sse_replay(
    authenticated_client,
    headers_a,
):

    client = authenticated_client

    headers = {
        **headers_a,
        "Idempotency-Key": "security-rest-sse-replay-001",
    }

    payload = {"message": QUESTION}

    first = client.post(
        BASE,
        headers=headers,
        json=payload,
    )

    assert first.status_code == 200
    assert first.json()["success"] is True

    stream = client.post(
        BASE + "/stream",
        headers=headers,
        json=payload,
    )

    assert stream.status_code == 200

    assert stream.headers.get(
        "X-Idempotency-Replayed"
    ) == "true"

    done = None

    for block in stream.text.split("\n\n"):

        if block.startswith("event: done\n"):

            done = json.loads(
                block.split("data: ", 1)[1]
            )

    assert done is not None
    assert done["session_id"] == first.json()["session_id"]

    status = client.get(
        BASE + "/usage",
        headers=headers_a,
    ).json()

    assert status["used"] == 1
    assert status["reserved"] == 0


def test_security_cross_user_key_and_session(
    authenticated_client,
    headers_a,
    headers_b,
):

    client = authenticated_client

    sid = create_session(client, headers_a)

    headers = {
        **headers_b,
        "Idempotency-Key": "security-cross-owner-key-001",
    }

    response = client.post(
        BASE,
        headers=headers,
        json={
            "message": QUESTION,
            "session_id": sid,
        },
    )

    assert response.status_code == 404

    usage = client.get(
        BASE + "/usage",
        headers=headers_b,
    ).json()

    assert usage["used"] == 0
    assert usage["reserved"] == 0

    history = client.get(
        BASE + f"/sessions/{sid}",
        headers=headers_a,
    )

    assert history.status_code == 200
    assert history.json()["messages"] == []


def test_security_forged_access_token(
    authenticated_client,
):

    forged_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    forged_headers = make_headers(
        forged_key,
        USER_A,
    )

    response = authenticated_client.get(
        BASE + "/usage",
        headers=forged_headers,
    )

    assert response.status_code == 401


def test_security_refresh_token_rejected(
    authenticated_client,
):

    response = authenticated_client.get(
        BASE + "/usage",
        headers={
            "Authorization": "Bearer " + "a" * 43,
        },
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "claim,value",
    [
        ("iss", "untrusted-identity"),
        ("aud", ["untrusted-api"]),
        ("role", "ADMIN"),
        ("sub", "mock-user"),
    ],
)
def test_security_invalid_identity_claims(
    authenticated_client,
    signing_key,
    claim,
    value,
):

    headers = make_headers(
        signing_key,
        USER_A,
        **{claim: value},
    )

    response = authenticated_client.get(
        BASE + "/usage",
        headers=headers,
    )

    assert response.status_code == 401
