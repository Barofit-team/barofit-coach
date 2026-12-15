from collections import defaultdict
from datetime import date
from math import isfinite
from statistics import mean


MIN_TREND_SESSIONS = 4
GROUP_SIZE = 2

SCORE_THRESHOLD = 5.0
WARNING_THRESHOLD = 5.0


def valid_number(value, minimum=0, maximum=None):

    if type(value) not in (int, float):
        return False

    if not isfinite(value) or value < minimum:
        return False

    return maximum is None or value <= maximum


def classify_change(delta, threshold):

    if delta >= threshold:
        return "INCREASED"

    if delta <= -threshold:
        return "DECREASED"

    return "STABLE"


def evaluation_key(item):

    return (
        item["itemId"],
        item["engineVersion"],
        item["aggregationBasis"],
        item["unit"],
    )


def build_score_signature(items):

    # 평가 항목과 엔진 버전의 비교 가능성 확인
    if not items:
        return None

    keys = set()
    item_ids = set()
    versions = set()

    for item in items:

        evaluated = item["evaluated"]

        if not valid_number(evaluated) or evaluated == 0:
            return None

        key = evaluation_key(item)

        if not item["engineVersion"]:
            return None

        if key in keys or item["itemId"] in item_ids:
            return None

        keys.add(key)
        item_ids.add(item["itemId"])
        versions.add(item["engineVersion"])

    # 여러 엔진 버전이 혼합된 세션 제외
    if len(versions) != 1:
        return None

    return tuple(sorted(keys))


def collect_observations(report_data):

    grouped = defaultdict(list)
    seen_sessions = set()

    for entry in report_data["reports"]:

        report = entry["report"]
        session_id = report["sessionId"]

        if session_id in seen_sessions:
            continue

        seen_sessions.add(session_id)

        if report["status"] not in {
            "COMPLETED", "ABANDONED"
        }:
            continue

        workout_date = date.fromisoformat(
            entry["workoutDate"]
        )

        items_by_exercise = defaultdict(list)
        exercises = defaultdict(list)

        for item in report["postureSummary"]["postureItems"]:

            items_by_exercise[item["exercise"]].append(
                item
            )

        for exercise in report["exercises"]:

            exercises[exercise["exerciseId"]].append(
                exercise
            )

        for exercise_id, entries in exercises.items():

            # 동일 세션 내 중복 운동의 종합 점수 혼합 방지
            if len(entries) != 1:
                continue

            exercise = entries[0]

            if exercise["completedSets"] <= 0:
                continue

            items = items_by_exercise[exercise_id]

            grouped[exercise_id].append({
                "workoutDate": workout_date.isoformat(),
                "name": exercise["name"],
                "postureScore": exercise["postureScore"],
                "completedSets": exercise["completedSets"],
                "actualReps": exercise["actualReps"],
                "actualDurationSeconds": (
                    exercise["actualDurationSeconds"]
                ),
                "signature": build_score_signature(items),
                "items": items,
            })

    # 날짜 오름차순 정렬
    for observations in grouped.values():

        observations.sort(
            key=lambda item: item["workoutDate"]
        )

    return grouped


def compare_posture_scores(observations):

    # 최근 네 개 기록을 기준으로 비교
    if len(observations) < MIN_TREND_SESSIONS:
        return None

    window = observations[-MIN_TREND_SESSIONS:]

    # 동일 날짜의 세션은 시간 순서 확인 불가
    dates = {item["workoutDate"] for item in window}

    if len(dates) != MIN_TREND_SESSIONS:
        return None

    signature = window[0]["signature"]

    if signature is None:
        return None

    if any(
        item["signature"] != signature
        or not valid_number(
            item["postureScore"], 0, 100
        )
        for item in window
    ):
        return None

    previous = mean(
        item["postureScore"]
        for item in window[:GROUP_SIZE]
    )

    recent = mean(
        item["postureScore"]
        for item in window[GROUP_SIZE:]
    )

    delta = recent - previous

    return {
        "previousAverage": round(previous, 2),
        "recentAverage": round(recent, 2),
        "delta": round(delta, 2),
        "direction": classify_change(
            delta, SCORE_THRESHOLD
        ),
        "previousSessions": GROUP_SIZE,
        "recentSessions": GROUP_SIZE,
        "engineVersion": signature[0][1],
        "evaluatedItems": len(signature),
        "previousDates": [
            item["workoutDate"]
            for item in window[:GROUP_SIZE]
        ],
        "recentDates": [
            item["workoutDate"]
            for item in window[GROUP_SIZE:]
        ],
    }


def warning_rate(items):

    warning = 0.0
    evaluated = 0.0

    for item in items:

        w = item["warning"]
        e = item["evaluated"]

        if (
            not valid_number(w)
            or not valid_number(e)
            or w > e
            or e == 0
        ):
            return None

        warning += w
        evaluated += e

    if evaluated == 0:
        return None

    return 100 * warning / evaluated


def compare_warning_rates(observations):

    if len(observations) < MIN_TREND_SESSIONS:
        return []

    window = observations[-MIN_TREND_SESSIONS:]

    if len({
        item["workoutDate"]
        for item in window
    }) != MIN_TREND_SESSIONS:
        return []

    item_maps = []

    for observation in window:

        mapped = {}
        ambiguous_ids = set()

        # 동일 항목의 혼합 엔진 또는 중복 집계 방지
        counts = defaultdict(int)

        for item in observation["items"]:
            counts[item["itemId"]] += 1

        for item_id, count in counts.items():

            if count != 1:
                ambiguous_ids.add(item_id)

        for item in observation["items"]:

            if (
                item["itemId"] in ambiguous_ids
                or not item["engineVersion"]
                or not valid_number(item["evaluated"])
                or item["evaluated"] == 0
            ):
                continue

            mapped[evaluation_key(item)] = item

        item_maps.append(mapped)

    # 네 개 세션에 모두 존재하는 동일 평가 항목
    common = set(item_maps[0])

    for mapped in item_maps[1:]:
        common.intersection_update(mapped)

    trends = []

    for key in sorted(common):

        previous_items = [
            item_maps[index][key]
            for index in range(GROUP_SIZE)
        ]

        recent_items = [
            item_maps[index][key]
            for index in range(
                GROUP_SIZE, MIN_TREND_SESSIONS
            )
        ]

        previous = warning_rate(previous_items)
        recent = warning_rate(recent_items)

        if previous is None or recent is None:
            continue

        delta = recent - previous

        item_id, version, basis, unit = key

        trends.append({
            "itemId": item_id,
            "engineVersion": version,
            "aggregationBasis": basis,
            "unit": unit,
            "previousRate": round(previous, 2),
            "recentRate": round(recent, 2),
            "deltaPercentagePoints": round(delta, 2),
            "direction": classify_change(
                delta, WARNING_THRESHOLD
            ),
            "previousEvaluated": sum(
                item["evaluated"]
                for item in previous_items
            ),
            "recentEvaluated": sum(
                item["evaluated"]
                for item in recent_items
            ),
        })

    return trends


def compare_performance(observations):

    if len(observations) < MIN_TREND_SESSIONS:
        return None

    window = observations[-MIN_TREND_SESSIONS:]

    if len({
        item["workoutDate"]
        for item in window
    }) != MIN_TREND_SESSIONS:
        return None

    result = {}

    for field in (
        "completedSets",
        "actualReps",
        "actualDurationSeconds",
    ):

        if any(
            not valid_number(item[field])
            for item in window
        ):
            continue

        previous = mean(
            item[field]
            for item in window[:GROUP_SIZE]
        )

        recent = mean(
            item[field]
            for item in window[GROUP_SIZE:]
        )

        result[field] = {
            "previousAverage": round(previous, 2),
            "recentAverage": round(recent, 2),
            "delta": round(recent - previous, 2),
        }

    return result or None


def analyze_posture_trends(report_data):

    grouped = collect_observations(report_data)

    results = []

    for exercise_id, observations in sorted(
        grouped.items()
    ):

        score = compare_posture_scores(observations)

        warnings = compare_warning_rates(observations)

        performance = compare_performance(observations)

        results.append({
            "exerciseId": exercise_id,
            "name": observations[-1]["name"],
            "observedSessions": len(observations),
            "scoreTrend": score,
            "warningTrends": warnings,
            "performanceTrend": performance,
        })

    return {
        "exerciseTrends": results,
        "comparableScoreExercises": sum(
            item["scoreTrend"] is not None
            for item in results
        ),
        "comparableWarningExercises": sum(
            bool(item["warningTrends"])
            for item in results
        ),
        "comparablePerformanceExercises": sum(
            item["performanceTrend"] is not None
            for item in results
        ),
    }


def render_posture_trends(analysis):

    comparable = [
        item for item in analysis["exerciseTrends"]
        if (
            item["scoreTrend"] is not None
            or item["warningTrends"]
            or item["performanceTrend"] is not None
        )
    ]

    if not comparable:
        return (
            "운동 변화 추세를 비교하려면 동일 운동의 "
            "비교 가능한 평가 기록이 4개 이상 필요해요. "
            "현재는 추세 판단을 보류했어요."
        )

    # 자세 점수와 경고 변화가 확인된 운동 우선
    comparable.sort(
        key=lambda item: (
            item["scoreTrend"] is None,
            not bool(item["warningTrends"]),
            item["exerciseId"],
        )
    )

    lines = [
        "최근 운동 변화 분석",
        "이전 2회와 최근 2회의 운동 기록을 비교했어요.",
    ]

    for item in comparable[:2]:

        name = item["name"]

        lines.append(f"\n[{name}]")

        score = item["scoreTrend"]

        if score is not None:

            previous = score["previousAverage"]
            recent = score["recentAverage"]
            delta = score["delta"]

            lines.append(
                f"- 평균 자세 점수: "
                f"{previous:g}점 → {recent:g}점 "
                f"({delta:+g}점)"
            )

            if score["direction"] == "INCREASED":
                lines.append(
                    "  이전 평가보다 점수가 상승했어요."
                )

            elif score["direction"] == "DECREASED":
                lines.append(
                    "  이전 평가보다 점수가 낮아졌어요. "
                    "정확한 동작을 다시 점검해 주세요."
                )

            else:
                lines.append(
                    "  설정된 변화 기준인 5점에 "
                    "도달하지 않았어요."
                )

        else:

            lines.append(
                "- 자세 점수: 비교 가능한 평가 기준이 "
                "충분하지 않아 판단을 보류했어요."
            )

        warnings = sorted(
            item["warningTrends"],
            key=lambda warning: (
                -abs(
                    warning["deltaPercentagePoints"]
                ),
                warning["itemId"],
            ),
        )

        if warnings:

            lines.append(
                "- 동일 자세 평가 항목의 경고 비율:"
            )

            for index, warning in enumerate(
                warnings[:2],
                start=1,
            ):

                previous = warning["previousRate"]
                recent = warning["recentRate"]
                delta = warning["deltaPercentagePoints"]

                lines.append(
                    f"  항목 {index}: "
                    f"{previous:g}% → {recent:g}% "
                    f"({delta:+g}%p)"
                )

        performance = item["performanceTrend"]

        if performance:

            labels = {
                "completedSets": ("완료 세트", "세트"),
                "actualReps": ("수행 횟수", "회"),
                "actualDurationSeconds": (
                    "수행 시간", "초"
                ),
            }

            for field, (label, unit) in labels.items():

                value = performance.get(field)

                if value is None:
                    continue

                previous = value["previousAverage"]
                recent = value["recentAverage"]

                if previous == 0 and recent == 0:
                    continue

                lines.append(
                    f"- 세션당 평균 {label}: "
                    f"{previous:g}{unit} → "
                    f"{recent:g}{unit}"
                )

    if len(comparable) > 2:

        lines.append(
            f"\n그 외 {len(comparable) - 2}개 운동도 "
            "비교 가능한 기록이 확인됐어요."
        )

    lines.append(
        "\n이 결과는 조회된 운동 기록의 변화이며, "
        "실제 운동 능력이나 건강 상태의 향상을 "
        "확정하는 평가는 아니에요."
    )

    return "\n".join(lines)
