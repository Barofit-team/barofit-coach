# Barofit AI Coach - Error and Retry Policy

## 1. Overview

The service distinguishes application errors,
external provider errors, storage failures, and
partial streaming failures.

## 2. REST Compatibility

Successful REST responses retain the existing
ChatResponse schema.

Agent execution failures may return HTTP 200
with success=false and an error code.

Request validation, idempotency conflicts,
quota restrictions and selected storage errors
use HTTP error responses.

HTTP status mappings in error_policy.py do not
imply that every Agent failure uses that HTTP status.

## 3. Error Detail

Structured error example:

{
  "code": "provider_timeout",
  "message": "응답 시간이 초과됐어요.",
  "retryable": true
}

Some legacy HTTP errors still use a string detail.

## 4. Error Codes

| Code | Recommended client action |
|---|---|
| invalid_idempotency_key | Correct the key |
| idempotency_conflict | Use a new key for a new logical request |
| request_in_progress | Retry the same request later |
| session_not_found | Check the session |
| weekly_usage_limit_exceeded | Wait for quota availability |
| provider_invalid_request | Do not automatically retry |
| provider_auth_failed | Check provider configuration |
| provider_rate_limited | Retry later if appropriate |
| provider_unavailable | Retry with bounded attempts |
| provider_timeout | Retry the same logical request |
| provider_connection_failed | Retry with bounded attempts |
| provider_invalid_response | Do not automatically retry |
| mcp_connection_failed | Retry later if appropriate |
| mcp_tool_failed | Inspect tool failure |
| partial_stream_failed | Replace partial text and retry |
| storage_unavailable | Retry the same logical request |
| internal_error | Inspect service state |

Legacy REST error codes may still be returned.

## 5. Automatic Gemini Retry

Maximum application-level attempts: 3.

Includes the initial attempt and up to two retries.

Default non-streaming total call budget: 30 seconds.

Default non-streaming attempt budget: up to 10 seconds.

Actual values depend on llm_timeout configuration.

The total call budget does not represent a guaranteed
end-to-end HTTP request deadline.

Retry delay uses exponential backoff and jitter.

Base delays: 1 second and 2 seconds.

Maximum configured delay: 4 seconds.

Jitter: up to 0.25 seconds.

## 6. Automatic Retry Eligibility

Eligible failures:

- Transient provider server errors.
- Selected network connection failures.
- Timeout within the available call budget.

Not automatically retried:

- Invalid requests.
- Authentication errors.
- Provider HTTP 429.
- Response validation failures.
- User cancellation.

## 7. SDK Retry Configuration

Gemini SDK retry options are configured with attempts=1
to limit duplicate SDK-level retry behavior.

Actual transport request counts are not guaranteed.

The existing OpenAI client retry policy is unchanged.

## 8. SSE Retry Policy

Automatic regeneration is allowed only before
the first generated text chunk is emitted.

After any generated text has been emitted, the
service does not automatically regenerate the answer.

Subsequent failure is classified as a partial
stream failure where applicable.

The current streaming attempt uses the remaining
stream timeout budget.

## 9. SSE Error Event

event: error

data: {"code":"partial_stream_failed","message":"답변 전송이 중단됐어요. 기존 요청으로 다시 시도해 주세요.","retryable":true}

After HTTP streaming begins, errors are reported
through SSE events instead of changing the HTTP status.

Some legacy route-level error branches may not
include every structured error field.

## 10. MCP Error Handling

The current implementation distinguishes selected
MCP connection, timeout, tool, and response errors.

Automatic MCP reconnection is not enabled.

Complete propagation of typed MCP errors through
the REST Orchestrator remains pending.

## 11. Usage Protection

Successful response: one committed usage.

Failed response before persistence: reservation released.

Partial streaming response before persistence:
reservation released.

Connection loss after a successful commit:
committed usage remains.

The client must reuse the original Idempotency-Key
and request body to recover a completed response.

## 12. Cancellation and Process Recovery

Cancellation should propagate through asynchronous
operations without automatic retry.

Pending usage and request states are recovered
at server startup under the existing file lock.

Actual network and process termination tests are
performed separately from unit tests.

## 13. Security

Raw provider errors are not intentionally returned
to the client through the new error policy.

Provider API keys and local database files must
not be committed to Git.

## 14. Verification Status

Automated regression tests: 372 passed
as reported at STEP 28-H.

Manual fault integration: 11 scenarios passed.

Real Gemini REST and SSE smoke test: PASSED.

## 15. Remaining Limitations

- Unified end-to-end HTTP timeout is pending.
- HTTP 429 Retry-After processing is not implemented.
- MCP automatic reconnect is not implemented.
- SDK-level transport attempts may differ from app attempts.
- Provider-side exactly-once execution is not guaranteed.
- Some legacy REST and SSE error formats remain.
- Distributed recovery and JWT authorization are pending.

See CHAT_IDEMPOTENCY_API.md for request replay.
