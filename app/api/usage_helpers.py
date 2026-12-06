from app.repositories.ownership import MOCK_USER_ID

from fastapi import HTTPException

from app.repositories.usage_repository import (
    UsageLimitExceededError,
)

from app.services.usage_factory import (
    get_usage_service,
)


def resolve_usage_service(
    manager,
    *,
    user_id=MOCK_USER_ID,
):

    try:

        return get_usage_service(
            manager,
            user_id=user_id,
        )

    except RuntimeError:

        raise HTTPException(
            status_code=503,
            detail="Usage service unavailable",
        ) from None


def reserve_usage(service, channel):

    if service is None:
        return None

    try:

        return service.reserve(channel)

    except UsageLimitExceededError:

        status = service.get_status()

        raise HTTPException(
            status_code=429,
            detail={
                "code": "weekly_usage_limit_exceeded",
                "message": (
                    "이번 주 무료 이용 횟수를 "
                    "모두 사용했어요."
                ),
                **status,
            },
        ) from None


import logging

from fastapi.responses import StreamingResponse


logger = logging.getLogger(__name__)


def release_pending_usage(service, request_id):

    if service is None or request_id is None:
        return

    try:

        service.release_if_reserved(
            request_id
        )

    except Exception:

        # 정리 실패는 기록하고 서버 재시작 복구 대상으로 유지
        logger.exception(
            "Failed to release pending chat usage"
        )


class UsageStreamingResponse(StreamingResponse):

    def __init__(
        self,
        content,
        *,
        usage_service=None,
        usage_request_id=None,
        request_execution=None,
        **kwargs,
    ):

        super().__init__(content, **kwargs)

        self.usage_service = usage_service
        self.usage_request_id = usage_request_id
        self.request_execution = request_execution

    async def __call__(self, scope, receive, send):

        try:

            await super().__call__(
                scope,
                receive,
                send,
            )

        finally:

            # 실패 상태와 사용량 예약을 함께 정리
            from app.api.idempotency_helpers import finalize_request

            finalize_request(
                self.request_execution,
                self.usage_service,
                self.usage_request_id,
            )
