from app.services.coaching_number_format import (
    format_coaching_number,
)

import json

from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo


FIXTURE_PATH = (
    Path(__file__).resolve().parents[2]
    / "tests"
    / "fixtures"
    / "coaching_mock.json"
)

WEEKDAYS = [
    "월요일",
    "화요일",
    "수요일",
    "목요일",
    "금요일",
    "토요일",
    "일요일",
]


class CoachingService:

    def __init__(
        self,
        fixture_path=FIXTURE_PATH,
        today: date | None = None,
    ):
        self.data = json.loads(
            Path(fixture_path).read_text(
                encoding="utf-8"
            )
        )

        self.today = today or datetime.now(
            ZoneInfo("Asia/Seoul")
        ).date()

        self.week_start = self.today - timedelta(
            days=self.today.weekday()
        )

    def get_history(self):
        # 가상 운동 날짜를 현재 주차 기준으로 계산
        history = []

        for item in self.data["workout_history"]:
            workout_date = self.week_start - timedelta(
                days=item["days_before_week_start"]
            )

            history.append({
                **item,
                "date": workout_date,
            })

        return sorted(
            history,
            key=lambda item: item["date"],
            reverse=True,
        )

    def rank_routines(self, target_date):
        # 최근 운동한 부위보다 덜 사용한 부위를 우선
        history = self.get_history()

        def priority(routine):
            dates = [
                item["date"]
                for item in history
                if item["category"] == routine["category"]
            ]

            if not dates:
                return 999

            return (target_date - max(dates)).days

        return sorted(
            self.data["routines"],
            key=priority,
            reverse=True,
        )

    def recommend_tomorrow(self, profile):
        # 다음 날 기준 추천 루틴 계산
        tomorrow = self.today + timedelta(days=1)

        history = self.get_history()

        discomfort = (
            profile.get("profile") or {}
        ).get("discomfortAreas") or []

        if discomfort:
            return {
                "answer": (
                    "[Mock] 등록된 불편 부위가 있어요. "
                    "현재 정보만으로 적합한 운동을 "
                    "안전하게 선택하기 어려워요. "
                    "불편한 부위와 현재 상태를 알려주세요."
                ),
                "recommended_routines": [],
                "mock_mode": True,
            }

        routines = self.rank_routines(tomorrow)[:2]

        if not routines:
            return {
                "answer": (
                    "[Mock] 추천 가능한 루틴 데이터가 "
                    "충분하지 않아요."
                ),
                "recommended_routines": [],
                "mock_mode": True,
            }

        lines = [
            "[Mock] 내일 운동 루틴을 추천해 드릴게요.",
            "",
        ]

        if history:
            latest = history[0]

            lines.append(
                f"가장 최근에는 "
                f"{latest['routine_name']}을 수행했어요. "
                "최근 수행 빈도와 운동 부위를 고려했어요."
            )
        else:
            lines.append(
                "운동 기록이 부족하여 "
                "기본 루틴을 기준으로 추천해요."
            )

        lines.extend([
            "",
            "내일 추천 루틴",
        ])

        for i, routine in enumerate(routines, start=1):
            exercise_names = ", ".join(
                routine["exercises"]
            )

            lines.append(
                f"{i}. {routine['name']} "
                f"({routine['estimated_minutes']}분)"
            )

            lines.append(
                f"   운동 종목: {exercise_names}"
            )

        lines.extend([
            "",
            "추천 근거",
            "- 최근 운동한 부위와의 균형 고려",
            "- 운동 강도는 현재 컨디션에 맞게 조절",
            "",
            "무리하지 말고 통증이 발생하면 "
            "운동을 중단하세요.",
        ])

        return {
            "answer": "\n".join(lines),
            "date": tomorrow.isoformat(),
            "recommended_routines": routines,
            "mock_mode": True,
        }

    def analyze_posture(self):
        # 측정 가능한 자세 점수만 비교
        reports = [
            report
            for report in self.data["posture_reports"]
            if type(report.get("posture_score")) in (
                int, float
            )
            and 0 <= report["posture_score"] <= 100
            and report.get(
                "tracking_available_pct", 0
            ) >= 80
        ]

        if not reports:
            return {
                "answer": (
                    "[Mock] 아직 분석할 수 있는 "
                    "자세 점수 데이터가 충분하지 않아요."
                ),
                "posture_analysis": [],
                "mock_mode": True,
            }

        reports.sort(
            key=lambda item: item["posture_score"]
        )

        weakest = reports[0]

        errors = sorted(
            weakest.get("errors", []),
            key=lambda item: item["count"],
            reverse=True,
        )

        lines = [
            "[Mock] 최근 자세 분석 결과를 확인했어요.",
            "",
            "운동별 자세 점수",
        ]

        for report in reports:
            lines.append(
                f"- {report['exercise_name']}: "
                f"{format_coaching_number(report['posture_score'])}점"
            )

        lines.extend([
            "",
            "우선 개선이 필요한 운동",
            f"{weakest['exercise_name']} "
            f"({format_coaching_number(weakest['posture_score'])}점)",
            "",
            "주요 자세 오류 및 개선 방법",
        ])

        unit = (
            "반복"
            if weakest["error_count_basis"] == "repetition"
            else "경고 구간"
        )

        for i, error in enumerate(errors[:2], start=1):
            lines.append(
                f"{i}. {error['name']} "
                f"({error['count']}회 {unit})"
            )

            lines.append(
                f"   {error['improvement']}"
            )

        if not errors:
            lines.append(
                "상세 오류 기록이 부족하여 "
                "구체적인 개선점을 확인하기 어려워요."
            )

        lines.extend([
            "",
            "다음 운동에서는 횟수보다 "
            "정확한 자세를 유지하는 데 집중해 보세요.",
        ])

        return {
            "answer": "\n".join(lines),
            "posture_analysis": reports,
            "weakest_exercise": weakest["exercise_name"],
            "mock_mode": True,
        }

    def recommend_weekly_plan(
        self,
        progress,
        existing_plan,
        profile,
    ):
        # 목표와 완료 횟수를 이용해 남은 일정 계산
        goal = progress.get("weeklyGoal")
        completed = progress.get("completedCount")

        if (
            type(goal) is not int
            or type(completed) is not int
            or goal < 0
            or completed < 0
        ):
            return {
                "answer": (
                    "[Mock] 주간 목표 데이터가 부족하여 "
                    "운동 계획을 생성하기 어려워요."
                ),
                "weekly_plan": [],
                "mock_mode": True,
            }

        remaining = max(0, goal - completed)

        if remaining == 0:
            return {
                "answer": (
                    "[Mock] 이번 주 운동 목표를 "
                    "이미 달성했어요. "
                    "남은 기간은 회복과 가벼운 활동을 "
                    "중심으로 보내세요."
                ),
                "weekly_plan": [],
                "remaining": 0,
                "mock_mode": True,
            }

        if existing_plan.get("days"):
            return {
                "answer": (
                    "[Mock] 이번 주 등록된 운동 계획이 있어요. "
                    "기존 일정을 우선 확인해 주세요."
                ),
                "weekly_plan": [],
                "remaining": remaining,
                "mock_mode": True,
            }

        discomfort = (
            profile.get("profile") or {}
        ).get("discomfortAreas") or []

        if discomfort:
            return {
                "answer": (
                    "[Mock] 불편 부위가 등록되어 있어 "
                    "현재 상태를 추가 확인한 뒤 "
                    "운동 계획을 추천하는 것이 좋아요."
                ),
                "weekly_plan": [],
                "remaining": remaining,
                "mock_mode": True,
            }

        week_end = self.week_start + timedelta(days=6)

        completed_dates = set(
            progress.get("completedDates") or []
        )

        routines = self.rank_routines(self.today)
        plan = []

        candidate = self.today

        # 무리한 목표 달성보다 회복일 확보 우선
        while (
            candidate <= week_end
            and len(plan) < remaining
            and routines
        ):
            if candidate.isoformat() in completed_dates:
                candidate += timedelta(days=1)
                continue

            routine = routines[
                len(plan) % len(routines)
            ]

            plan.append({
                "date": candidate.isoformat(),
                "day": WEEKDAYS[candidate.weekday()],
                "routine_id": routine["routine_id"],
                "routine_name": routine["name"],
                "estimated_minutes": (
                    routine["estimated_minutes"]
                ),
            })

            candidate += timedelta(days=2)

        lines = [
            "[Mock] 이번 주 운동 계획을 추천해 드릴게요.",
            "",
            f"- 주간 운동 목표: {goal}회",
            f"- 현재 완료 횟수: {completed}회",
            f"- 남은 목표: {remaining}회",
            "",
            "남은 기간 추천 운동 계획",
        ]

        for item in plan:
            lines.append(
                f"- {item['date']} ({item['day']}): "
                f"{item['routine_name']} "
                f"{item['estimated_minutes']}분"
            )

        if len(plan) < remaining:
            lines.extend([
                "",
                "남은 기간에 모든 목표를 달성하기보다는 "
                "충분한 회복 시간을 확보하는 것을 추천해요.",
            ])

        lines.extend([
            "",
            "위 일정은 추천 계획이며 "
            "실제 운동 일정에 저장되지 않았어요.",
        ])

        return {
            "answer": "\n".join(lines),
            "weekly_plan": plan,
            "remaining": remaining,
            "mock_mode": True,
        }
