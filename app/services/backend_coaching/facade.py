from datetime import timedelta

from app.clients.secure_backend import SecureBackendClient

from app.clients.adapters.identity import IdentityAdapter
from app.clients.adapters.routine import RoutineAdapter
from app.clients.adapters.workout import WorkoutAdapter
from app.clients.adapters.report import ReportAdapter
from app.clients.adapters.analytics import AnalyticsAdapter

from app.clients.adapters.workout_normalizer import (
    parse_date,
    validate_history_range,
)

from app.clients.exceptions import (
    BarofitAuthenticationError,
    BarofitPermissionError,
)

from app.security.credential_context import (
    require_backend_credentials,
)

from app.security.auth_policy import AuthenticationError


class BackendCoachingFacade:

    def __init__(self, client: SecureBackendClient):

        if not isinstance(client, SecureBackendClient):
            raise TypeError("Secure backend client required")

        self._client = client

        self._identity = IdentityAdapter(client)
        self._routine = RoutineAdapter(client)
        self._workout = WorkoutAdapter(client)
        self._report = ReportAdapter(client)
        self._analytics = AnalyticsAdapter(client)

        # 요청 생성 당시 인증 정보 검증
        self._require_owner()

    def _require_owner(self):

        try:
            credentials = require_backend_credentials()

        except AuthenticationError:

            raise BarofitAuthenticationError(
                "Backend authentication unavailable"
            ) from None

        if credentials.user_id != self._client.user_id:

            raise BarofitPermissionError(
                "Backend credential owner mismatch"
            )

    @staticmethod
    def _validate_week(week_start):

        start = parse_date(week_start)

        if start.weekday() != 0:
            raise ValueError("Week must start on Monday")

        return start

    async def get_user_profile(self):

        self._require_owner()

        return await self._identity.get_user_profile()

    async def get_exercise_catalog(self):

        self._require_owner()

        return await self._routine.get_exercise_catalog()

    async def get_recommended_routines(self):

        self._require_owner()

        return await self._routine.get_recommended_routines()

    async def get_weekly_plan(self, week_start):

        self._require_owner()

        start = self._validate_week(week_start)

        return await self._routine.get_weekly_plan(
            start
        )

    async def get_workout_history(
        self,
        start_date,
        end_date,
    ):

        self._require_owner()

        start, end = validate_history_range(
            start_date,
            end_date,
        )

        return await self._workout.get_workout_history(
            start,
            end,
        )

    async def get_weekly_progress(self, week_start):

        self._require_owner()

        start = self._validate_week(week_start)

        end = start + timedelta(days=6)

        # 서로 다른 서비스의 집계 의미를 분리하여 유지
        goal = await self._routine.get_weekly_goal_progress(
            start
        )

        workout = await self._workout.get_weekly_progress(
            start
        )

        analytics = await self._analytics.get_statistics_summary(
            start,
            end,
        )

        self._require_owner()

        return {
            "weekStart": start.isoformat(),
            "weekEnd": end.isoformat(),

            "goalProgress": goal,
            "workoutProgress": workout,
            "analytics": analytics,

            "completedDatesConsistent": (
                set(goal["completedDates"])
                == set(workout["completedDates"])
            ),
        }

    async def get_verified_session_result(
        self,
        session_id,
        start_date,
        end_date,
    ):

        self._require_owner()

        history = await self.get_workout_history(
            start_date,
            end_date,
        )

        # 인증 사용자의 조회 기록에 포함된 세션만 허용
        if not any(
            item["sessionId"] == session_id
            for item in history
        ):

            raise BarofitPermissionError(
                "Workout session is unavailable"
            )

        self._require_owner()

        return await self._report.get_session_result(
            session_id
        )

    async def get_recent_posture_reports(
        self,
        start_date,
        end_date,
        *,
        max_sessions=3,
    ):

        from app.clients.exceptions import (
            BarofitNotFoundError,
            BarofitResponseError,
        )

        self._require_owner()

        if (
            type(max_sessions) is not int
            or not 1 <= max_sessions <= 6
        ):
            raise ValueError("Invalid report session limit")

        history = await self.get_workout_history(
            start_date,
            end_date,
        )

        eligible = [
            item for item in history
            if item["status"] in {"COMPLETED", "ABANDONED"}
            and item["performedSets"] > 0
        ]

        selected = eligible[:max_sessions]

        reports = []
        missing = 0

        # 인증 사용자의 운동 이력에서 확인된 세션만 조회
        # 선택된 세션의 순서를 누락 여부와 관계없이 보존
        for selected_index, session in enumerate(selected):

            self._require_owner()

            try:

                report = await self._report.get_session_result(
                    session["sessionId"]
                )

            except BarofitNotFoundError:

                missing += 1
                continue

            self._require_owner()

            if (
                report["sessionId"] != session["sessionId"]
                or report["routineId"] != session["routineId"]
                or report["status"] != session["status"]
            ):
                raise BarofitResponseError(
                    "Workout and report contract mismatch"
                )

            reports.append({
                "selectedIndex": selected_index,
                "workoutDate": session["workoutDate"],
                "report": report,
            })

        self._require_owner()

        return {
            "eligibleSessions": len(eligible),
            "selectedSessions": len(selected),
            "availableReports": len(reports),
            "missingReports": missing,
            "reports": reports,
        }
