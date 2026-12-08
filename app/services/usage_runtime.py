from app.security.auth_runtime import validate_auth_mode

from app.api.auth_dependencies import get_jwt_validator

from app.services.request_cleanup import recover_pending_requests

import os
import fcntl
import logging

from contextlib import asynccontextmanager

from app.config import get_settings

from app.agent.session_factory import (
    get_configured_session_manager,
)

from app.services.usage_factory import (
    get_usage_service,
)


from app.services.idempotency_factory import (
    get_idempotency_service,
)


logger = logging.getLogger(__name__)


def install_usage_recovery(app):

    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):

        settings = get_settings()

        validate_auth_mode(settings)

        if settings.use_jwt_auth:

            validator = get_jwt_validator()

            if validator is None:

                raise RuntimeError(
                    "JWT authentication is not configured"
                )

        descriptor = None

        if settings.use_idempotency and (
            not settings.use_persistent_sessions
            or not settings.use_usage_limits
        ):

            raise RuntimeError(
                "Idempotency requires persistence "
                "and usage limits"
            )

        try:

            if settings.use_usage_limits:

                if not settings.use_persistent_sessions:

                    raise RuntimeError(
                        "Usage limits require persistence"
                    )

                manager = get_configured_session_manager()

                database = manager.repository.database

                if getattr(database, "dialect", "sqlite") == "postgresql":
                    get_usage_service(manager)
                    if settings.use_idempotency:
                        get_idempotency_service(manager)
                else:
                    database_path = database.path

                    lock_path = database_path.with_name(
                        database_path.name + ".usage.lock"
                    )

                    descriptor = os.open(
                        lock_path,
                        os.O_CREAT | os.O_RDWR,
                        0o600,
                    )

                    try:

                        # 동일 DB의 중복 서버 실행 방지
                        fcntl.flock(
                            descriptor,
                            fcntl.LOCK_EX | fcntl.LOCK_NB,
                        )

                    except BlockingIOError:

                        raise RuntimeError(
                            "Another usage-enabled server "
                            "is using this database"
                        ) from None

                    service = get_usage_service(manager)

                    # Version 3 마이그레이션 보장
                    if settings.use_idempotency:

                        get_idempotency_service(manager)

                    recovered = recover_pending_requests(
                        database,
                        include_idempotency=settings.use_idempotency,
                    )

                    logger.info(
                        "Recovered usage reservations: %d",
                        recovered["usage"],
                    )

                    logger.info(
                        "Recovered idempotency requests: %d",
                        recovered["requests"],
                    )

            async with original_lifespan(
                application
            ) as state:

                yield state

        finally:

            if descriptor is not None:

                # 프로세스 종료 시 OS 잠금 해제
                os.close(descriptor)

    app.router.lifespan_context = lifespan
