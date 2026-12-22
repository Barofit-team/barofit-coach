from copy import deepcopy
from datetime import date, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.services.backend_coaching.posture_trend import (
    analyze_posture_trends,
    render_posture_trends,
)

from app.services.backend_coaching.posture import (
    analyze_posture,
)

from app.services.backend_coaching.llm_projection import (
    project_posture,
)

from tests.unit.test_backend_coaching import (
    make_profile,
    TODAY,
)


def make_report(index, score=80, reps=20):

    workout_date = (
        date(2026, 12, 1)
        + timedelta(days=index)
    )

    return {
        "workoutDate": workout_date.isoformat(),
        "report": {
            "sessionId": str(uuid4()),
            "status": "COMPLETED",
            "exercises": [{
                "exerciseId": "pushup",
                "name": "푸시업",
                "postureScore": score,
                "completedSets": 3,
                "actualReps": reps,
                "actualDurationSeconds": 120,
            }],
            "postureSummary": {
                "postureItems": [{
                    "exercise": "pushup",
                    "itemId": "hip",
                    "engineVersion": "synthetic-v1",
                    "aggregationBasis": "repetition",
                    "unit": "repetitions",
                    "compliant": score,
                    "warning": 100 - score,
                    "evaluated": 100,
                    "compliancePct": score,
                    "unknown": 0,
                    "notApplicable": 0,
                }]
            },
        },
    }


def make_reports(scores=(65, 69, 79, 83)):

    return [
        make_report(index, score, 20 + index)
        for index, score in enumerate(scores)
    ]


def exercise(entry):

    return entry["report"]["exercises"][0]


def posture_item(entry):

    return entry["report"][
        "postureSummary"
    ]["postureItems"][0]


def analyze(reports):

    return analyze_posture_trends({
        "reports": reports,
    })


def first_trend(reports):

    return analyze(reports)["exerciseTrends"][0]


def set_warning(entry, warning, evaluated):

    # 평가량과 자세 점수의 일관성 유지
    item = posture_item(entry)

    compliance = (
        100 * (evaluated - warning) / evaluated
    )

    item.update({
        "warning": warning,
        "evaluated": evaluated,
        "compliant": evaluated - warning,
        "compliancePct": compliance,
    })

    exercise(entry)["postureScore"] = compliance


def test_empty_reports():

    result = analyze([])

    assert result["exerciseTrends"] == []
    assert result["comparableScoreExercises"] == 0
    assert result["comparableWarningExercises"] == 0
    assert result["comparablePerformanceExercises"] == 0


@pytest.mark.parametrize("count", [1, 2, 3])
def test_insufficient_sessions(count):

    result = first_trend(
        make_reports()[:count]
    )

    assert result["observedSessions"] == count
    assert result["scoreTrend"] is None
    assert result["warningTrends"] == []
    assert result["performanceTrend"] is None


@pytest.mark.parametrize(
    "scores,delta,direction",
    [
        ((65, 69, 79, 83), 14, "INCREASED"),
        ((79, 83, 65, 69), -14, "DECREASED"),
        ((70, 70, 74, 74), 4, "STABLE"),
        ((70, 70, 75, 75), 5, "INCREASED"),
        ((75, 75, 70, 70), -5, "DECREASED"),
        ((80, 80, 80, 80), 0, "STABLE"),
    ],
)
def test_score_trend(scores, delta, direction):

    result = first_trend(
        make_reports(scores)
    )["scoreTrend"]

    assert result["delta"] == delta
    assert result["direction"] == direction
    assert result["previousSessions"] == 2
    assert result["recentSessions"] == 2


def test_zero_score_is_valid():

    trend = first_trend(
        make_reports((0, 0, 10, 10))
    )

    score = trend["scoreTrend"]

    assert score["previousAverage"] == 0
    assert score["recentAverage"] == 10
    assert score["delta"] == 10


@pytest.mark.parametrize(
    "invalid_score",
    [
        None,
        -1,
        101,
        float("nan"),
        float("inf"),
        True,
    ],
)
def test_invalid_score_rejected(invalid_score):

    reports = make_reports()

    exercise(reports[-1])[
        "postureScore"
    ] = invalid_score

    assert first_trend(
        reports
    )["scoreTrend"] is None


@pytest.mark.parametrize(
    "change",
    [
        "engine",
        "item_id",
        "basis",
        "mixed_engine",
        "missing_item",
        "duplicate_item",
        "unevaluated",
    ],
)
def test_incompatible_score_signature(change):

    reports = make_reports()

    report = reports[-1]["report"]

    items = report[
        "postureSummary"
    ]["postureItems"]

    if change == "engine":

        items[0]["engineVersion"] = "synthetic-v2"

    elif change == "item_id":

        items[0]["itemId"] = "another_item"

    elif change == "basis":

        items[0]["aggregationBasis"] = "time"
        items[0]["unit"] = "seconds"

    elif change == "mixed_engine":

        extra = deepcopy(items[0])
        extra["itemId"] = "elbow"
        extra["engineVersion"] = "synthetic-v2"
        items.append(extra)

    elif change == "missing_item":

        items.clear()

    elif change == "duplicate_item":

        items.append(deepcopy(items[0]))

    elif change == "unevaluated":

        items[0].update({
            "evaluated": 0,
            "warning": 0,
            "compliant": 0,
            "compliancePct": None,
        })

    trend = first_trend(reports)

    assert trend["scoreTrend"] is None


def test_weighted_warning_rate():

    reports = make_reports()

    # 단순 비율 평균과 가중 비율이 다른 사례
    set_warning(reports[0], 4, 5)
    set_warning(reports[1], 4, 15)
    set_warning(reports[2], 1, 10)
    set_warning(reports[3], 9, 30)

    trend = first_trend(
        reports
    )["warningTrends"][0]

    assert trend["previousEvaluated"] == 20
    assert trend["recentEvaluated"] == 40
    assert trend["previousRate"] == 40
    assert trend["recentRate"] == 25
    assert trend["deltaPercentagePoints"] == -15
    assert trend["direction"] == "DECREASED"


def test_zero_warning_is_valid():

    reports = make_reports()

    for report in reports:
        set_warning(report, 0, 10)

    trend = first_trend(
        reports
    )["warningTrends"][0]

    assert trend["previousRate"] == 0
    assert trend["recentRate"] == 0
    assert trend["direction"] == "STABLE"


@pytest.mark.parametrize(
    "change",
    ["engine", "basis", "invalid_warning"],
)
def test_incompatible_warning_data(change):

    reports = make_reports()

    item = posture_item(reports[-1])

    if change == "engine":

        item["engineVersion"] = "synthetic-v2"

    elif change == "basis":

        item["aggregationBasis"] = "time"
        item["unit"] = "seconds"

    else:

        item["warning"] = item["evaluated"] + 1

    trend = first_trend(reports)

    assert trend["warningTrends"] == []


def test_common_warning_item_compared():

    reports = make_reports()

    item = deepcopy(
        posture_item(reports[-1])
    )

    item["itemId"] = "elbow"

    reports[-1]["report"][
        "postureSummary"
    ]["postureItems"].append(item)

    result = first_trend(reports)

    # 종합 점수 비교는 보류하고 공통 항목만 비교
    assert result["scoreTrend"] is None
    assert len(result["warningTrends"]) == 1
    assert result["warningTrends"][0]["itemId"] == "hip"


def test_duplicate_session_not_counted():

    reports = make_reports()[:3]

    reports.append(deepcopy(reports[-1]))

    result = first_trend(reports)

    assert result["observedSessions"] == 3
    assert result["scoreTrend"] is None
    assert result["warningTrends"] == []
    assert result["performanceTrend"] is None


def test_duplicate_exercise_excluded():

    reports = make_reports()

    reports[-1]["report"]["exercises"].append(
        deepcopy(exercise(reports[-1]))
    )

    result = first_trend(reports)

    assert result["observedSessions"] == 3
    assert result["scoreTrend"] is None


def test_unfinished_session_excluded():

    reports = make_reports()

    reports[-1]["report"][
        "status"
    ] = "IN_PROGRESS"

    result = first_trend(reports)

    assert result["observedSessions"] == 3
    assert result["scoreTrend"] is None


def test_unperformed_exercise_excluded():

    reports = make_reports()

    exercise(reports[-1]).update({
        "completedSets": 0,
        "postureScore": None,
        "actualReps": 0,
        "actualDurationSeconds": 0,
    })

    result = first_trend(reports)

    assert result["observedSessions"] == 3
    assert result["scoreTrend"] is None


def test_same_date_order_ambiguous():

    reports = make_reports()

    reports[-1]["workoutDate"] = (
        reports[-2]["workoutDate"]
    )

    result = first_trend(reports)

    assert result["scoreTrend"] is None
    assert result["warningTrends"] == []
    assert result["performanceTrend"] is None


def test_latest_four_sessions_used():

    reports = make_reports(
        (10, 20, 65, 69, 79, 83)
    )

    reports.reverse()

    result = first_trend(reports)

    score = result["scoreTrend"]

    assert result["observedSessions"] == 6
    assert score["previousAverage"] == 67
    assert score["recentAverage"] == 81
    assert score["delta"] == 14

    assert score["previousDates"] == [
        "2026-12-03",
        "2026-12-04",
    ]

    assert score["recentDates"] == [
        "2026-12-05",
        "2026-12-06",
    ]


def test_performance_independent_of_score():

    reports = make_reports()

    posture_item(reports[-1])[
        "engineVersion"
    ] = "synthetic-v2"

    for report, reps, sets, seconds in zip(
        reports,
        [20, 22, 25, 27],
        [2, 2, 3, 3],
        [80, 100, 120, 140],
    ):

        exercise(report).update({
            "actualReps": reps,
            "completedSets": sets,
            "actualDurationSeconds": seconds,
        })

    result = first_trend(reports)

    assert result["scoreTrend"] is None

    performance = result["performanceTrend"]

    assert performance["actualReps"] == {
        "previousAverage": 21,
        "recentAverage": 26,
        "delta": 5,
    }

    assert performance["completedSets"]["delta"] == 1

    assert (
        performance["actualDurationSeconds"]["delta"]
        == 40
    )


def test_original_data_not_modified():

    reports = make_reports()
    original = deepcopy(reports)

    result = analyze(reports)

    render_posture_trends(result)

    assert reports == original


def test_render_insufficient_data():

    answer = render_posture_trends(
        analyze(make_reports()[:3])
    )

    assert "4개 이상" in answer
    assert "판단을 보류" in answer


def test_render_calculated_values():

    answer = render_posture_trends(
        analyze(make_reports())
    )

    assert "67점" in answer
    assert "81점" in answer
    assert "+14점" in answer
    assert "-14%p" in answer
    assert "확정하는 평가는 아니에요" in answer


def test_render_max_two_exercises():

    reports = make_reports()

    for report in reports:

        for exercise_id, name in [
            ("squat", "스쿼트"),
            ("lunge", "런지"),
        ]:

            extra_exercise = deepcopy(
                exercise(report)
            )

            extra_exercise.update({
                "exerciseId": exercise_id,
                "name": name,
            })

            extra_item = deepcopy(
                posture_item(report)
            )

            extra_item["exercise"] = exercise_id

            report["report"]["exercises"].append(
                extra_exercise
            )

            report["report"]["postureSummary"][
                "postureItems"
            ].append(extra_item)

    result = analyze(reports)

    assert result["comparableScoreExercises"] == 3

    answer = render_posture_trends(result)

    displayed = sum(
        f"[{name}]" in answer
        for name in ("푸시업", "스쿼트", "런지")
    )

    assert displayed == 2
    assert "그 외 1개 운동" in answer


@pytest.mark.asyncio
async def test_missing_reports_preserve_original_scope():

    reports = make_reports()

    reports.reverse()

    # 최초 및 마지막 선택 세션의 리포트 누락
    for index, report in enumerate(
        reports, start=1
    ):

        report["selectedIndex"] = index

    facade = AsyncMock()

    facade.get_user_profile.return_value = (
        make_profile()
    )

    facade.get_recent_posture_reports.return_value = {
        "eligibleSessions": 6,
        "selectedSessions": 6,
        "availableReports": 4,
        "missingReports": 2,
        "reports": reports,
    }

    result = await analyze_posture(
        facade, TODAY
    )

    # 기존 최근 3개 선택 세션 중 실제 2개만 분석
    assert result["selectedSessions"] == 3
    assert result["availableReports"] == 2
    assert result["missingReports"] == 1

    assert result["lowestObservedScore"][
        "postureScore"
    ] == 79

    # 신규 추세는 조회된 4개 리포트 사용
    assert result["trendScope"] == {
        "selectedSessions": 6,
        "availableReports": 4,
        "missingReports": 2,
    }

    trend = result["trendAnalysis"][
        "exerciseTrends"
    ][0]

    assert trend["scoreTrend"]["delta"] == 14

    assert "최근 3개 세션" in result["answer"]
    assert "추세 분석은 최근 6개" in result["answer"]

    # 신규 추세 정보는 외부 LLM 입력에서 제외
    projection = project_posture(result)

    assert projection["selectedSessions"] == 3
    assert projection["availableReports"] == 2
    assert "trendAnalysis" not in projection
    assert "trendScope" not in projection
