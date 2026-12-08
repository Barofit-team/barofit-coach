from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


KST = ZoneInfo("Asia/Seoul")

WEEKLY_CHAT_LIMIT = 5

MOCK_USAGE_USER_ID = "mock-user"


@dataclass(frozen=True)
class UsageWindow:

    week_start: str

    starts_at: datetime

    resets_at: datetime


def get_week_window(now=None):

    # 시간대가 포함된 UTC 시각을 기본으로 사용
    if now is None:

        now = datetime.now(timezone.utc)

    if now.tzinfo is None or now.utcoffset() is None:

        raise ValueError(
            "Timezone-aware datetime required"
        )

    local = now.astimezone(KST)

    # KST 기준 해당 주 월요일 자정 계산
    monday = (
        local - timedelta(
            days=local.weekday()
        )
    ).replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )

    next_monday = monday + timedelta(days=7)

    return UsageWindow(
        week_start=monday.date().isoformat(),
        starts_at=monday,
        resets_at=next_monday,
    )
