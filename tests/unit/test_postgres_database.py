import pytest
from pydantic import SecretStr

from app.config import Settings
from app.repositories.postgres_database import (
    HybridRow,
    POSTGRES_SCHEMA_VERSION,
    _PgConnectionAdapter,
    translate_qmark_to_pyformat,
)
from app.security.auth_runtime import validate_live_auth_mode


def test_translate_qmark_to_pyformat_respects_quotes_and_percent():
    sql = "SELECT * FROM chat_sessions WHERE session_id = ? AND title != 'what?' AND content LIKE '%100%' AND user_id = ?"
    translated = translate_qmark_to_pyformat(sql)
    assert translated == (
        "SELECT * FROM chat_sessions WHERE session_id = %s "
        "AND title != 'what?' AND content LIKE '%%100%%' AND user_id = %s"
    )


def test_hybrid_row_supports_name_and_index():
    row = HybridRow(session_id="abc", count=3)
    assert row["session_id"] == "abc"
    assert row["count"] == 3
    assert row[0] == "abc"
    assert row[1] == 3


def test_pg_connection_adapter_translates_sqlite_pragmas_and_begin_immediate():
    executed = []

    class FakeRawConn:
        def execute(self, sql, params=None):
            executed.append((sql, params))
            return "cursor"

    adapter = _PgConnectionAdapter(FakeRawConn())

    adapter.execute("BEGIN IMMEDIATE")
    assert executed[-1][0] == "SELECT pg_advisory_xact_lock(hashtext('barofit_coach_write'))"

    ver_cursor = adapter.execute("PRAGMA user_version")
    assert ver_cursor.fetchone()[0] == POSTGRES_SCHEMA_VERSION

    adapter.execute("SELECT * FROM chat_sessions WHERE session_id = ?", ("s1",))
    assert executed[-1] == ("SELECT * FROM chat_sessions WHERE session_id = %s", ("s1",))


def test_settings_build_postgres_dsn():
    settings = Settings(
        db_host="barofit-prod-postgres.example.rds.amazonaws.com",
        db_port=5432,
        db_name="barofit",
        db_username="coach_user",
        db_password=SecretStr("p@ss/word"),
        db_sslmode="require",
    )
    assert settings.has_postgres_config() is True
    assert settings.build_postgres_dsn() == (
        "postgresql://coach_user:p%40ss%2Fword@"
        "barofit-prod-postgres.example.rds.amazonaws.com:5432/barofit?sslmode=require"
    )


def test_validate_live_auth_mode_allows_postgres_without_live_dev_path(monkeypatch):
    from app.security.auth_config import AuthSettings

    monkeypatch.setattr(
        "app.security.auth_config.get_auth_settings",
        lambda: AuthSettings(
            jwt_jwks_url="https://api.barofit.cloud/.well-known/jwks.json",
            jwt_allow_local_http=False,
        ),
    )

    settings = Settings(
        app_env="local",
        enable_live_backend=True,
        use_mock_api=False,
        use_mock_llm=True,
        use_jwt_auth=True,
        use_mcp_tools=True,
        use_persistent_sessions=True,
        use_usage_limits=True,
        use_idempotency=True,
        barofit_api_base_url="https://api.barofit.cloud",
        live_backend_approved_origin="https://api.barofit.cloud",
        live_backend_jwks_url="https://api.barofit.cloud/.well-known/jwks.json",
        db_host="barofit-prod-postgres.example.rds.amazonaws.com",
        db_username="coach_user",
        db_password=SecretStr("secret"),
    )
    validate_live_auth_mode(settings)
