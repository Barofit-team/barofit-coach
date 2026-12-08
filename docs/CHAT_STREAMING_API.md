# Barofit AI Coach - Streaming API

## 1. Overview

바로핏 AI 코치는 Gemini와 MCP를 활용하여
운동 데이터를 조회하고 맞춤형 운동 답변을 제공한다.

SSE Streaming API는 Gemini에서 생성되는
답변을 실시간으로 프론트엔드에 전달한다.

기존 REST Chat API도 계속 지원한다.

## 2. API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| POST | /api/v1/chat | 일반 챗봇 응답 |
| POST | /api/v1/chat/stream | 실시간 스트리밍 응답 |
| POST | /api/v1/chat/sessions | 대화 세션 생성 |
| GET | /api/v1/chat/sessions/{session_id} | 대화 기록 조회 |
| DELETE | /api/v1/chat/sessions/{session_id} | 대화 세션 삭제 |

## 3. Streaming Request

POST /api/v1/chat/stream

Headers:

- Content-Type: application/json
- Accept: text/event-stream

Request body:

{
  "message": "내일 운동 루틴 추천해줘",
  "session_id": null
}

session_id가 null이면 새로운 세션을 생성한다.
기존 session_id를 사용하면 해당 대화 세션을 유지한다.

## 4. Supported Streaming Questions

현재 스트리밍에서 지원하는 핵심 질문:

1. 내일 운동 루틴 추천해줘
2. 내가 어려워하는 운동 개선점 알려줘
3. 이번 주 운동 계획 어떻게 해볼까?

일반 자연어 질문과 자유로운 후속 질문은
기존 POST /api/v1/chat을 사용한다.

## 5. SSE Event Types

| Event | Description |
|---|---|
| start | 세션 ID 전달 |
| status | 데이터 조회 및 답변 생성 상태 |
| delta | 새롭게 생성된 답변 텍스트 |
| routine_cards | 구조화된 추천 루틴 카드 |
| done | 최종 ChatResponse |
| error | 스트리밍 처리 실패 |

## 6. Event Examples

### start

event: start
data: {"session_id":"UUID"}

### status

event: status
data: {"stage":"connecting","message":"운동 데이터에 연결하고 있어요."}

event: status
data: {"stage":"fetching_data","message":"운동 기록을 확인하고 있어요."}

event: status
data: {"stage":"generating","message":"맞춤 운동 답변을 작성하고 있어요."}

### delta

event: delta
data: {"text":"최근 운동 기록을 고려하면"}

event: delta
data: {"text":" 내일은 코어 운동을 추천해요."}

### routine_cards

event: routine_cards
data: {"recommended_routines":[...]}

### done

event: done
data: {"session_id":"UUID","answer":"최종 답변",...}

done 이벤트는 기존 ChatResponse 형식을 사용한다.

### error

event: error
data: {"code":"stream_failed","message":"답변을 생성하지 못했어요."}

## 7. Routine Card Schema

| Field | Type |
|---|---|
| routine_id | string |
| name | string |
| category | string |
| exercises | string[] |
| exercise_count | integer |
| estimated_minutes | integer or null |
| estimated_kcal | number or null |
| is_mock | boolean |

루틴 카드 정보는 LLM이 생성하지 않고
MCP Tool에서 반환된 데이터를 사용한다.

estimated_kcal가 null이면 칼로리 항목을 숨긴다.

is_mock이 true이면 실제 루틴 상세 화면으로
이동하지 않도록 처리한다.

## 8. Frontend Rendering Rules

1. start 이벤트에서 session_id를 저장한다.
2. status 이벤트에서 로딩 상태를 표시한다.
3. delta 이벤트의 text를 기존 답변에 추가한다.
4. routine_cards 이벤트에서 추천 카드를 표시한다.
5. done 이벤트에서 최종 답변을 확정한다.
6. done의 answer를 기존 텍스트에 중복 추가하지 않는다.
7. error 이벤트에서는 로딩을 종료하고 오류를 표시한다.
8. done 없이 연결이 종료되면 완료 여부가 불확실한
   요청으로 처리하고 대화 기록을 먼저 조회한다.
9. 다음 질문에 기존 session_id를 재사용한다.

일반적인 브라우저 EventSource는 POST 요청 본문을
지원하지 않으므로 POST 스트리밍을 지원하는
HTTP 클라이언트를 사용해야 한다.

모바일 환경의 실제 스트리밍 지원 여부는
프론트엔드 통합 과정에서 검증한다.

## 9. Error Handling

### HTTP Errors

| Status | Description |
|---|---|
| 403 | 지원하지 않는 실행 환경 또는 MCP 비활성화 |
| 404 | 존재하지 않거나 만료된 세션 |
| 422 | 잘못된 요청 데이터 |
| 503 | 세션 생성 한도 초과 |

### SSE Errors

| Code | Description |
|---|---|
| unsupported_environment | 지원하지 않는 실행 환경 |
| unsupported_stream_question | 지원하지 않는 스트리밍 질문 |
| stream_timeout | 응답 시간 초과 |
| stream_failed | 스트리밍 처리 실패 |
| session_not_found | 세션 만료 또는 조회 실패 |

HTTP 응답이 200이어도 SSE error 이벤트가
발생할 수 있으므로 이벤트를 별도로 확인한다.

## 10. Conversation History

GET /api/v1/chat/sessions/{session_id}

정상 완료된 스트리밍 답변은 기존 세션에 저장된다.

저장되는 정보:

- 사용자 질문
- AI 전체 답변
- 메시지 생성 시각
- response_type
- recommended_routines

기본 세션 모드는 메모리 기반이다.
USE_PERSISTENT_SESSIONS=true 설정 시
SQLite에 대화 및 추천 루틴 카드를 저장한다.

## 11. Local Execution

USE_MOCK_API=true USE_MOCK_LLM=false USE_MCP_TOOLS=true python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

## 12. Test Results

- Existing regression tests: 166 passed
- Streaming unit tests: 5 passed
- Streaming integration tests: 8 passed
- Total: 179 passed

실제 Gemini 스트리밍은 별도의 API 호출 및
curl -N 테스트로 확인한다.

## 13. Current Limitations

- 핵심 질문 3종에 대한 스트리밍 MVP이다.
- 범용 자연어 Function Calling 스트리밍은 미구현이다.
- 일반 질문은 기존 REST API를 이용한다.
- 운동 데이터는 Mock 데이터이다.
- 기본 세션 모드는 메모리이며 SQLite 영속성 모드를 선택할 수 있다.
- JWT 인증은 아직 적용하지 않았다.
- 주간 사용량 제한은 아직 적용하지 않았다.
- 자동 재시도 및 중복 요청 방지는 미구현이다.
- 스트리밍 재개 기능은 미구현이다.
- 운영 환경의 프록시 및 네트워크 검증이 필요하다.

## 14. Development Status

STEP 21: Gemini LLM Integration
STEP 22: Structured Routine Cards
STEP 23: MCP Server
STEP 24: MCP Client and Agent Integration
STEP 25: SSE Streaming MVP

## 15. Session Persistence

STEP 26 introduces optional SQLite persistence.

USE_PERSISTENT_SESSIONS=true
SESSION_DATABASE_PATH=data/chat_history.db

REST and SSE share the same session repository.

Conversation messages and routine cards are stored
in a single transaction.

Conversation listing and pagination are supported
in persistence mode.

See CHAT_HISTORY_API.md for details.

Latest automated regression tests: 229 passed.


## 16. STEP 27 Weekly Usage Integration

REST and SSE share the weekly usage quota.

Usage reservation is performed before streaming starts.

HTTP 429 is returned when quota is unavailable.

Successful conversation persistence and usage commitment
are processed in a single transaction.

Pending reservations are released when the response ends.

See CHAT_USAGE_API.md for details.

## STEP 28 - Retry and Replay

Clients may provide an Idempotency-Key header.

Completed responses can be reconstructed as SSE.

The client must discard partial text before retrying
or rendering a replayed response.

Automatic Gemini regeneration stops after the first
generated text chunk is emitted.

See CHAT_IDEMPOTENCY_API.md and CHAT_ERROR_API.md.
