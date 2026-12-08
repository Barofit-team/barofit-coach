from app.clients.backend_endpoints import (
    BackendEndpoint,
)

from app.clients.secure_backend import (
    SecureBackendClient,
)

from app.clients.adapters.workout_normalizer import (
    parse_date,
    validate_history_range,
)

from app.clients.adapters.analytics_normalizer import (
    normalize_daily_statistics,
    normalize_statistics_summary,
    normalize_weekly_statistics,
)


class AnalyticsAdapter:

    def __init__(
        self,
        client: SecureBackendClient,
    ):

        self.client = client

    async def get_daily_statistics(
        self,
        start_date,
        end_date,
    ):

        start, end = validate_history_range(
            start_date,
            end_date,
        )

        payload = await self.client.get(
            BackendEndpoint.STATISTICS_DAILY,
            query_params={
                "startDate": start.isoformat(),
                "endDate": end.isoformat(),
            },
        )

        return normalize_daily_statistics(
            payload,
            start,
            end,
        )

    async def get_statistics_summary(
        self,
        start_date,
        end_date,
    ):

        start, end = validate_history_range(
            start_date,
            end_date,
        )

        payload = await self.client.get(
            BackendEndpoint.STATISTICS_SUMMARY,
            query_params={
                "startDate": start.isoformat(),
                "endDate": end.isoformat(),
            },
        )

        return normalize_statistics_summary(
            payload,
            start,
            end,
        )

    async def get_weekly_statistics(
        self,
        requested_date,
    ):

        requested = parse_date(requested_date)

        payload = await self.client.get(
            BackendEndpoint.STATISTICS_WEEKLY,
            query_params={
                "date": requested.isoformat(),
            },
        )

        return normalize_weekly_statistics(
            payload,
            requested,
        )
