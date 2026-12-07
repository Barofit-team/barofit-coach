from app.clients.backend_endpoints import (
    BackendEndpoint,
)

from app.clients.secure_backend import (
    SecureBackendClient,
)

from app.clients.adapters.report_normalizer import (
    normalize_session_result,
    normalize_generated_report,
    normalize_session_summary,
    normalize_session_sets,
    normalize_recent_scores,
    normalize_exercise_scores,
)


class ReportAdapter:

    def __init__(
        self,
        client: SecureBackendClient,
    ):

        self.client = client

    async def get_session_result(self, session_id):

        payload = await self.client.get(
            BackendEndpoint.REPORT_RESULT,
            path_params={"sessionId": session_id},
        )

        return normalize_session_result(
            payload,
            session_id,
        )

    async def get_generated_report(self, session_id):

        payload = await self.client.get(
            BackendEndpoint.REPORT_GENERATED,
            path_params={"sessionId": session_id},
        )

        return normalize_generated_report(
            payload,
            session_id,
        )

    async def get_session_summary(self, session_id):

        payload = await self.client.get(
            BackendEndpoint.REPORT_SUMMARY,
            path_params={"sessionId": session_id},
        )

        return normalize_session_summary(
            payload,
            session_id,
        )

    async def get_session_sets(self, session_id):

        payload = await self.client.get(
            BackendEndpoint.REPORT_SETS,
            path_params={"sessionId": session_id},
        )

        return normalize_session_sets(payload)

    async def get_recent_scores(self, limit=5):

        payload = await self.client.get(
            BackendEndpoint.REPORT_RECENT_SCORES,
            query_params={"limit": limit},
        )

        return normalize_recent_scores(
            payload,
            limit,
        )

    async def get_exercise_scores(
        self,
        exercise_id,
        limit=3,
    ):

        payload = await self.client.get(
            BackendEndpoint.REPORT_EXERCISE_SCORES,
            path_params={"exerciseId": exercise_id},
            query_params={"limit": limit},
        )

        return normalize_exercise_scores(
            payload,
            exercise_id,
            limit,
        )
