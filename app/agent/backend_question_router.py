"""운동 코칭 질문 제한 및 의도 매핑."""

import unicodedata

from types import MappingProxyType


MAX_QUESTION_LENGTH = 2000

INTENT_QUESTIONS = {
    "get_tomorrow_coaching": (
        "내일 운동 루틴 추천해줘",
        "내일 운동 추천해줘",
        "내일 무슨 운동 할까",
        "내일 어떤 운동을 하면 좋을까",
        "내일 뭐 운동하지",
        "내일 운동 계획 추천해줘",
        "내일 운동 루틴 추천해 주세요",
        "내일 할 운동 알려줘",
        "내일 할 운동 추천해줘",
        "내일 운동 뭐 할까",
    ),

    "get_posture_coaching": (
        "내가 어려워하는 운동 개선점 알려줘",
        "내 운동 자세 개선점 알려줘",
        "내 자세 개선점 알려줘",
        "내 자세 중 고쳐야 할 부분이 뭐야",
        "내 운동 자세 분석해줘",
        "최근 운동 자세 개선점 알려줘",
        "내 운동 자세에서 부족한 부분 알려줘",
        "내 운동 자세를 평가해줘",
        "최근 운동 자세 평가 알려줘",
        "내 운동에서 개선할 점 알려줘",
    ),

    "get_weekly_coaching": (
        "이번 주 운동 계획 어떻게 해볼까",
        "이번 주 운동 계획 짜줘",
        "이번 주 운동 스케줄 짜줘",
        "이번 주 운동 일정 추천해줘",
        "이번 주 운동 계획 추천해줘",
        "이번 주 운동 목표 어떻게 달성하지",
        "이번 주 운동 어떻게 할까",
        "이번 주 남은 운동 계획 알려줘",
        "이번 주 운동 일정 어떻게 잡을까",
        "이번 주 운동 루틴 계획해줘",
    ),
}


# 허용된 질문만 결정적으로 Tool에 연결
QUESTION_TO_TOOL = MappingProxyType({
    question: tool
    for tool, questions in INTENT_QUESTIONS.items()
    for question in questions
})


def normalize_question(question: str) -> str:

    if type(question) is not str:

        raise ValueError("Invalid coaching question")

    return " ".join(
        unicodedata.normalize(
            "NFC", question
        )
        .strip()
        .rstrip("?!？。")
        .split()
    )


def resolve_coaching_tool(question: str):

    if type(question) is not str:

        raise ValueError("Invalid coaching question")

    if not question or len(question) > MAX_QUESTION_LENGTH:

        return None

    # 부분 문자열 매칭 및 임의 명령 실행 금지
    return QUESTION_TO_TOOL.get(
        normalize_question(question)
    )
