# Barofit AI Coach - Conversation History API

## 1. Overview

바로핏 AI 코치는 SQLite 기반 대화 영속성과
전체 대화 목록 조회 기능을 지원한다.

REST Chat API 및 SSE Streaming API는
동일한 대화 저장소를 공유한다.

기존 메모리 기반 세션 관리도 계속 지원한다.

## 2. Architecture

REST / SSE API
    -> Chat Storage
    -> Session Manager Factory
    -> Persistent Session Manager
    -> Session Repository
    -> SQLite Database

영속성 비활성화 시 기존 In-memory Session Manager를 사용한다.

## 3. Configuration

USE_PERSISTENT_SESSIONS=false
SESSION_DATABASE_PATH=data/chat_history.db

영속성 활성화:

USE_PERSISTENT_SESSIONS=true

현재 영속성 기능은 로컬 Mock 환경으로 제한한다.

## 4. Database Schema

### chat_sessions

| Field | Type | Description |
|---|---|---|
| session_id | TEXT | UUID, Primary Key |
| title | TEXT | 대화 제목 |
| created_at | TEXT | 생성 시각 UTC |
| updated_at | TEXT | 최근 업데이트 시각 UTC |
| last_message | TEXT | 최근 답변 미리보기 |
| message_count | INTEGER | 전체 메시지 수 |

### chat_messages

| Field | Type | Description |
|---|---|---|
| message_id | INTEGER | Primary Key |
| session_id | TEXT | Foreign Key |
| sequence | INTEGER | 메시지 순서 |
| role | TEXT | user 또는 assistant |
| content | TEXT | 메시지 내용 |
| created_at | TEXT | 생성 시각 UTC |
| response_type | TEXT | text 또는 routine_recommendation |
| recommended_routines | TEXT | 추천 루틴 카드 JSON |

세션과 메시지는 1:N 관계이다.

ON DELETE CASCADE를 통해 세션 삭제 시
관련 메시지도 함께 삭제한다.

SQLite Schema Version: 1

## 5. API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| POST | /api/v1/chat | 일반 챗봇 |
| POST | /api/v1/chat/stream | 실시간 스트리밍 |
| POST | /api/v1/chat/sessions | 세션 생성 |
| GET | /api/v1/chat/sessions | 전체 대화 목록 |
| GET | /api/v1/chat/sessions/{session_id} | 대화 상세 |
| DELETE | /api/v1/chat/sessions/{session_id} | 대화 삭제 |

## 6. Conversation Listing

GET /api/v1/chat/sessions?limit=20&offset=0

Query parameters:

- limit: 1~100, default 20
- offset: 0 이상, default 0

Response example:

{
  "total": 1,
  "limit": 20,
  "offset": 0,
  "items": [
    {
      "session_id": "UUID",
      "title": "내일 운동 루틴 추천해줘",
      "created_at": "UTC timestamp",
      "updated_at": "UTC timestamp",
      "last_message": "코어 운동을 추천해요.",
      "message_count": 2
    }
  ]
}

최근 업데이트 순으로 정렬한다.
동일한 업데이트 시각은 session_id 내림차순으로 정렬한다.

전체 대화 목록은 영속성 모드에서만 제공한다.

현재 빈 세션도 목록에 포함된다.

## 7. Conversation Details

GET /api/v1/chat/sessions/{session_id}?limit=100&offset=0

Query parameters:

- limit: 1~200, default 100
- offset: 0 이상, default 0

message_count는 전체 저장된 메시지 수이다.
messages는 요청한 페이지의 메시지를 포함한다.

메시지는 오래된 순서부터 반환한다.

추천 루틴 카드 데이터는 기존 형식을 유지한다.

## 8. Conversation Title and Preview

대화 제목은 첫 번째 정상 완료된 사용자 질문을 기반으로 생성한다.

- Title: 최대 40자
- Last message: 최대 120자
- 별도 LLM 호출 없음

새로운 세션은 기본 제목을 사용한다.

첫 번째 정상 응답 저장 시 제목이 확정된다.

## 9. Conversation Deletion

DELETE /api/v1/chat/sessions/{session_id}

정상 삭제 시 HTTP 204를 반환한다.

관련 메시지도 함께 삭제한다.

존재하지 않는 세션은 HTTP 404를 반환한다.

요청 처리 중인 세션은 HTTP 409를 반환한다.

## 10. Transaction and Persistence

사용자 질문, AI 답변, 추천 루틴 카드를
하나의 SQLite 트랜잭션으로 저장한다.

정상적으로 완료된 답변만 저장한다.

저장 도중 오류가 발생하면 해당 트랜잭션을 롤백한다.

SSE의 done 이벤트 전송 전에 저장을 완료한다.

DB 저장 직후 연결이 종료되면 클라이언트가
done 이벤트를 수신하지 못해도 기록이 남을 수 있다.

## 11. LLM Conversation Context

전체 메시지는 SQLite에 저장한다.

기본 메모리 캐시에는 최근 메시지 20개를 유지한다.

LLM에는 최근 메시지 10개를 전달한다.

메모리 캐시 만료는 SQLite 기록을 삭제하지 않는다.

영속성 모드에서는 서버 재시작 후 동일한 UUID를
사용하여 기존 기록을 복원할 수 있다.

## 12. REST and SSE Integration

REST 및 SSE는 공통 save_chat_turn 함수를 사용한다.

동일한 session_id를 양쪽 API에서 재사용할 수 있다.

추천 루틴 카드는 답변과 함께 저장한다.

현재 스트리밍은 핵심 코칭 질문 3종을 지원한다.

일반 자연어 질문은 기존 REST API를 사용한다.

## 13. Error Handling

| HTTP Status | Description |
|---|---|
| 403 | 지원하지 않는 환경 또는 영속성 비활성화 |
| 404 | 존재하지 않는 세션 |
| 409 | 사용 중인 세션 삭제 요청 |
| 422 | 잘못된 요청 또는 페이지네이션 |
| 503 | 세션 처리 용량 초과 |

SSE 처리 중 오류는 error 이벤트로 전달할 수 있다.

스트리밍 연결 종료 시 done 이벤트 수신 여부를 확인한다.

완료 여부가 불확실하면 기존 대화 기록을 조회한다.

## 14. Frontend Integration

1. 전체 대화 목록을 조회한다.
2. title, last_message, updated_at을 표시한다.
3. 선택한 session_id로 대화 상세를 조회한다.
4. 필요한 경우 limit과 offset으로 추가 기록을 조회한다.
5. 새로운 질문에서 기존 session_id를 재사용한다.
6. 세션 삭제 후 대화 목록을 갱신한다.
7. UTC 시각을 사용자 현지 시간으로 변환한다.
8. 추천 루틴 카드의 null 값과 is_mock을 유지한다.

## 15. Local Execution

Mock LLM:

USE_MOCK_API=true USE_MOCK_LLM=true USE_MCP_TOOLS=true USE_PERSISTENT_SESSIONS=true python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

Gemini LLM:

USE_MOCK_API=true USE_MOCK_LLM=false USE_MCP_TOOLS=true USE_PERSISTENT_SESSIONS=true python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

SQLite database:

data/chat_history.db

## 16. Security

- SQLite DB 파일은 Git에서 제외한다.
- SQLite WAL, SHM, Journal 파일은 Git에서 제외한다.
- API Key가 포함된 .env는 Git에서 제외한다.
- DB 기본 파일 권한은 600이다.
- data 디렉터리 권한은 700을 사용한다.
- 현재 실제 사용자 데이터를 저장하지 않는다.
- 운영 환경에 직접 노출하지 않는다.

## 17. Test Results

| Test Group | Passed |
|---|---|
| Existing STEP 25 tests | 179 |
| SQLite Repository tests | 15 |
| Persistent Session Manager tests | 13 |
| Persistence API Integration tests | 22 |
| Total | 229 |

Automated regression tests: 229 passed

Manual verification:

- Server restart persistence: separate verification
- Gemini + MCP + SQLite: separate verification
- Streaming network interruption: separate verification

## 18. Current Limitations

- SQLite는 로컬 개발용 데이터베이스이다.
- SQLite 저장 데이터는 암호화되지 않는다.
- 단일 Python 프로세스 기준으로 동시성을 관리한다.
- 여러 Worker와 Pod 사이의 분산 잠금은 미지원이다.
- SQLite 동기 I/O를 사용한다.
- JWT 인증은 아직 적용하지 않았다.
- 사용자별 대화 소유권 검증은 아직 적용하지 않았다.
- 기존 메모리 세션은 자동으로 이전되지 않는다.
- 저장 기간 및 전체 저장 용량 제한은 미구현이다.
- Offset 페이지네이션은 동시 갱신 시 변동될 수 있다.
- 요청 Idempotency는 아직 지원하지 않는다.
- 주간 사용량 제한은 STEP 27에서 구현한다.
- 범용 자연어 스트리밍은 별도 확장 대상이다.
- 운영 DB는 팀 협의 이후 결정한다.

## 19. Development Status

STEP 21: Gemini LLM Integration
STEP 22: Structured Routine Cards
STEP 23: MCP Server
STEP 24: MCP Client and Agent Integration
STEP 25: SSE Streaming MVP
STEP 26: Conversation History and Persistence

Next:

STEP 27: Weekly Chat Usage Limit


## 20. STEP 27 Weekly Usage Integration

SQLite Schema Version 2 adds chat_usage_requests.

Conversation history and usage records are independent.

Creating or deleting a conversation does not reset quota.

Usage limits require persistence mode.

GET /api/v1/chat/usage

See CHAT_USAGE_API.md for the complete specification.

## STEP 28 - Schema Version 3

Schema Version 3 adds idempotency request storage.

Successful request replay does not duplicate history.

Deleting a session clears its cached replay response
without refunding usage.

See CHAT_IDEMPOTENCY_API.md.
