from app.config import get_settings

from app.security.auth_runtime import validate_auth_mode

from app.agent.persistent_session import (
    PersistentSessionManager,
)

from app.repositories.usage_repository import (
    UsageRepository,
)

from app.repositories.ownership import (
    MOCK_USER_ID,
    validate_owner_id,
    has_ownership_schema,
)

from app.services.usage_service import (
    UsageService,
)


def get_usage_service(
    manager,
    *,
    user_id=MOCK_USER_ID,
):

    settings = get_settings()

    if not settings.use_usage_limits:
        return None

    # 실제 연결에서도 기존 인증 승인 정책 적용
    if not settings.use_mock_api:

        validate_auth_mode(settings)

    if (
        settings.app_env != "local"
        or not settings.use_persistent_sessions
        or not isinstance(
            manager,
            PersistentSessionManager,
        )
    ):

        raise RuntimeError(
            "Usage limits require local SQLite persistence"
        )

    user_id = validate_owner_id(user_id)

    database = manager.repository.database

    if user_id != MOCK_USER_ID:

        with database.connection() as connection:

            if not has_ownership_schema(connection):

                raise RuntimeError(
                    "Authenticated usage requires ownership schema"
                )

    # Repository만 공유하고 사용자별 Service는 분리
    repository = getattr(
        manager,
        "_usage_repository",
        None,
    )

    if repository is None:

        repository = UsageRepository(database)

        manager._usage_repository = repository

    # 기존 Mock 서비스 호환성 유지
    if user_id == MOCK_USER_ID:

        service = getattr(
            manager,
            "_usage_service",
            None,
        )

        if service is None:

            service = UsageService(
                repository,
                user_id=user_id,
            )

            manager._usage_service = service

        return service

    return UsageService(
        repository,
        user_id=user_id,
    )
