from app.repositories.ownership import MOCK_USER_ID

import logging
import sqlite3
from app.repositories.database import DB_ERRORS

from uuid import UUID

from fastapi import HTTPException

from app.schemas.stream import encode_sse

from app.services.error_policy import (
    ChatRequestError,
    build_error_detail,
)

from app.services.idempotency_factory import (
    get_idempotency_service,
)


logger = logging.getLogger(__name__)


class RequestExecution:

    def __init__(self, service=None, result=None):

        self.service = service
        self.result = result or {}

        self.key = self.result.get("key")
        self.attempt_id = self.result.get("attempt_id")

    @property
    def is_replay(self):

        return self.result.get("action") == "replay"

    @property
    def response(self):

        return self.result.get("response")

    def resolve_session_id(self, original_session_id):

        bound = self.result.get("session_id")

        if bound is not None:
            return UUID(str(bound))

        return original_session_id

    def bind_session(self, session_id):

        if self.service is None or self.key is None:
            return

        self.service.bind_session(
            self.key,
            self.attempt_id,
            session_id,
        )

    def completion(self, response):

        if self.service is None or self.key is None:
            return None

        return {
            "user_id": self.service.user_id,
            "key": self.key,
            "attempt_id": self.attempt_id,
            "response": response.model_dump(mode="json"),
        }

    def cleanup(self):

        if (
            self.service is None
            or self.key is None
            or self.attempt_id is None
        ):
            return

        try:

            # 완료된 요청은 변경하지 않음
            self.service.fail(
                self.key,
                self.attempt_id,
            )

        except Exception:

            logger.exception(
                "Failed to finalize idempotency request"
            )


def begin_request_execution(
    manager,
    request,
    key,
    *,
    user_id=MOCK_USER_ID,
):

    try:

        service = get_idempotency_service(
            manager,
            user_id=user_id,
        )

        if service is None:

            if key is not None:

                raise HTTPException(
                    status_code=403,
                    detail="Idempotency is disabled",
                )

            return RequestExecution()

        result = service.begin(
            key,
            request,
        )

        return RequestExecution(
            service,
            result,
        )

    except ChatRequestError as error:

        raise HTTPException(
            status_code=error.status_code,
            detail=error.detail,
        ) from None

    except DB_ERRORS:

        raise HTTPException(
            status_code=503,
            detail=build_error_detail(
                "storage_unavailable"
            ),
        ) from None

    except RuntimeError:

        raise HTTPException(
            status_code=503,
            detail=build_error_detail(
                "storage_unavailable"
            ),
        ) from None


async def replay_sse(response):

    # 저장된 응답을 SSE 이벤트 형식으로 재구성
    yield encode_sse(
        "start",
        {
            "session_id": str(response.session_id),
            "replayed": True,
        },
    )

    yield encode_sse(
        "delta",
        {
            "text": response.answer,
        },
    )

    if response.recommended_routines:

        yield encode_sse(
            "routine_cards",
            {
                "recommended_routines": [
                    card.model_dump(mode="json")
                    for card in response.recommended_routines
                ],
            },
        )

    yield encode_sse(
        "done",
        response.model_dump(mode="json"),
    )


def finalize_request(execution, usage_service, usage_request_id):

    from app.api.usage_helpers import release_pending_usage

    from app.services.request_cleanup import (
        finalize_failed_request,
    )

    # 키 없는 기존 요청은 기존 사용량 처리 유지
    if (
        execution is None
        or execution.service is None
        or execution.key is None
        or execution.attempt_id is None
    ):

        release_pending_usage(
            usage_service,
            usage_request_id,
        )

        return

    try:

        finalize_failed_request(
            database=execution.service.repository.database,
            user_id=execution.service.user_id,
            key=execution.key,
            attempt_id=execution.attempt_id,
            usage_request_id=usage_request_id,
        )

    except Exception:

        # 실패 시 부분 정리를 수행하지 않고 복구 대상으로 유지
        logger.exception(
            "Atomic request cleanup failed"
        )
