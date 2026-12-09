from datetime import timedelta

from pydantic import ValidationError

from app.clients.adapters import log_validation_error

from app.clients.exceptions import (
    BarofitResponseError,
)

from app.schemas.backend_analytics import (
    DailyStatisticResponse,
    StatisticsSummaryResponse,
)

from app.clients.adapters.workout_normalizer import (
    parse_date,
    validate_history_range,
)


def validate_statistics(model, payload, endpoint):

    try:
        return model.model_validate(payload)

    except ValidationError as exc:
        log_validation_error(endpoint, exc)
        raise BarofitResponseError(
            "Invalid analytics response",
            endpoint=endpoint,
        ) from None


def normalize_daily_statistics(
    payload,
    start_date,
    end_date,
):

    start, end = validate_history_range(
        start_date,
        end_date,
    )

    if (
        not isinstance(payload, list)
        or len(payload) > (end - start).days + 1
    ):
        raise BarofitResponseError(
            "Invalid daily statistics collection",
            endpoint="statistics_daily",
        )

    records = []
    seen = set()

    for raw in payload:

        item = validate_statistics(
            DailyStatisticResponse,
            raw,
            "statistics_daily",
        )

        workout_date = parse_date(item.workoutDate)

        if not start <= workout_date <= end:

            raise BarofitResponseError(
                "Statistics outside requested period",
                endpoint="statistics_daily",
            )

        if item.workoutDate in seen:

            raise BarofitResponseError(
                "Duplicate daily statistics date",
                endpoint="statistics_daily",
            )

        seen.add(item.workoutDate)

        records.append(item.model_dump())

    records.sort(
        key=lambda item: item["workoutDate"]
    )

    # 누락된 날짜를 0회 기록으로 생성하지 않음
    return {
        "startDate": start.isoformat(),
        "endDate": end.isoformat(),
        "source": "analytics",
        "aggregationMayBeDelayed": True,
        "days": records,
    }


def normalize_statistics_summary(
    payload,
    start_date,
    end_date,
    endpoint="statistics_summary",
):

    start, end = validate_history_range(
        start_date,
        end_date,
    )

    result = validate_statistics(
        StatisticsSummaryResponse,
        payload,
        endpoint,
    )

    return {
        "startDate": start.isoformat(),
        "endDate": end.isoformat(),
        "source": "analytics",
        "aggregationMayBeDelayed": True,
        **result.model_dump(),
    }


def normalize_weekly_statistics(
    payload,
    requested_date,
):

    requested = parse_date(requested_date)

    # Backend의 월요일~일요일 집계 기준 유지
    start = requested - timedelta(
        days=requested.weekday()
    )

    end = start + timedelta(days=6)

    return normalize_statistics_summary(
        payload,
        start,
        end,
        endpoint="statistics_weekly",
    )
