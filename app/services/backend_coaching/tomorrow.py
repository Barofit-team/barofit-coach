from app.services.backend_coaching.onboarding_personalization import (
    personalize_answer,
)

from datetime import timedelta

from app.services.backend_coaching.routine_ranking import (
    rerank_recommendations,
    RANKING_GUIDANCE,
)

from app.schemas.routine import RoutineCard

from app.services.backend_coaching.policy import (
    resolve_today,
    get_week_start,
    get_history_range,
    RECENT_WORKOUT_DAYS,
    MAX_RECOMMENDATIONS,
)


def build_recommendation_card(item):

    template = item["template"]

    exercises = [
        exercise["name"]
        for exercise in template["exercises"]
    ]

    # 백엔드에서 제공하지 않은 운동 시간은 생성하지 않음
    return RoutineCard(
        routine_id=template["id"],
        name=template["name"],
        category=template["category"],
        exercises=exercises,
        exercise_count=len(exercises),
        estimated_minutes=None,
        estimated_kcal=item["estimatedKcal"],
        is_mock=False,
    ).model_dump(mode="json")


async def recommend_tomorrow(facade, today=None):

    today = resolve_today(today)

    tomorrow = today + timedelta(days=1)
    tomorrow_text = tomorrow.isoformat()

    account = await facade.get_user_profile()

    if not account["isOnboarded"]:

        return {
            "dataSource": "backend_contract",
            "date": tomorrow_text,
            "isOnboarded": False,
            "recommended_routines": [],
            "answer": (
                "맞춤 운동을 추천하려면 먼저 "
                "운동 목표와 운동 프로필을 설정해 주세요."
            ),
        }

    week_start = get_week_start(tomorrow)

    plan = await facade.get_weekly_plan(week_start)

    tomorrow_plan = next(
        day for day in plan["days"]
        if day["date"] == tomorrow_text
    )

    start, end = get_history_range(
        today,
        RECENT_WORKOUT_DAYS,
    )

    history = await facade.get_workout_history(
        start,
        end,
    )

    recommendations = (
        await facade.get_recommended_routines()
    )["recommendations"][:MAX_RECOMMENDATIONS]

    original_recommendations = list(recommendations)

    recommendations = rerank_recommendations(
        recommendations,
        history,
        today,
        has_existing_plan=tomorrow_plan["hasPlan"],
    )

    ranking_changed = (
        recommendations != original_recommendations
    )

    cards = [
        build_recommendation_card(item)
        for item in recommendations
    ]

    performed_sessions = [
        session for session in history
        if session["performedSets"] > 0
    ]

    recent_exercises = sorted({
        exercise["exerciseId"]
        for session in performed_sessions
        for exercise in session["exercises"]
        if exercise["performedSets"] > 0
    })

    if tomorrow_plan["hasPlan"]:

        answer = (
            "내일은 이미 등록된 운동 계획이 있어요. "
            "기존 계획을 우선 확인하고, "
            "컨디션에 따라 운동 강도를 조절해 주세요."
        )

    elif cards:

        answer = (
            f"운동 프로필을 반영한 추천 루틴 "
            f"{len(cards)}개를 확인했어요. "
            "최근 운동량과 컨디션을 고려해 "
            "적합한 루틴을 선택해 보세요."
        )

    else:

        answer = (
            "현재 조건에 맞는 추천 루틴이 없어요. "
            "운동 목표와 컨디션을 확인한 후 "
            "다시 추천을 요청해 주세요."
        )

    if ranking_changed:
        answer += f"\n\n{RANKING_GUIDANCE}"

    base_answer = answer

    answer = personalize_answer(
        "get_tomorrow_coaching",
        account,
        answer,
    )

    onboarding_personalized = answer != base_answer

    return {
        "dataSource": "backend_contract",
        "date": tomorrow_text,
        "isOnboarded": True,
        "profile": account["profile"],
        "existingPlan": tomorrow_plan,
        "historyStart": start.isoformat(),
        "historyEnd": end.isoformat(),
        "recentPerformedSessions": len(performed_sessions),
        "recentExerciseIds": recent_exercises,
        "recommendations": recommendations,
        "recommended_routines": cards,
        "planSaved": False,
        "onboardingPersonalized": onboarding_personalized,
        "answer": answer,
    }
