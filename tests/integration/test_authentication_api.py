import time

from uuid import uuid4

import jwt
import pytest

from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient

from cryptography.hazmat.primitives.asymmetric import rsa

from app.api.auth_dependencies import (
    require_authenticated_user,
    get_jwt_validator,
)

from app.security.auth_policy import (
    AuthenticationUnavailableError,
)

from app.security.jwt_validator import JWTValidator


class LocalProvider:

    def __init__(self, public_key):

        self.public_key = public_key

    async def get_key(self, kid):

        return self.public_key


class UnavailableProvider:

    async def get_key(self, kid):

        raise AuthenticationUnavailableError(
            "Test failure"
        )


@pytest.fixture(scope="module")
def keys():

    private = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    return private, private.public_key()


@pytest.fixture
def token(keys):

    now = int(time.time())

    claims = {
        "sub": str(uuid4()),
        "iss": "barofit-identity",
        "aud": ["barofit-api"],
        "iat": now,
        "exp": now + 900,
        "jti": str(uuid4()),
        "role": "USER",
    }

    value = jwt.encode(
        claims,
        keys[0],
        algorithm="RS256",
        headers={"kid": "test-kid"},
    )

    return value, claims


@pytest.fixture
def auth_app(keys):

    # 운영 Chat API와 분리된 검증용 앱
    app = FastAPI()

    validator = JWTValidator(
        LocalProvider(keys[1])
    )

    app.dependency_overrides[
        get_jwt_validator
    ] = lambda: validator

    @app.get("/protected")

    async def protected(
        principal=Depends(
            require_authenticated_user
        ),
    ):

        return {
            "user_id": principal.owner_id,
            "role": principal.role,
        }

    return app


@pytest.fixture
def client(auth_app):

    with TestClient(auth_app) as client:

        yield client


def test_authenticated_request(client, token):

    value, claims = token

    response = client.get(
        "/protected",
        headers={
            "Authorization": f"Bearer {value}"
        },
    )

    assert response.status_code == 200

    assert response.json() == {
        "user_id": claims["sub"],
        "role": "USER",
    }

    assert value not in response.text


def test_missing_authorization(client):

    response = client.get("/protected")

    assert response.status_code == 401

    assert response.json()["detail"]["code"] == (
        "AUTH_INVALID_TOKEN"
    )

    assert response.headers[
        "WWW-Authenticate"
    ] == "Bearer"


def test_invalid_token(client):

    response = client.get(
        "/protected",
        headers={
            "Authorization": "Bearer invalid"
        },
    )

    assert response.status_code == 401


def test_unsupported_auth_scheme(client):

    response = client.get(
        "/protected",
        headers={
            "Authorization": "Basic invalid"
        },
    )

    assert response.status_code == 401


def test_duplicate_authorization(client, token):

    value, _ = token

    response = client.get(
        "/protected",
        headers=[
            ("Authorization", f"Bearer {value}"),
            ("Authorization", f"Bearer {value}"),
        ],
    )

    assert response.status_code == 401


def test_jwks_unavailable(
    auth_app, token
):

    validator = JWTValidator(
        UnavailableProvider()
    )

    auth_app.dependency_overrides[
        get_jwt_validator
    ] = lambda: validator

    value, _ = token

    with TestClient(auth_app) as client:

        response = client.get(
            "/protected",
            headers={
                "Authorization": f"Bearer {value}"
            },
        )

    assert response.status_code == 503

    assert response.json()["detail"]["code"] == (
        "AUTH_SERVICE_UNAVAILABLE"
    )


def test_missing_auth_configuration(
    auth_app, token
):

    auth_app.dependency_overrides[
        get_jwt_validator
    ] = lambda: None

    value, _ = token

    with TestClient(auth_app) as client:

        response = client.get(
            "/protected",
            headers={
                "Authorization": f"Bearer {value}"
            },
        )

    assert response.status_code == 503


def test_openapi_security_scheme(auth_app):

    schema = auth_app.openapi()

    schemes = schema[
        "components"
    ]["securitySchemes"]

    assert schemes["HTTPBearer"]["type"] == "http"
    assert schemes["HTTPBearer"]["scheme"] == "bearer"
