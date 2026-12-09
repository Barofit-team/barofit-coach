from app.schemas.backend_identity import IdentityProfileResponse

from pydantic import ValidationError


GOAL_ADVICE = {
    "WEIGHT_LOSS": (
        "체중 관리 목표에 맞춰 무리한 운동량 증가보다 "
        "꾸준한 운동 습관을 우선해 주세요."
    ),
    "STRENGTH": (
        "근력 향상을 위해 정확한 동작을 유지하고 "
        "회복 상태에 맞춰 운동 강도를 조절해 주세요."
    ),
    "ENDURANCE": (
        "지구력 향상을 위해 일정한 운동 페이스와 "
        "지속 가능한 운동량을 유지해 주세요."
    ),
    "POSTURE": (
        "자세 개선 목표에 맞춰 운동 횟수보다 "
        "동작의 정확도를 우선해 주세요."
    ),
    "HABIT": (
        "운동 습관 형성을 위해 실천 가능한 "
        "운동 일정을 꾸준히 유지해 주세요."
    ),
}


EXPERIENCE_ADVICE = {
    "NOVICE": (
        "기본 동작부터 천천히 익히고 "
        "충분한 휴식 시간을 확보해 주세요."
    ),
    "BEGINNER": (
        "기본 동작의 정확성을 유지하며 "
        "운동 수행에 점진적으로 익숙해져 보세요."
    ),
    "INTERMEDIATE": (
        "이전 운동 기록과 수행 상태를 비교하여 "
        "운동 강도를 조절해 주세요."
    ),
    "ADVANCED": (
        "운동량뿐 아니라 동작 품질과 "
        "회복 상태까지 함께 관리해 주세요."
    ),
}


STYLE_HEADINGS = {
    "FRIENDLY": "회원님의 목표에 맞춰 함께 실천해 봐요!",
    "CALM": "회원님의 운동 수준에 맞춰 차분하게 진행해 보세요.",
    "SPARTA": "회원님의 목표를 위해 다음 운동에 집중하세요.",
    "ANALYTICAL": "운동 프로필 기반 개인화 코칭입니다.",
}


DISCOMFORT_NAMES = {
    "NECK_SHOULDER": "목·어깨",
    "ARM_WRIST": "팔·손목",
    "BACK": "등",
    "LEG_ANKLE": "다리·발목",
}


QUESTION_ADVICE = {
    "get_tomorrow_coaching": {
        "NOVICE": "내일은 익숙한 기본 동작을 우선 선택해 주세요.",
        "BEGINNER": "내일은 정확하게 수행할 수 있는 루틴을 선택해 주세요.",
        "INTERMEDIATE": "최근 운동량과 비교하여 내일 운동 강도를 결정해 주세요.",
        "ADVANCED": "내일 루틴을 선택할 때 운동 부위별 회복 상태를 점검해 주세요.",
    },
    "get_posture_coaching": {
        "NOVICE": "반복 횟수를 늘리기보다 기본 자세부터 익혀 주세요.",
        "BEGINNER": "동작 속도를 조절하고 자세의 정확성을 확인해 주세요.",
        "INTERMEDIATE": "이전 자세 평가와 비교해 개선 여부를 확인해 주세요.",
        "ADVANCED": "동작별 자세 평가와 피로에 따른 자세 변화를 점검해 주세요.",
    },
    "get_weekly_coaching": {
        "NOVICE": "운동 일정 사이에 충분한 회복 시간을 확보해 주세요.",
        "BEGINNER": "무리하지 않고 지속할 수 있는 일정부터 실천해 주세요.",
        "INTERMEDIATE": "기존 운동 기록과 회복 상태를 함께 고려해 주세요.",
        "ADVANCED": "주간 운동량과 부위별 피로 누적을 함께 관리해 주세요.",
    },
}


def validate_profile(account):
    # 인증된 Identity 응답의 프로필만 사용
    if not isinstance(account, dict):
        return None

    if account.get("isOnboarded") is not True:
        return None

    profile = account.get("profile")

    if not isinstance(profile, dict):
        return None

    try:
        return IdentityProfileResponse.model_validate(profile)

    except ValidationError:
        return None


def build_onboarding_guidance(tool_name, account):
    # 사용자별 온보딩 정보를 검증
    profile = validate_profile(account)

    if profile is None:
        return ""

    if tool_name not in QUESTION_ADVICE:
        return ""

    parts = [
        STYLE_HEADINGS[profile.coachingStyle],
        GOAL_ADVICE[profile.goal],
        EXPERIENCE_ADVICE[profile.experienceLevel],
        QUESTION_ADVICE[tool_name][profile.experienceLevel],
    ]

    # 주간 운동 목표 반영
    if tool_name == "get_tomorrow_coaching":
        parts.append(
            f"설정한 주간 운동 목표는 {profile.weeklyWorkoutDays}일이에요. "
            "기존 운동 일정과 회복 상태를 함께 고려해 주세요."
        )

    elif tool_name == "get_weekly_coaching":
        parts.append(
            f"온보딩에서 설정한 주간 목표 {profile.weeklyWorkoutDays}일을 "
            "기준으로 실천 가능한 계획을 선택해 주세요."
        )

    # 불편한 신체 부위는 진단하지 않고 주의사항만 안내
    if profile.discomfortAreas:
        areas = ", ".join(
            DISCOMFORT_NAMES[area]
            for area in sorted(profile.discomfortAreas)
        )

        parts.append(
            f"불편한 부위로 설정한 {areas}에 부담이 되는 "
            "동작은 무리해서 수행하지 마세요. "
            "통증이 발생하면 운동을 중단해 주세요."
        )

    return "\n".join(parts)


def personalize_answer(tool_name, account, base_answer):
    # 기존 운동 데이터와 분석 결과는 변경하지 않음
    guidance = build_onboarding_guidance(
        tool_name,
        account,
    )

    if not guidance:
        return base_answer

    answer = f"{base_answer}\n\n{guidance}"

    # 기존 응답 길이 제한 유지
    if len(answer) > 8000:
        return base_answer

    return answer
