import math

from app.services.backend_coaching.posture_correction.registry import (
    find_posture_guide,
)


MAX_CORRECTION_GUIDES = 2


def is_valid_observation(observation, unit):

    if type(observation) is not dict:
        return False

    warning = observation.get("warning")
    evaluated = observation.get("evaluated")

    # bool, NaN, Infinity 및 잘못된 집계 차단
    for value in (warning, evaluated):

        if type(value) not in (int, float):
            return False

        if not 0 < value <= 10**9:
            return False

        if not math.isfinite(value):
            return False

    if warning > evaluated:
        return False

    if unit == "repetitions":

        if int(warning) != warning:
            return False

        if int(evaluated) != evaluated:
            return False

    return True


def resolve_correction_guides(repeated_items):

    if type(repeated_items) is not list:
        return ()

    candidates = {}

    for item in repeated_items:

        if type(item) is not dict:
            continue

        affected = item.get("affectedSessions")

        if type(affected) is not int:
            continue

        if not 2 <= affected <= 3:
            continue

        guide = find_posture_guide(
            item.get("exerciseId"),
            item.get("itemId"),
            item.get("engineVersion"),
            item.get("aggregationBasis"),
            item.get("unit"),
        )

        if guide is None:
            continue

        observations = item.get("observations")

        if (
            type(observations) is not list
            or len(observations) < affected
            or len(observations) > 6000
        ):
            continue

        if not all(
            is_valid_observation(
                observation,
                guide.unit,
            )
            for observation in observations
        ):
            continue

        # 동일 교정 항목의 중복 출력 방지
        previous = candidates.get(guide.key)

        if previous is None or affected > previous[0]:

            candidates[guide.key] = (
                affected,
                guide,
            )

    # 발생 세션 수로만 정렬
    # 서로 다른 횟수 및 시간 단위를 합산하지 않음
    ranked = sorted(
        candidates.values(),
        key=lambda item: (
            -item[0],
            item[1].key,
        ),
    )

    return tuple(
        guide
        for _, guide in ranked[
            :MAX_CORRECTION_GUIDES
        ]
    )


def render_correction_guidance(repeated_items):

    guides = resolve_correction_guides(
        repeated_items
    )

    if not guides:
        return ""

    lines = [
        "다음 운동에서 점검할 자세"
    ]

    for guide in guides:

        lines.append(
            f"- {guide.exercise_name} "
            f"({guide.item_name}): "
            f"{guide.correction}"
        )

    lines.append(
        "위 안내는 반복적으로 경고가 발생한 "
        "평가 항목을 기준으로 제공되며, "
        "전체 자세에 대한 진단은 아니에요."
    )

    return "\n".join(lines)
