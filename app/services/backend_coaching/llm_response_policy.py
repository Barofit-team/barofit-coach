from types import MappingProxyType

from app.security.json_safety import (
    strict_json_loads,
)


MAX_MODEL_OUTPUT_LENGTH = 1024


CLOSING_MESSAGES = MappingProxyType({
    "NONE": "",
    "ENCOURAGING": (
        "자신의 운동 페이스를 "
        "꾸준히 유지해 보세요."
    ),
    "REFLECTIVE": (
        "운동 후 몸의 상태와 "
        "컨디션도 함께 확인해 보세요."
    ),
    "CAUTIOUS": (
        "현재 컨디션에 맞춰 "
        "무리하지 않는 것이 중요해요."
    ),
})


class CoachingOutputError(ValueError):
    """코칭 모델 출력 검증 실패."""


def reject_output():

    raise CoachingOutputError(
        "Invalid coaching model output"
    )


def validate_model_output(text):

    # 응답 형식 및 크기 검사
    if (
        type(text) is not str
        or not text.strip()
        or len(text) > MAX_MODEL_OUTPUT_LENGTH
    ):
        reject_output()

    try:

        result = strict_json_loads(text)

    except (
        ValueError,
        TypeError,
        RecursionError,
    ):

        reject_output()

    # 허용된 필드 외에는 모두 차단
    if type(result) is not dict:
        reject_output()

    if set(result) != {"closingRef"}:
        reject_output()

    reference = result["closingRef"]

    if (
        type(reference) is not str
        or reference not in CLOSING_MESSAGES
    ):
        reject_output()

    return reference


def render_model_output(text):

    reference = validate_model_output(text)

    # LLM 원문 대신 검증된 내부 문구 반환
    return CLOSING_MESSAGES[reference]
