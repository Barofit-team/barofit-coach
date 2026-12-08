from app.repositories.usage_repository import (
    UsageRepository,
)

from app.repositories.ownership import (
    validate_owner_id,
)

from app.services.usage_policy import (
    WEEKLY_CHAT_LIMIT,
    MOCK_USAGE_USER_ID,
    get_week_window,
)


class UsageService:

    def __init__(
        self,
        repository: UsageRepository,
        weekly_limit=WEEKLY_CHAT_LIMIT,
        *,
        user_id=MOCK_USAGE_USER_ID,
    ):

        self.repository = repository
        self.weekly_limit = weekly_limit

        self._user_id = validate_owner_id(user_id)

    @property
    def user_id(self):

        return self._user_id

    def get_status(self, now=None):

        window = get_week_window(now)

        # 현재 인증된 사용자의 사용량만 조회
        usage = self.repository.get_usage(
            user_id=self.user_id,
            week_start=window.week_start,
            limit=self.weekly_limit,
        )

        return {
            **usage,
            "week_start": window.week_start,
            "starts_at": window.starts_at.isoformat(),
            "resets_at": window.resets_at.isoformat(),
            "mock_mode": True,
        }

    def reserve(self, channel, now=None):

        window = get_week_window(now)

        return self.repository.reserve(
            user_id=self.user_id,
            week_start=window.week_start,
            channel=channel,
            limit=self.weekly_limit,
        )

    def commit(self, request_id):

        return self.repository.commit(
            request_id,
            user_id=self.user_id,
        )

    def release(self, request_id):

        return self.repository.release(
            request_id,
            user_id=self.user_id,
        )

    def release_if_reserved(self, request_id):

        return self.repository.release_if_reserved(
            request_id,
            user_id=self.user_id,
        )
