"""실제 개발 Backend 연결 승인 정책."""

import re

from dataclasses import dataclass
from urllib.parse import urlsplit


class LiveBackendPolicyError(ValueError):
    """실제 Backend 연결 정책 위반."""


@dataclass(frozen=True, slots=True)
class LiveBackendPolicy:

    enabled: bool = False

    approved_origin: str = ""

    jwks_url: str = ""

    def validate(self, *, app_env, base_url):

        # 실제 연결은 명시적인 승인 후에만 허용
        if self.enabled is not True:

            raise LiveBackendPolicyError(
                "Live backend is not approved"
            )

        # 운영 환경 자동 활성화 방지
        if app_env != "local":

            raise LiveBackendPolicyError(
                "Live backend requires local development"
            )

        approved = validate_https_origin(
            self.approved_origin
        )

        requested = validate_https_origin(
            base_url
        )

        if requested != approved:

            raise LiveBackendPolicyError(
                "Backend origin is not approved"
            )

        validate_jwks_url(
            self.jwks_url
        )

        return approved


def parse_https_url(value):

    if (
        type(value) is not str
        or not value
        or len(value) > 2048
        or value != value.strip()
        or "\\" in value
        or "%" in value
        or any(
            ord(char) <= 32 or ord(char) == 127
            for char in value
        )
    ):

        raise LiveBackendPolicyError(
            "Invalid HTTPS address"
        )

    try:

        parsed = urlsplit(value)

        hostname = parsed.hostname

        port = parsed.port

    except ValueError:

        raise LiveBackendPolicyError(
            "Invalid HTTPS address"
        ) from None

    if (
        parsed.scheme != "https"
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or port not in (None, 443)
    ):

        raise LiveBackendPolicyError(
            "Unsafe HTTPS address"
        )

    # IP 주소 및 localhost 대신 승인된 DNS 이름 사용
    labels = hostname.split(".")

    if (
        len(labels) < 2
        or len(hostname) > 253
        or not any(char.isalpha() for char in labels[-1])
        or any(
            not re.fullmatch(
                r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",
                label,
            )
            for label in labels
        )
    ):

        raise LiveBackendPolicyError(
            "Invalid backend DNS hostname"
        )

    if (
        hostname == "localhost"
        or hostname.endswith(".localhost")
        or hostname.endswith(".local")
        or hostname.endswith(".internal")
    ):

        raise LiveBackendPolicyError(
            "Local hostname is not approved"
        )

    return parsed


def validate_https_origin(value):

    parsed = parse_https_url(value)

    # Backend 주소는 Origin만 허용
    if parsed.path not in ("", "/"):

        raise LiveBackendPolicyError(
            "Backend origin must not contain a path"
        )

    return f"https://{parsed.hostname}"


def validate_jwks_url(value):

    parsed = parse_https_url(value)

    if not parsed.path or parsed.path == "/":

        raise LiveBackendPolicyError(
            "JWKS endpoint path is required"
        )

    if any(
        part in (".", "..")
        for part in parsed.path.split("/")
    ):

        raise LiveBackendPolicyError(
            "Invalid JWKS endpoint path"
        )

    return value
