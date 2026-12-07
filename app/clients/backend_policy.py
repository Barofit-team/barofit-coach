from urllib.parse import urlsplit


def normalize_backend_origin(value):

    if not isinstance(value, str) or not value:

        raise ValueError("Backend origin is required")

    if (
        value != value.strip()
        or "\\" in value
        or any(
            ord(char) <= 32 or ord(char) == 127
            for char in value
        )
    ):

        raise ValueError("Invalid backend origin")

    try:

        parsed = urlsplit(value)

        port = parsed.port

    except ValueError:

        raise ValueError(
            "Invalid backend origin"
        ) from None

    if parsed.scheme != "https":

        raise ValueError("HTTPS is required")

    if not parsed.hostname:

        raise ValueError("Backend hostname is required")

    if (
        parsed.username is not None
        or parsed.password is not None
    ):

        raise ValueError(
            "URL credentials are not allowed"
        )

    if (
        parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or "?" in value
        or "#" in value
    ):

        raise ValueError(
            "Backend URL must be an origin"
        )

    if port not in (None, 443):

        raise ValueError(
            "Unsupported backend HTTPS port"
        )

    hostname = parsed.hostname

    if (
        not hostname.isascii()
        or "%" in hostname
        or ":" in hostname
        or hostname.endswith(".")
    ):

        raise ValueError(
            "Invalid backend hostname"
        )

    return f"https://{hostname}"


def validate_backend_origin(
    base_url,
    trusted_origins,
):

    origin = normalize_backend_origin(base_url)

    allowed = {
        normalize_backend_origin(value)
        for value in trusted_origins
    }

    # 정확히 일치하는 Origin만 허용
    if origin not in allowed:

        raise ValueError(
            "Backend origin is not trusted"
        )

    return origin
