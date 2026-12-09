import asyncio
import logging

logger = logging.getLogger(__name__)

from app.security.auth_policy import AuthenticationError

from app.security.credential_context import (
    bind_backend_credentials,
    require_backend_credentials,
    require_credential_lease,
)

from app.services.backend_coaching.llm_response_generator import (
    CoachingResponseGenerator,
)

from app.agent.orchestrator import AgentResult

from app.agent.tool_registry import ToolExecutionError

from app.agent.backend_question_router import (
    resolve_coaching_tool,
)

from app.clients.exceptions import (
    BarofitAuthenticationError,
    BarofitPermissionError,
    BarofitConnectionError,
    BarofitNotFoundError,
    BarofitResponseError,
)

from app.services.backend_coaching.card_validation import (
    validate_backend_cards,
)

from services.mcp.authenticated_client import (
    open_authenticated_mcp,
)


AGENT_TIMEOUT = 60

MAX_ANSWER_LENGTH = 8000

MOCK_NOTICE = (
    "현재 답변은 개발용 테스트 데이터를 기반으로 합니다."
)


ERROR_MESSAGES = {
    "unsupported_question":
        "현재는 핵심 운동 코칭 질문 3종을 지원합니다.",

    "authentication_failed":
        "로그인 정보를 다시 확인해 주세요.",

    "permission_denied":
        "요청한 운동 정보에 접근할 수 없습니다.",

    "backend_unavailable":
        "운동 데이터 서비스에 연결할 수 없습니다.",

    "resource_unavailable":
        "요청한 운동 정보를 확인할 수 없습니다.",

    "invalid_backend_response":
        "운동 데이터 응답을 확인할 수 없습니다.",

    "tool_execution_failed":
        "운동 코칭 요청을 처리하지 못했습니다.",

    "request_timeout":
        "운동 정보 조회 시간이 초과되었습니다.",

    "internal_error":
        "코칭 요청 처리 중 오류가 발생했습니다.",
}


def failure_result(code):

    return AgentResult(
        answer=ERROR_MESSAGES[code],
        success=False,
        mock_mode=True,
        error=code,
    )


def classify_exception(exc):

    # TaskGroup에서 발생한 중첩 예외 분류
    if isinstance(exc, ExceptionGroup):

        codes = {
            classify_exception(child)
            for child in exc.exceptions
        }

        if len(codes) == 1:
            return codes.pop()

        # 서로 다른 오류가 섞인 경우 안전하게 실패 처리
        return "internal_error"

    if isinstance(exc, BarofitPermissionError):
        return "permission_denied"

    if isinstance(
        exc,
        (AuthenticationError, BarofitAuthenticationError),
    ):
        return "authentication_failed"

    if isinstance(exc, BarofitNotFoundError):
        return "resource_unavailable"

    if isinstance(exc, BarofitConnectionError):
        return "backend_unavailable"

    if isinstance(exc, BarofitResponseError):
        return "invalid_backend_response"

    if isinstance(exc, ToolExecutionError):
        return "tool_execution_failed"

    if isinstance(exc, TimeoutError):
        return "request_timeout"

    return "internal_error"


def validate_answer(payload):

    if type(payload) is not dict:

        raise BarofitResponseError(
            "Invalid coaching result"
        )

    if payload.get("dataSource") != "backend_contract":

        raise BarofitResponseError(
            "Invalid coaching data source"
        )

    answer = payload.get("answer")

    if (
        type(answer) is not str
        or not answer.strip()
        or len(answer) > MAX_ANSWER_LENGTH
    ):

        raise BarofitResponseError(
            "Invalid coaching answer"
        )

    return answer.strip()


class AuthenticatedCoachingAgent:

    def __init__(
        self,
        backend_factory,
        *,
        response_generator=None,
    ):

        if not callable(backend_factory):
            raise TypeError("Backend factory required")

        self._backend_factory = backend_factory

        if (
            response_generator is not None
            and not isinstance(
                response_generator,
                CoachingResponseGenerator,
            )
        ):
            raise TypeError("Invalid response generator")

        self._response_generator = response_generator

    async def run(
        self,
        question,
        history=None,
    ):

        try:

            tool_name = resolve_coaching_tool(question)

            if tool_name is None:
                return failure_result(
                    "unsupported_question"
                )

            credentials = None
            lease = None

            if self._response_generator is not None:

                credentials = require_backend_credentials()
                lease = require_credential_lease()

            def verify_generation_context():

                if require_backend_credentials() is not credentials:
                    raise AuthenticationError(
                        "Generation credential mismatch"
                    )

                if require_credential_lease() is not lease:
                    raise AuthenticationError(
                        "Generation credential lease mismatch"
                    )

            async with asyncio.timeout(AGENT_TIMEOUT):

                # 요청 단위 Backend 및 MCP 리소스 생성
                async with self._backend_factory() as backend:

                    async with open_authenticated_mcp(
                        backend
                    ) as mcp:

                        payload = await mcp.execute(
                            tool_name,
                            {},
                        )

                        answer = validate_answer(payload)

                        cards = []

                        if tool_name == "get_tomorrow_coaching":

                            cards = validate_backend_cards(
                                payload.get(
                                    "recommended_routines",
                                    [],
                                )
                            )

                # Backend와 MCP 연결이 종료된 후 모델 실행
                if self._response_generator is not None:

                    verify_generation_context()

                    # 모델 실행 중 Backend 인증 정보 접근 차단
                    with bind_backend_credentials(None):

                        generated = await (
                            self._response_generator.generate(
                                tool_name,
                                payload,
                                answer,
                            )
                        )

                    # 모델 실행 이후 인증 상태 재검증
                    verify_generation_context()

                    answer = generated.answer

            from app.clients.live_backend_factory import (
                open_live_backend,
            )

            # 실제 Backend와 테스트 데이터 구분
            mock_mode = (
                self._backend_factory is not open_live_backend
            )

            final_answer = (
                f"{answer}\n\n{MOCK_NOTICE}"
                if mock_mode
                else answer
            )

            return AgentResult(
                answer=final_answer,
                tools_used=[tool_name],
                iterations=1,
                success=True,
                mock_mode=mock_mode,
                recommended_routines=cards,
            )

        except BarofitPermissionError as exc:

            logger.warning("Coaching failed: tool=%s code=permission_denied exc=%s(%s)", tool_name, type(exc).__name__, exc)
            return failure_result(
                "permission_denied"
            )

        except (
            AuthenticationError,
            BarofitAuthenticationError,
        ) as exc:

            logger.warning("Coaching failed: tool=%s code=authentication_failed exc=%s(%s)", tool_name, type(exc).__name__, exc)
            return failure_result(
                "authentication_failed"
            )

        except BarofitNotFoundError as exc:

            logger.warning("Coaching failed: tool=%s code=resource_unavailable exc=%s(%s)", tool_name, type(exc).__name__, exc)
            return failure_result(
                "resource_unavailable"
            )

        except BarofitConnectionError as exc:

            logger.warning("Coaching failed: tool=%s code=backend_unavailable exc=%s(%s)", tool_name, type(exc).__name__, exc)
            return failure_result(
                "backend_unavailable"
            )

        except BarofitResponseError as exc:

            logger.warning("Coaching failed: tool=%s code=invalid_backend_response exc=%s(%s)", tool_name, type(exc).__name__, exc)
            return failure_result(
                "invalid_backend_response"
            )

        except ToolExecutionError as exc:

            logger.warning("Coaching failed: tool=%s code=tool_execution_failed exc=%s(%s)", tool_name, type(exc).__name__, exc)
            return failure_result(
                "tool_execution_failed"
            )

        except TimeoutError as exc:

            logger.warning("Coaching failed: tool=%s code=request_timeout exc=%s(%s)", tool_name, type(exc).__name__, exc)
            return failure_result(
                "request_timeout"
            )

        except ExceptionGroup as exc:

            # MCP TaskGroup 종료 시 전달되는 중첩 예외 처리
            code = classify_exception(exc)
            children = ", ".join(f"{type(c).__name__}({c})" for c in exc.exceptions)
            logger.warning("Coaching failed: tool=%s code=%s group=[%s]", tool_name, code, children)
            return failure_result(code)

        except Exception as exc:

            # 내부 오류 원문을 사용자에게 반환하지 않음
            logger.warning("Coaching failed: tool=%s code=internal_error exc=%s(%s)", tool_name, type(exc).__name__, exc)
            return failure_result(
                "internal_error"
            )
