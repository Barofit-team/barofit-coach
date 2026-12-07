import asyncio

from datetime import timedelta

from app.clients.backend_endpoints import (
    BackendEndpoint,
)

from app.clients.exceptions import (
    BarofitResponseError,
    BarofitConnectionError,
)

from app.clients.secure_backend import (
    SecureBackendClient,
)

from app.clients.adapters.workout_normalizer import (
    MAX_HISTORY_ITEMS,
    validate_history_range,
    normalize_workout_history,
    normalize_workout_weekly_progress,
    parse_timestamp,
    parse_date,
)


MAX_BACKEND_HISTORY_DAYS = 31
MAX_COACH_HISTORY_DAYS = 90

HISTORY_TOTAL_TIMEOUT = 20.0


def split_history_range(
    start_date,
    end_date,
):

    start, end = validate_history_range(
        start_date,
        end_date,
        max_days=MAX_COACH_HISTORY_DAYS,
    )

    ranges = []
    cursor = start

    while True:

        last = cursor + timedelta(
            days=min(
                MAX_BACKEND_HISTORY_DAYS - 1,
                (end - cursor).days,
            )
        )

        ranges.append((
            cursor.isoformat(),
            last.isoformat(),
        ))

        if last == end:
            break

        cursor = last + timedelta(days=1)

    return ranges


class WorkoutAdapter:

    def __init__(
        self,
        client: SecureBackendClient,
    ):

        self.client = client

    async def get_workout_history(
        self,
        start_date,
        end_date,
    ):

        ranges = split_history_range(
            start_date,
            end_date,
        )

        merged = []
        seen = set()

        try:
            # 전체 분할 조회에도 별도 시간 제한 적용
            async with asyncio.timeout(
                HISTORY_TOTAL_TIMEOUT
            ):

                for start, end in ranges:

                    payload = await self.client.get(
                        BackendEndpoint.WORKOUT_HISTORY,
                        query_params={
                            "startDate": start,
                            "endDate": end,
                        },
                    )

                    items = normalize_workout_history(
                        payload,
                        start,
                        end,
                    )

                    for item in items:

                        sid = item["sessionId"]

                        if sid in seen:
                            raise BarofitResponseError(
                                "Duplicate workout session",
                                endpoint="workout_history",
                            )

                        seen.add(sid)
                        merged.append(item)

                        if (
                            len(merged)
                            > MAX_HISTORY_ITEMS
                        ):
                            raise BarofitResponseError(
                                "Workout history too large",
                                endpoint="workout_history",
                            )

        except TimeoutError:
            raise BarofitConnectionError(
                "Workout history request timed out",
                endpoint="workout_history",
            ) from None

        return sorted(
            merged,
            key=lambda value: (
                parse_timestamp(value["endedAt"]),
                value["sessionId"],
            ),
            reverse=True,
        )

    async def get_weekly_progress(
        self,
        week_start,
    ):

        start = parse_date(week_start)

        if start.weekday() != 0:
            raise ValueError(
                "weekStart must be Monday"
            )

        payload = await self.client.get(
            BackendEndpoint.WORKOUT_WEEKLY_PROGRESS,
            query_params={
                "weekStart": start.isoformat(),
            },
        )

        return normalize_workout_weekly_progress(
            payload,
            expected_week_start=start,
        )
