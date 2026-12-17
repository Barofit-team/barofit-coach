from app.services.coaching_number_format import (
    format_coaching_number,
)

from app.services.backend_coaching.onboarding_personalization import (
    personalize_answer,
)

from datetime import timedelta

from app.clients.exceptions import (
    BarofitResponseError,
)

from app.services.backend_coaching.policy import (
    resolve_today,
    get_week_start,
)


def build_weekly_draft(today, progress, plan):

    goal = progress["goalProgress"]

    completed_dates = set(
        goal["completedDates"]
    )

    remaining_goal = max(
        0,
        goal["weeklyGoal"] - goal["completedCount"],
    )

    available_days = [
        day for day in plan["days"]
        if day["date"] >= today.isoformat()
        and day["date"] not in completed_dates
    ]

    existing_days = [
        day for day in available_days
        if day["hasPlan"]
    ]

    free_days = [
        day for day in available_days
        if not day["hasPlan"]
    ]

    additional_needed = max(
        0,
        remaining_goal - len(existing_days),
    )

    consistent = progress["completedDatesConsistent"]

    suggested_days = []

    if consistent:

        # 기존 계획과 겹치지 않는 날짜만 추천
        occupied = completed_dates | {
            day["date"]
            for day in existing_days
        }

        while free_days and len(suggested_days) < additional_needed:

            # 연속 운동일보다 여유가 있는 날짜 우선
            def preference(day):

                from datetime import date

                current = date.fromisoformat(day["date"])

                adjacent = sum(
                    (
                        current + timedelta(days=offset)
                    ).isoformat() in occupied
                    for offset in [-1, 1]
                )

                return adjacent, day["date"]

            candidate = min(
                free_days,
                key=preference,
            )

            # 휴식 간격을 확보할 수 없으면 강제 배정하지 않음
            if preference(candidate)[0] > 0:
                break

            free_days.remove(candidate)

            suggested_days.append(candidate["date"])
            occupied.add(candidate["date"])

    suggested_days.sort()

    return {
        "weeklyGoal": goal["weeklyGoal"],
        "completedCount": goal["completedCount"],
        "remainingGoal": remaining_goal,
        "existingPlanDates": [
            day["date"] for day in existing_days
        ],
        "suggestedDates": suggested_days,
        "completedDatesConsistent": consistent,
        "remainingUnscheduledDays": max(
            0,
            remaining_goal
            - len(existing_days)
            - len(suggested_days),
        ),
        "planSaved": False,
    }


def validate_weekly_completion_dates(today, progress):

    # 기준일 이후 완료 기록은 유효한 운동 기록이 아님
    today_text = today.isoformat()

    for key in ["goalProgress", "workoutProgress"]:

        completed_dates = progress[key]["completedDates"]

        if any(
            value > today_text
            for value in completed_dates
        ):

            raise BarofitResponseError(
                "Invalid future workout completion date",
                endpoint="weekly_progress",
            )


async def recommend_weekly(facade, today=None):

    today = resolve_today(today)

    account = await facade.get_user_profile()

    if not account["isOnboarded"]:

        return {
            "dataSource": "backend_contract",
            "isOnboarded": False,
            "planSaved": False,
            "suggestedDates": [],
            "answer": (
                "주간 운동 계획을 추천하려면 "
                "먼저 운동 프로필을 설정해 주세요."
            ),
        }

    week_start = get_week_start(today)

    progress = await facade.get_weekly_progress(
        week_start
    )

    validate_weekly_completion_dates(
        today,
        progress,
    )

    plan = await facade.get_weekly_plan(
        week_start
    )

    draft = build_weekly_draft(
        today,
        progress,
        plan,
    )

    # 프로필 목표와 Routine 목표의 일치 여부 확인
    goal_consistent = (
        account["profile"]["weeklyWorkoutDays"]
        == draft["weeklyGoal"]
    )

    draft["weeklyGoalConsistent"] = goal_consistent

    if not goal_consistent:

        draft["suggestedDates"] = []

        draft["remainingUnscheduledDays"] = max(
            0,
            draft["remainingGoal"]
            - len(draft["existingPlanDates"]),
        )

        answer = (
            "운동 프로필과 이번 주 운동 목표가 "
            "일치하지 않아요. "
            "현재 운동 목표를 확인한 후 "
            "다시 계획 추천을 요청해 주세요."
        )

    elif not draft["completedDatesConsistent"]:

        answer = (
            "서비스별 운동 완료 기록이 일치하지 않아요. "
            "정확한 운동 계획 추천을 위해 "
            "기록이 반영된 후 다시 확인해 주세요."
        )

    elif draft["remainingGoal"] == 0:

        answer = (
            "이번 주 운동 목표를 이미 달성했어요. "
            "추가 운동을 무리하게 진행하기보다 "
            "컨디션과 회복 상태를 고려해 주세요."
        )

    else:

        answer = (
            f"이번 주 운동 목표까지 "
            f"{draft['remainingGoal']}일 남았어요. "
            f"기존 운동 계획 "
            f"{len(draft['existingPlanDates'])}일을 확인했어요."
        )

        if draft["suggestedDates"]:

            dates = ", ".join(draft["suggestedDates"])

            answer += f" 추가 운동 후보 날짜는 {dates}예요."

        if draft["remainingUnscheduledDays"]:

            answer += (
                " 남은 기간에 목표를 맞추기 위해 "
                "운동을 무리하게 몰아서 진행하지 마세요."
            )

    # 서비스별 완료 기록이 일치하는 경우만 달성 현황 안내
    if (
        draft["completedDatesConsistent"]
        and draft["weeklyGoalConsistent"]
    ):

        goal = draft["weeklyGoal"]
        completed = draft["completedCount"]

        achievement = min(
            100.0,
            completed / goal * 100,
        )

        progress_text = (
            f"이번 주 운동 목표 {goal}일 중 "
            f"{completed}일을 완료했어요. "
            f"목표 달성률은 {format_coaching_number(achievement)}%예요."
        )

        answer = f"{progress_text} {answer}"

    answer += " 추천 일정은 자동으로 저장되지 않아요."

    base_answer = answer

    answer = personalize_answer(
        "get_weekly_coaching",
        account,
        answer,
    )

    onboarding_personalized = answer != base_answer

    return {
        "dataSource": "backend_contract",
        "isOnboarded": True,
        "weekStart": week_start.isoformat(),
        "profile": account["profile"],
        "progress": progress,
        "existingPlan": plan,
        **draft,
        "onboardingPersonalized": onboarding_personalized,
        "answer": answer,
    }
