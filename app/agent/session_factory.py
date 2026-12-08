from app.security.auth_runtime import validate_auth_mode

from app.repositories.ownership_migration import (
    migrate_ownership_schema,
)

from pathlib import Path
from functools import lru_cache

from app.config import get_settings

from app.agent.session import (
    session_manager,
)

from app.agent.persistent_session import (
    PersistentSessionManager,
)

from app.repositories.database import (
    SQLiteDatabase,
    PROJECT_ROOT,
)

from app.repositories.postgres_database import (
    PostgresDatabase,
)

from app.repositories.session_repository import (
    SessionRepository,
)


@lru_cache(maxsize=1)
def create_persistent_manager(database_path):

    database = SQLiteDatabase(
        database_path
    )

    repository = SessionRepository(
        database
    )

    return PersistentSessionManager(
        repository
    )


@lru_cache(maxsize=1)
def create_postgres_persistent_manager(dsn, min_size=1, max_size=4):

    database = PostgresDatabase(
        dsn,
        min_size=min_size,
        max_size=max_size,
    )

    repository = SessionRepository(
        database
    )

    return PersistentSessionManager(
        repository
    )


def get_configured_session_manager():

    settings = get_settings()

    validate_auth_mode(settings)

    # 기존 메모리 기반 모드 유지
    if not settings.use_persistent_sessions:

        return session_manager

    # 운영 및 실제 사용자 데이터 접근 방지
    if settings.app_env != "local":

        raise RuntimeError(
            "Persistence requires local mock mode"
        )

    if settings.has_postgres_config():
        return create_postgres_persistent_manager(
            settings.build_postgres_dsn(),
            settings.db_pool_min_size,
            settings.db_pool_max_size,
        )

    path = Path(
        settings.session_database_path
    ).expanduser()

    if not path.is_absolute():
        path = PROJECT_ROOT / path

    path = path.resolve()

    # Mock 환경에서 실제 연동용 DB 사용 금지
    live_root = (
        PROJECT_ROOT / "data" / "live-dev"
    ).resolve()

    if (
        settings.use_mock_api
        and path.is_relative_to(live_root)
    ):

        raise RuntimeError(
            "Mock mode cannot use live backend database"
        )

    # 로컬 데이터 디렉터리 이외의 파일 접근 제한
    allowed_root = (
        PROJECT_ROOT / "data"
    ).resolve()

    if not path.is_relative_to(allowed_root):

        raise RuntimeError(
            "Database must be inside project data directory"
        )

    if path.suffix not in {
        ".db",
        ".sqlite",
        ".sqlite3",
    }:

        raise RuntimeError(
            "Unsupported database extension"
        )

    manager = create_persistent_manager(
        str(path)
    )

    if settings.use_jwt_auth:

        database = manager.repository.database

        with database.connection() as conn:

            version = conn.execute(
                "PRAGMA user_version"
            ).fetchone()[0]

        if version != 4:

            migrate_ownership_schema(database)

    return manager
