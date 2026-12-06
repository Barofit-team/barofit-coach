from functools import lru_cache

from pydantic_settings import (
    BaseSettings,
    SettingsConfigDict,
)


class AuthSettings(BaseSettings):

    jwt_jwks_url: str = ""

    jwt_allow_local_http: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache(maxsize=1)
def get_auth_settings():

    return AuthSettings()
