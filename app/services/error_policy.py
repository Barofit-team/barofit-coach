from dataclasses import dataclass


@dataclass(frozen=True)
class ErrorPolicy:

    status_code: int
    message: str
    retryable: bool


ERROR_POLICIES = {
    "invalid_idempotency_key": ErrorPolicy(
        400,
        "유효하지 않은 요청 식별자입니다.",
        False,
    ),
    "idempotency_conflict": ErrorPolicy(
        409,
        "동일한 요청 키에 다른 요청 내용이 전달됐어요.",
        False,
    ),
    "request_in_progress": ErrorPolicy(
        409,
        "이전 요청을 처리하고 있어요.",
        True,
    ),
    "session_not_found": ErrorPolicy(
        404,
        "대화 세션을 찾을 수 없어요.",
        False,
    ),
    "weekly_usage_limit_exceeded": ErrorPolicy(
        429,
        "이번 주 무료 이용 횟수를 모두 사용했어요.",
        False,
    ),
    "unsupported_stream_question": ErrorPolicy(
        422,
        "현재 지원하지 않는 스트리밍 질문이에요.",
        False,
    ),
    "provider_unavailable": ErrorPolicy(
        503,
        "코칭 서비스에 일시적인 문제가 발생했어요.",
        True,
    ),
    "storage_unavailable": ErrorPolicy(
        503,
        "대화 저장소에 일시적인 문제가 발생했어요.",
        True,
    ),
    "provider_timeout": ErrorPolicy(
        504,
        "응답 시간이 초과됐어요.",
        True,
    ),
    "internal_error": ErrorPolicy(
        500,
        "요청을 정상적으로 처리하지 못했어요.",
        False,
    ),
}


def get_error_policy(code: str) -> ErrorPolicy:

    return ERROR_POLICIES.get(
        code,
        ERROR_POLICIES["internal_error"],
    )


def build_error_detail(code: str) -> dict:

    # 등록되지 않은 내부 오류는 외부에 노출하지 않음
    safe_code = (
        code
        if code in ERROR_POLICIES
        else "internal_error"
    )

    policy = get_error_policy(safe_code)

    return {
        "code": safe_code,
        "message": policy.message,
        "retryable": policy.retryable,
    }


class ChatRequestError(Exception):

    def __init__(self, code: str):

        self.detail = build_error_detail(code)

        self.status_code = get_error_policy(
            self.detail["code"]
        ).status_code

        super().__init__(
            self.detail["message"]
        )


# STEP 28-G: External provider errors
ERROR_POLICIES.update({
    "provider_invalid_request": ErrorPolicy(
        502,
        "AI 서비스 요청을 처리할 수 없어요.",
        False,
    ),
    "provider_auth_failed": ErrorPolicy(
        503,
        "AI 서비스 설정을 확인해야 해요.",
        False,
    ),
    "provider_rate_limited": ErrorPolicy(
        503,
        "AI 서비스 요청이 많아요. 잠시 후 다시 시도해 주세요.",
        True,
    ),
    "provider_connection_failed": ErrorPolicy(
        503,
        "AI 서비스에 연결하지 못했어요.",
        True,
    ),
    "provider_invalid_response": ErrorPolicy(
        502,
        "AI 응답 형식이 올바르지 않아요.",
        False,
    ),
    "mcp_connection_failed": ErrorPolicy(
        503,
        "운동 데이터 서비스에 연결하지 못했어요.",
        True,
    ),
    "mcp_tool_failed": ErrorPolicy(
        502,
        "운동 데이터 조회에 실패했어요.",
        False,
    ),
    "partial_stream_failed": ErrorPolicy(
        502,
        "답변 전송이 중단됐어요. 기존 요청으로 다시 시도해 주세요.",
        True,
    ),
    "unsupported_environment": ErrorPolicy(
        403,
        "현재 사용할 수 없는 환경이에요.",
        False,
    ),
    "session_capacity": ErrorPolicy(
        503,
        "현재 요청이 많아요. 다시 시도해 주세요.",
        True,
    ),
    "stream_timeout": ErrorPolicy(
        504,
        "응답 시간이 초과됐어요.",
        True,
    ),
    "stream_failed": ErrorPolicy(
        502,
        "답변을 생성하지 못했어요.",
        True,
    ),
    "llm_error": ErrorPolicy(
        502,
        "AI 답변 생성에 실패했어요.",
        False,
    ),
})


# STEP 28-G: External provider errors
ERROR_POLICIES.update({
    "provider_invalid_request": ErrorPolicy(
        502,
        "AI 서비스 요청을 처리할 수 없어요.",
        False,
    ),
    "provider_auth_failed": ErrorPolicy(
        503,
        "AI 서비스 설정을 확인해야 해요.",
        False,
    ),
    "provider_rate_limited": ErrorPolicy(
        503,
        "AI 서비스 요청이 많아요. 잠시 후 다시 시도해 주세요.",
        True,
    ),
    "provider_connection_failed": ErrorPolicy(
        503,
        "AI 서비스에 연결하지 못했어요.",
        True,
    ),
    "provider_invalid_response": ErrorPolicy(
        502,
        "AI 응답 형식이 올바르지 않아요.",
        False,
    ),
    "mcp_connection_failed": ErrorPolicy(
        503,
        "운동 데이터 서비스에 연결하지 못했어요.",
        True,
    ),
    "mcp_tool_failed": ErrorPolicy(
        502,
        "운동 데이터 조회에 실패했어요.",
        False,
    ),
    "partial_stream_failed": ErrorPolicy(
        502,
        "답변 전송이 중단됐어요. 기존 요청으로 다시 시도해 주세요.",
        True,
    ),
    "unsupported_environment": ErrorPolicy(
        403,
        "현재 사용할 수 없는 환경이에요.",
        False,
    ),
    "session_capacity": ErrorPolicy(
        503,
        "현재 요청이 많아요. 다시 시도해 주세요.",
        True,
    ),
    "stream_timeout": ErrorPolicy(
        504,
        "응답 시간이 초과됐어요.",
        True,
    ),
    "stream_failed": ErrorPolicy(
        502,
        "답변을 생성하지 못했어요.",
        True,
    ),
    "llm_error": ErrorPolicy(
        502,
        "AI 답변 생성에 실패했어요.",
        False,
    ),
})


# STEP 30-I-7: Authenticated coaching errors
ERROR_POLICIES.update({
    "unsupported_question": ErrorPolicy(
        422,
        "현재 지원하지 않는 운동 코칭 질문이에요.",
        False,
    ),
    "authentication_failed": ErrorPolicy(
        401,
        "로그인 정보를 다시 확인해 주세요.",
        False,
    ),
    "permission_denied": ErrorPolicy(
        403,
        "요청한 운동 정보에 접근할 수 없어요.",
        False,
    ),
    "backend_unavailable": ErrorPolicy(
        503,
        "운동 데이터 서비스에 연결할 수 없어요.",
        True,
    ),
    "resource_unavailable": ErrorPolicy(
        404,
        "요청한 운동 정보를 확인할 수 없어요.",
        False,
    ),
    "invalid_backend_response": ErrorPolicy(
        502,
        "운동 데이터 응답을 확인할 수 없어요.",
        False,
    ),
    "tool_execution_failed": ErrorPolicy(
        502,
        "운동 코칭 요청을 처리하지 못했어요.",
        False,
    ),
    "request_timeout": ErrorPolicy(
        504,
        "운동 정보 조회 시간이 초과됐어요.",
        True,
    ),
})
