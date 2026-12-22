from datetime import date, timedelta
from fractions import Fraction
from itertools import groupby


DIFFICULTIES = frozenset({
    "BEGINNER",
    "INTERMEDIATE",
    "ADVANCED",
})

RANKING_GUIDANCE = (
    "최근 이틀간 실제 수행한 운동과의 중복도를 고려해 "
    "동일 난이도와 평가 지원 상태의 추천 후보 순서를 조정했어요. "
    "실제 회복 상태는 확인되지 않았으므로 "
    "현재 컨디션을 함께 고려해 주세요."
)


def build_recent_exercise_weights(history, today):

    # 최근 이틀간 실제 수행한 운동만 반영
    weights = {}

    date_weights = {
        today.isoformat(): 2,
        (today - timedelta(days=1)).isoformat(): 1,
    }

    for session in history:

        weight = date_weights.get(
            session.get("workoutDate"),
            0,
        )

        if weight == 0:
            continue

        if session.get("performedSets", 0) <= 0:
            continue

        for exercise in session["exercises"]:

            if exercise["performedSets"] <= 0:
                continue

            identifier = exercise["exerciseId"]

            # 동일 운동의 반복 기록은 최대 최근 가중치만 반영
            weights[identifier] = max(
                weights.get(identifier, 0),
                weight,
            )

    return weights


def get_exercise_ids(candidate):

    return {
        item["exerciseId"]
        for item in candidate["template"]["exercises"]
    }


def overlap_score(candidate, weights):

    identifiers = get_exercise_ids(candidate)

    if not identifiers:
        return None

    return Fraction(
        sum(
            weights.get(identifier, 0)
            for identifier in identifiers
        ),
        len(identifiers),
    )


def ranking_group(candidate):

    template = candidate["template"]

    return (
        template.get("difficulty"),
        candidate.get("assessmentReady"),
    )


def rerank_recommendations(
    recommendations,
    history,
    today,
    *,
    has_existing_plan=False,
):

    # 원본 후보 및 기존 계획 보존
    original = list(recommendations)

    if has_existing_plan or len(original) < 2:
        return original

    if type(today) is not date:
        raise ValueError("Invalid ranking date")

    weights = build_recent_exercise_weights(
        history,
        today,
    )

    if not weights:
        return original

    # 난이도 또는 평가 지원 정보가 부족하면 기존 순서 유지
    if any(
        item["template"].get("difficulty")
        not in DIFFICULTIES
        or type(item.get("assessmentReady")) is not bool
        or not get_exercise_ids(item)
        for item in original
    ):
        return original

    ranked = []

    # 연속된 동일 조건 후보 내에서만 안정 정렬
    for _, group in groupby(
        original,
        key=ranking_group,
    ):

        ranked.extend(
            sorted(
                group,
                key=lambda item: overlap_score(
                    item,
                    weights,
                ),
            )
        )

    return ranked
