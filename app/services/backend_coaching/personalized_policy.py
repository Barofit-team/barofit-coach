import json

from types import MappingProxyType

from app.security.json_safety import strict_json_loads

from app.services.backend_coaching.llm_response_policy import (
    CoachingOutputError,
    CLOSING_MESSAGES,
)


MAX_PERSONALIZED_OUTPUT_LENGTH = 1024

MAX_SELECTED_ADVICE = 2

TOMORROW = "get_tomorrow_coaching"
POSTURE = "get_posture_coaching"
WEEKLY = "get_weekly_coaching"


GOAL_ADVICE = MappingProxyType({
    "WEIGHT_LOSS": (
        "체중 관리 목표를 위해 단기간의 운동량보다 "
        "지속 가능한 운동 습관에 집중해 보세요."
    ),
    "STRENGTH": (
        "근력 향상을 위해 정확한 동작을 유지하고 "
        "수행 상태에 맞춰 운동 강도를 조절해 보세요."
    ),
    "ENDURANCE": (
        "지구력 향상을 위해 무리하지 않는 범위에서 "
        "일정한 운동 페이스를 유지해 보세요."
    ),
    "POSTURE": (
        "자세 개선 목표에 맞춰 반복 횟수보다 "
        "동작의 정확도를 우선해 보세요."
    ),
    "HABIT": (
        "운동 습관 형성을 위해 무리한 목표보다 "
        "실천 가능한 일정을 꾸준히 유지해 보세요."
    ),
})


EXPERIENCE_ADVICE = MappingProxyType({
    "NOVICE": (
        "처음에는 기본 동작을 익히는 데 "
        "집중하고 충분히 쉬어 주세요."
    ),
    "BEGINNER": (
        "기본 동작을 정확하게 반복하면서 "
        "운동 수행에 익숙해져 보세요."
    ),
    "INTERMEDIATE": (
        "이전 운동 기록과 이번 수행 상태를 "
        "비교하며 운동 강도를 조절해 보세요."
    ),
    "ADVANCED": (
        "운동량뿐 아니라 동작 품질과 "
        "회복 상태도 함께 점검해 보세요."
    ),
})


STYLE_HEADINGS = MappingProxyType({
    "FRIENDLY": "함께 실천해 봐요.",
    "CALM": "차분하게 운동을 준비해 보세요.",
    "SPARTA": "다음 운동에 집중하세요.",
    "ANALYTICAL": "다음 운동의 핵심 관리 항목입니다.",
})


CATEGORY_NAMES = MappingProxyType({
    "FULL_BODY": "전신",
    "LOWER_BODY": "하체",
    "UPPER_BODY": "상체",
    "BACK": "등",
    "CORE": "코어",
    "CARDIO": "유산소",
})


def build_advice_catalog(tool_name, data):

    # 검증된 Projection 데이터만 사용
    catalog = {}

    profile = data.get("profile")

    if tool_name in {TOMORROW, WEEKLY} and profile:

        catalog["GOAL"] = GOAL_ADVICE[
            profile["goal"]
        ]

        catalog["EXPERIENCE"] = EXPERIENCE_ADVICE[
            profile["experienceLevel"]
        ]

    if tool_name == TOMORROW:

        for candidate in data["recommendations"]:

            ref = candidate["candidateRef"]

            category = CATEGORY_NAMES[
                candidate["category"]
            ]

            catalog[f"ROUTINE_{ref}"] = (
                f"추천 후보 중 {category} 운동을 "
                "살펴보고 현재 컨디션에 맞는 "
                "루틴인지 확인해 보세요."
            )

        if data["recentPerformedSessions"] == 0:

            catalog["START_GRADUALLY"] = (
                "조회 범위에서 수행한 운동 세션이 "
                "확인되지 않았으므로 처음부터 "
                "무리하지 않는 것이 중요해요."
            )

        else:

            catalog["COMPARE_HISTORY"] = (
                "최근 운동 기록과 비교해 "
                "이번 운동에서 수행하기 어려운 "
                "동작이 있는지 확인해 보세요."
            )

    elif tool_name == POSTURE:

        lowest = data["lowestObservedScore"]

        if lowest is not None:

            # 점수 재설명 대신 구체적인 연습 행동 안내
            catalog["REVIEW_SCORE"] = (
                "점수가 낮았던 운동은 동작 속도를 "
                "조절하며 정확한 자세를 연습해 보세요."
            )

        warnings = data["repeatedWarningItems"]

        if warnings:

            # 반복 발생 횟수 대신 개선 행동 안내
            catalog["REPEATED_WARNING"] = (
                "반복 경고가 발생한 평가 항목을 "
                "다음 운동의 우선 개선 목표로 "
                "설정해 보세요."
            )

        catalog["TRACK_NEXT_WORKOUT"] = (
            "다음 운동에서도 자세 점수와 "
            "경고 기록을 확인하면서 "
            "수행 상태를 비교해 보세요."
        )

        if data["missingReports"] > 0:

            catalog["LIMITED_COVERAGE"] = (
                "일부 리포트가 조회되지 않았으므로 "
                "현재 결과만으로 전체 운동 자세를 "
                "판단하기는 어려워요."
            )

    elif tool_name == WEEKLY:

        remaining = data["remainingGoal"]

        if remaining > 0:

            catalog["REMAINING_GOAL"] = (
                f"이번 주 남은 운동 목표는 "
                f"{remaining}일이에요. 남은 일정을 "
                "컨디션에 맞춰 실천해 보세요."
            )

        if data["suggestedDates"]:

            catalog["FOLLOW_SUGGESTIONS"] = (
                "제안된 운동 후보 날짜와 "
                "기존 일정을 비교한 후 "
                "실천 가능한 계획을 선택해 보세요."
            )

        if data["remainingUnscheduledDays"] > 0:

            catalog["AVOID_CATCHUP"] = (
                "남은 목표를 달성하기 위해 "
                "운동을 무리하게 몰아서 "
                "수행하지는 마세요."
            )

    return catalog


def required_advice_refs(catalog):

    priority = (
        "LIMITED_COVERAGE",
        "AVOID_CATCHUP",
        "START_GRADUALLY",
        "REPEATED_WARNING",
        "GOAL",
    )

    return [
        ref for ref in priority
        if ref in catalog
    ][:MAX_SELECTED_ADVICE]


def resolve_advice_refs(references, catalog):

    required = required_advice_refs(catalog)

    # 필수 조언 우선 보존 후 모델 선택 반영
    combined = required + [
        ref for ref in references
        if ref not in required
    ]

    return combined[:MAX_SELECTED_ADVICE]


def build_personalized_instruction(catalog):

    # 모델이 선택할 수 있는 근거 기반 조언 목록
    candidates = json.dumps(
        catalog,
        ensure_ascii=False,
        allow_nan=False,
    )

    return (
        "[출력 형식]\n"
        "검증된 코칭 조언 중 사용자에게 적합한 "
        "조언을 최대 두 개 선택한다.\n"
        "선택한 조언은 중요한 순서대로 배치한다.\n"
        "반드시 JSON 객체 하나만 반환한다.\n"
        '{"adviceRefs":["GOAL"],'
        '"closingRef":"NONE"}\n'
        "위 GOAL은 형식 예시이며 실제 후보에 "
        "포함된 참조값만 사용할 수 있다.\n"
        "adviceRefs는 중복 없는 배열이며 "
        "비어 있어도 된다.\n"
        "closingRef 허용값: NONE, ENCOURAGING, "
        "REFLECTIVE, CAUTIOUS.\n"
        "다른 필드, 자유 텍스트, Markdown, "
        "Tool 호출은 금지한다.\n"
        "운동 점수, 날짜, 일정 저장 여부를 "
        "새로 생성하지 않는다.\n\n"
        "필수 조언 참조값을 우선 선택한다. "
        "필수 조언이 두 개라면 두 개 모두 선택한다. "
        "나머지 공간에는 적합한 조언을 선택한다.\n"
        f"필수 조언: {required_advice_refs(catalog)}\n"
        f"허용된 조언 후보: {candidates}"
    )


def validate_personalized_output(text, catalog):

    def reject():
        raise CoachingOutputError(
            "Invalid personalized coaching output"
        )

    if (
        type(text) is not str
        or not text.strip()
        or len(text) > MAX_PERSONALIZED_OUTPUT_LENGTH
    ):
        reject()

    try:

        result = strict_json_loads(text)

    except (ValueError, TypeError, RecursionError):

        reject()

    if type(result) is not dict:

        reject()

    if set(result) != {
        "adviceRefs", "closingRef"
    }:

        reject()

    references = result["adviceRefs"]

    if (
        type(references) is not list
        or len(references) > MAX_SELECTED_ADVICE
    ):

        reject()

    if any(
        type(ref) is not str or ref not in catalog
        for ref in references
    ):

        reject()

    if len(set(references)) != len(references):

        reject()

    closing = result["closingRef"]

    if (
        type(closing) is not str
        or closing not in CLOSING_MESSAGES
    ):

        reject()

    return references, closing


def render_personalized_output(
    text,
    catalog,
    data,
):

    references, closing = (
        validate_personalized_output(
            text,
            catalog,
        )
    )

    # 모델 선택에서 누락된 필수 조언 보완
    references = resolve_advice_refs(
        references,
        catalog,
    )

    parts = []

    if references:

        profile = data.get("profile", {})

        style = profile.get(
            "coachingStyle",
            "FRIENDLY",
        )

        heading = STYLE_HEADINGS[style]

        advice = "\n".join(
            f"- {catalog[ref]}"
            for ref in references
        )

        parts.append(
            f"{heading}\n{advice}"
        )

    closing_message = CLOSING_MESSAGES[closing]

    if closing_message:

        parts.append(closing_message)

    # 모델의 자유 텍스트를 직접 반환하지 않음
    return "\n\n".join(parts)
