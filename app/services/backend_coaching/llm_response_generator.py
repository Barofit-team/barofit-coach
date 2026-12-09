import asyncio
import json
import logging
import math

logger = logging.getLogger(__name__)

from dataclasses import dataclass, field

from app.agent.llm_client import LLMResult

from app.services.retry_policy import (
    ProviderFailure,
)

from app.services.backend_coaching.llm_prompt_builder import (
    build_coaching_prompt,
)

from app.services.backend_coaching.llm_validation import (
    ProjectionError,
)

from app.services.backend_coaching.llm_response_policy import (
    CoachingOutputError,
    render_model_output,
)


OUTPUT_INSTRUCTION = """
[출력 형식]

운동 기록과 코칭 사실은 애플리케이션에서 제공한다.

당신은 사용자에게 적합한 마무리 표현만 선택한다.

반드시 다음 형식의 JSON 객체 하나만 반환한다.

{"closingRef": "NONE"}

closingRef에 허용되는 값:

- NONE: 추가 표현이 필요하지 않은 경우
- ENCOURAGING: 꾸준한 운동을 격려하는 표현
- REFLECTIVE: 운동 후 컨디션 확인을 권하는 표현
- CAUTIOUS: 무리하지 않는 운동을 권하는 표현

다른 필드, 자유 텍스트, Markdown, Tool 호출은 금지한다.
운동 기록, 점수, 날짜, 일정 저장 여부를 생성하지 않는다.
""".strip()


from app.services.backend_coaching.personalized_policy import (
    build_advice_catalog,
    build_personalized_instruction,
    render_personalized_output,
)


MAX_FINAL_ANSWER_LENGTH = 8000


@dataclass(frozen=True, slots=True)
class CoachingGeneration:

    answer: str = field(repr=False)

    mode: str

    fallback_reason: str | None = None


def should_generate(tool_name, data):

    # 프로필 미등록 상태에서는 기존 안내 유지
    if tool_name == "get_tomorrow_coaching":

        return (
            data["isOnboarded"]
            and not data.get("hasExistingPlan", False)
            and bool(data["recommendations"])
        )

    if tool_name == "get_posture_coaching":

        return (
            data["availableReports"] > 0
            and data["lowestObservedScore"] is not None
        )

    if tool_name == "get_weekly_coaching":

        return (
            data["isOnboarded"]
            and data["completedDatesConsistent"]
            and data["weeklyGoalConsistent"]
            and data["remainingGoal"] > 0
            and bool(data["suggestedDates"])
        )

    return False


class CoachingResponseGenerator:

    def __init__(
        self,
        llm_client,
        *,
        timeout=30.0,
        personalized=False,
    ):

        if not callable(
            getattr(llm_client, "generate", None)
        ):
            raise TypeError(
                "LLM generation interface required"
            )

        if (
            type(timeout) not in (int, float)
            or not math.isfinite(timeout)
            or not 0 < timeout <= 60
        ):
            raise ValueError(
                "Invalid coaching generation timeout"
            )

        if type(personalized) is not bool:
            raise TypeError(
                "Invalid personalized mode"
            )

        self._personalized = personalized
        self._llm_client = llm_client
        self._timeout = timeout

    async def generate(
        self,
        tool_name,
        payload,
        base_answer,
    ):

        # 기존 Backend 답변을 변경하지 않고 보존
        if (
            type(base_answer) is not str
            or not base_answer.strip()
            or len(base_answer) > MAX_FINAL_ANSWER_LENGTH
        ):
            raise ValueError(
                "Invalid base coaching answer"
            )

        try:

            prompt = build_coaching_prompt(
                tool_name,
                payload,
            )

        except ProjectionError:

            # 검증되지 않은 데이터는 모델에 전달하지 않음
            return CoachingGeneration(
                answer=base_answer,
                mode="fallback",
                fallback_reason="invalid_projection",
            )

        projected = json.loads(
            prompt.data_message
        )["data"]

        if not should_generate(
            tool_name,
            projected,
        ):

            return CoachingGeneration(
                answer=base_answer,
                mode="skipped",
            )

        try:

            catalog = {}

            output_instruction = OUTPUT_INSTRUCTION

            # 개인화 모드는 명시적으로 활성화
            if self._personalized:

                catalog = build_advice_catalog(
                    tool_name,
                    projected,
                )

                # 이미 적용된 온보딩 조언은 중복 선택하지 않음
                if payload.get("onboardingPersonalized") is True:

                    catalog.pop("GOAL", None)
                    catalog.pop("EXPERIENCE", None)

                output_instruction = (
                    build_personalized_instruction(
                        catalog
                    )
                )

            async with asyncio.timeout(
                self._timeout
            ):

                result = await self._llm_client.generate(
                    instructions=(
                        prompt.system_instruction
                        + "\n\n"
                        + output_instruction
                    ),
                    input_items=[
                        {
                            "role": "user",
                            "content": prompt.data_message,
                        }
                    ],
                    tools=None,
                )

            # Tool 호출 및 추가 모델 실행 정보 차단
            if (
                not isinstance(result, LLMResult)
                or result.tool_calls
                or result.output_items
            ):
                raise CoachingOutputError(
                    "Unexpected model response"
                )

            if self._personalized:

                closing = render_personalized_output(
                    result.text,
                    catalog,
                    projected,
                )

            else:

                closing = render_model_output(
                    result.text
                )

            answer = (
                f"{base_answer}\n\n{closing}"
                if closing else base_answer
            )

            if len(answer) > MAX_FINAL_ANSWER_LENGTH:

                raise CoachingOutputError(
                    "Coaching answer limit exceeded"
                )

            return CoachingGeneration(
                answer=answer,
                mode="generated",
            )

        except asyncio.CancelledError:

            # 연결 종료 및 작업 취소 전파
            raise

        except TimeoutError as exc:

            logger.warning("Coaching LLM fallback: tool=%s reason=provider_timeout exc=%s", tool_name, type(exc).__name__)
            return CoachingGeneration(
                answer=base_answer,
                mode="fallback",
                fallback_reason="provider_timeout",
            )

        except ProviderFailure as exc:

            logger.warning("Coaching LLM fallback: tool=%s reason=provider_failure exc=%s(%s)", tool_name, type(exc).__name__, exc)
            return CoachingGeneration(
                answer=base_answer,
                mode="fallback",
                fallback_reason="provider_failure",
            )

        except CoachingOutputError as exc:

            logger.warning("Coaching LLM fallback: tool=%s reason=invalid_model_output exc=%s(%s)", tool_name, type(exc).__name__, exc)
            return CoachingGeneration(
                answer=base_answer,
                mode="fallback",
                fallback_reason="invalid_model_output",
            )

        except Exception as exc:

            # Provider 오류 원문 및 민감 정보 노출 방지
            logger.warning("Coaching LLM fallback: tool=%s reason=generation_failed exc=%s(%s)", tool_name, type(exc).__name__, exc)
            return CoachingGeneration(
                answer=base_answer,
                mode="fallback",
                fallback_reason="generation_failed",
            )
