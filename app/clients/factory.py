from urllib.parse import urlparse

from app.config import get_settings
from app.clients.barofit_api import BarofitAPIClient
from app.clients.exceptions import BarofitAuthenticationError
from app.clients.mock_transport import create_mock_transport


def create_api_client(
    access_token: str | None = None,
) -> BarofitAPIClient:

    settings = get_settings()

    if settings.use_mock_api:
        if settings.app_env != "local":
            raise RuntimeError(
                "Mock API is only allowed in local mode"
            )

        return BarofitAPIClient(
            access_token="mock-token",
            base_url="http://mock.barofit.invalid",
            transport=create_mock_transport(),
        )

    if not access_token:
        raise BarofitAuthenticationError(
            "Access token is required"
        )

    parsed = urlparse(settings.barofit_api_base_url)

    is_local = parsed.hostname in (
        "localhost",
        "127.0.0.1",
        "::1",
    )

    if parsed.scheme != "https":
        if not (
            settings.app_env == "local"
            and parsed.scheme == "http"
            and is_local
        ):
            raise RuntimeError(
                "HTTPS is required for remote backend requests"
            )

    return BarofitAPIClient(
        access_token=access_token,
    )
