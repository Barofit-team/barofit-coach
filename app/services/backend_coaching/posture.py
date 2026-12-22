from app.services.coaching_number_format import (
    format_coaching_number,
)

from app.services.backend_coaching.onboarding_personalization import (
    personalize_answer,
)

from collections import defaultdict

from app.services.backend_coaching.posture_trend import (
    analyze_posture_trends,
    render_posture_trends,
)

from app.services.backend_coaching.posture_correction.resolver import (
    render_correction_guidance,
)

from app.services.backend_coaching.policy import (
    resolve_today,
    get_history_range,
    POSTURE_HISTORY_DAYS,
    MAX_POSTURE_SESSIONS,
    MAX_POSTURE_TREND_SESSIONS,
)


def summarize_posture_reports(report_data):

    evaluations = []
    warning_groups = defaultdict(list)

    for index, entry in enumerate(report_data["reports"]):

        report = entry["report"]

        for exercise in report["exercises"]:

            if exercise["completedSets"] == 0:
                continue

            evaluations.append({
                "workoutDate": entry["workoutDate"],
                "exerciseId": exercise["exerciseId"],
                "name": exercise["name"],
                "postureScore": exercise["postureScore"],
                "completedSets": exercise["completedSets"],
            })

        # 평가 단위와 엔진 버전이 같은 항목만 그룹화
        for item in report["postureSummary"]["postureItems"]:

            if item["evaluated"] <= 0:
                continue

            if item["warning"] <= 0:
                continue

            key = (
                item["exercise"],
                item["itemId"],
                item["engineVersion"],
                item["aggregationBasis"],
                item["unit"],
            )

            warning_groups[key].append({
                "sessionIndex": index,
                "workoutDate": entry["workoutDate"],
                "compliancePct": item["compliancePct"],
                "warning": item["warning"],
                "evaluated": item["evaluated"],
            })

    scored = [
        item for item in evaluations
        if item["postureScore"] is not None
    ]

    scored.sort(
        key=lambda item: item["postureScore"]
    )

    repeated = []

    for key, observations in warning_groups.items():

        session_count = len({
            item["sessionIndex"]
            for item in observations
        })

        # 동일 항목이 두 개 이상의 세션에서 발생한 경우
        if session_count < 2:
            continue

        exercise_id, item_id, engine, basis, unit = key

        repeated.append({
            "exerciseId": exercise_id,
            "itemId": item_id,
            "engineVersion": engine,
            "aggregationBasis": basis,
            "unit": unit,
            "affectedSessions": session_count,
            "observations": [
                {
                    field: value
                    for field, value in item.items()
                    if field != "sessionIndex"
                }
                for item in observations
            ],
        })

    return {
        "evaluations": evaluations,
        "lowestObservedScore": scored[0] if scored else None,
        "scoredExerciseObservations": len(scored),
        "unscoredExerciseObservations": (
            len(evaluations) - len(scored)
        ),
        "repeatedWarningItems": repeated,
    }


async def analyze_posture(facade, today=None):

    account = await facade.get_user_profile()

    today = resolve_today(today)

    start, end = get_history_range(
        today,
        POSTURE_HISTORY_DAYS,
    )

    report_data = await facade.get_recent_posture_reports(
        start,
        end,
        max_sessions=MAX_POSTURE_TREND_SESSIONS,
    )

    trend_report_data = report_data

    # 기존 자세 분석은 최초 3개 선택 세션으로 제한
    selected_count = min(
        trend_report_data["selectedSessions"],
        MAX_POSTURE_SESSIONS,
    )

    recent_reports = [
        entry
        for index, entry in enumerate(
            trend_report_data["reports"]
        )
        if entry.get("selectedIndex", index)
        < selected_count
    ]

    report_data = {
        **trend_report_data,
        "selectedSessions": selected_count,
        "availableReports": len(recent_reports),
        "missingReports": (
            selected_count - len(recent_reports)
        ),
        "reports": recent_reports,
    }

    analysis = summarize_posture_reports(
        report_data
    )

    # 신규 추세 분석에만 확장된 조회 범위 사용
    trend_analysis = analyze_posture_trends(
        trend_report_data
    )

    lowest = analysis["lowestObservedScore"]

    if lowest is None:

        answer = (
            "조회한 최근 운동 기록에서 "
            "유효한 자세 점수를 충분히 확인하지 못했어요. "
            "평가 결과가 없는 운동은 "
            "자세가 좋거나 나쁘다고 판단할 수 없어요."
        )

    else:

        score = lowest["postureScore"]

        answer = (
            "조회한 운동 평가 중 상대적으로 낮은 "
            f"자세 점수는 {format_coaching_number(score)}점이에요. "
            "해당 운동의 자세 평가 항목을 확인하고 "
            "정확한 동작을 우선 연습해 보세요."
        )

        if analysis["repeatedWarningItems"]:

            answer += (
                " 여러 운동 세션에서 반복적으로 "
                "경고가 발생한 자세 항목도 확인됐어요."
            )

    # 실제 자세 평가 분석 범위를 명시
    selected = report_data["selectedSessions"]
    available = report_data["availableReports"]

    scope = (
        f"최근 {POSTURE_HISTORY_DAYS}일 운동 기록 중 "
        f"최근 {selected}개 세션을 선택했고, "
        f"{available}개 리포트를 분석했어요."
    )

    answer = f"{scope} {answer}"

    if report_data["missingReports"]:

        answer += (
            " 일부 운동의 리포트는 조회되지 않아 "
            "분석 범위에서 제외했어요."
        )

    # 검증된 반복 경고에 한해 교정 가이드 제공
    guidance = render_correction_guidance(
        analysis["repeatedWarningItems"]
    )

    if guidance:

        answer += f"\n\n{guidance}"

    trend_guidance = (
        f"추세 분석은 최근 "
        f"{trend_report_data['selectedSessions']}개 "
        f"선택 세션 중 "
        f"{trend_report_data['availableReports']}개 "
        f"리포트를 기준으로 진행했어요.\n"
        + render_posture_trends(trend_analysis)
    )

    if trend_report_data["missingReports"]:

        trend_guidance += (
            "\n조회되지 않은 리포트는 "
            "추세 분석에서 제외했어요."
        )

    if len(answer) + len(trend_guidance) + 2 <= 8000:

        answer += f"\n\n{trend_guidance}"

    base_answer = answer

    answer = personalize_answer(
        "get_posture_coaching",
        account,
        answer,
    )

    onboarding_personalized = answer != base_answer

    return {
        "dataSource": "backend_contract",
        "historyStart": start.isoformat(),
        "historyEnd": end.isoformat(),
        "eligibleSessions": report_data["eligibleSessions"],
        "selectedSessions": report_data["selectedSessions"],
        "availableReports": report_data["availableReports"],
        "missingReports": report_data["missingReports"],
        **analysis,
        "trendAnalysis": trend_analysis,
        "trendScope": {
            "selectedSessions": (
                trend_report_data["selectedSessions"]
            ),
            "availableReports": (
                trend_report_data["availableReports"]
            ),
            "missingReports": (
                trend_report_data["missingReports"]
            ),
        },
        "onboardingPersonalized": onboarding_personalized,
        "answer": answer,
    }
