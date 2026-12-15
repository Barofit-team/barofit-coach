from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


SEOUL = ZoneInfo("Asia/Seoul")

RECENT_WORKOUT_DAYS = 7
POSTURE_HISTORY_DAYS = 30
MAX_POSTURE_SESSIONS = 3
MAX_POSTURE_TREND_SESSIONS = 6
MAX_RECOMMENDATIONS = 3


def resolve_today(value=None):

    if value is None:
        return datetime.now(SEOUL).date()

    if type(value) is not date:
        raise ValueError("Invalid coaching date")

    return value


def get_week_start(value):

    return value - timedelta(
        days=value.weekday()
    )


def get_week_end(value):

    return get_week_start(value) + timedelta(days=6)


def get_history_range(today, days):

    if type(days) is not int or not 1 <= days <= 90:
        raise ValueError("Invalid history range")

    return (
        today - timedelta(days=days - 1),
        today,
    )
