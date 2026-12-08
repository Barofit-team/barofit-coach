from app.config import get_settings

from app.security.auth_runtime import validate_auth_mode

from app.agent.persistent_session import (
    PersistentSessionManager,
)

from app.repositories.idempotency_repository import (
    IdempotencyRepository,
)

from app.repositories.ownership import (
    MOCK_USER_ID,
    validate_owner_id,
    has_ownership_schema,
)

from app.services.idempotency_service import (
    IdempotencyService,
)


def get_idempotency_service(
    manager,
    *,
    user_id=MOCK_USER_ID,
):

    settings = get_settings()

    if not settings.use_idempotency:
        return None

    # 실제 연결에서도 기존 인증 승인 정책 적용
    if not settings.use_mock_api:

        validate_auth_mode(settings)

    if (
        settings.app_env != "local"
        or not settings.use_persistent_sessions
        or not settings.use_usage_limits
        or not isinstance(
            manager,
            PersistentSessionManager,
        )
    ):

        raise RuntimeError(
            "Idempotency requires local persistence "
            "and usage limits"
        )

    user_id = validate_owner_id(user_id)

    database = manager.repository.database

    if user_id != MOCK_USER_ID:

        with database.connection() as connection:

            if not has_ownership_schema(connection):

                raise RuntimeError(
                    "Ownership schema is required"
                )

    # Repository만 공유
    repository = getattr(
        manager,
        "_idempotency_repository",
        None,
    )

    if repository is None:

        repository = IdempotencyRepository(database)

        manager._idempotency_repository = repository

    # 기존 Mock 서비스 호환성 유지
    if user_id == MOCK_USER_ID:

        service = getattr(
            manager,
            "_idempotency_service",
            None,
        )

        if service is None:

            service = IdempotencyService(
                repository,
                user_id=user_id,
            )

            manager._idempotency_service = service

        return service

    # 인증된 사용자는 요청별 독립 서비스 사용
    return IdempotencyService(
        repository,
        user_id=user_id,
    )
