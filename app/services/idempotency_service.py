from app.repositories.ownership import validate_owner_id

from app.repositories.idempotency_repository import (
    IdempotencyRepository,
    IdempotencyConflictError,
)

from app.services.idempotency_policy import (
    validate_idempotency_key,
    create_request_fingerprint,
)

from app.services.error_policy import ChatRequestError

from app.services.usage_policy import MOCK_USAGE_USER_ID

from app.schemas.chat import ChatResponse


class IdempotencyService:

    def __init__(
        self,
        repository: IdempotencyRepository,
        user_id=MOCK_USAGE_USER_ID,
    ):

        self.repository = repository
        self._user_id = validate_owner_id(user_id)

    @property
    def user_id(self):

        # 요청별 사용자 범위를 유지
        return self._user_id

    def begin(self, key, request):

        key = validate_idempotency_key(key)

        if key is None:

            return {
                "action": "execute",
                "key": None,
                "attempt_id": None,
            }

        fingerprint = create_request_fingerprint(
            request.message,
            request.session_id,
        )

        try:

            result = self.repository.begin(
                self.user_id,
                key,
                fingerprint,
            )

        except IdempotencyConflictError:

            raise ChatRequestError(
                "idempotency_conflict"
            ) from None

        action = result["action"]

        if action == "in_progress":

            raise ChatRequestError(
                "request_in_progress"
            )

        if action == "deleted":

            raise ChatRequestError(
                "session_not_found"
            )

        if action == "replay":

            result["response"] = (
                ChatResponse.model_validate(
                    result["response"]
                )
            )

        return {
            **result,
            "key": key,
        }

    def bind_session(
        self,
        key,
        attempt_id,
        session_id,
    ):

        if key is None:
            return

        self.repository.bind_session(
            self.user_id,
            key,
            attempt_id,
            session_id,
        )

    def fail(self, key, attempt_id):

        if key is None:
            return False

        return self.repository.fail(
            self.user_id,
            key,
            attempt_id,
        )
