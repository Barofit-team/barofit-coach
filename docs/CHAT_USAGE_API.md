# Barofit AI Coach - Weekly Usage API

## 1. Overview

바로핏 AI 코치는 주간 무료 챗봇 이용 횟수를 관리한다.

REST Chat API와 SSE Streaming API는
동일한 주간 사용량을 공유한다.

사용량 기록은 SQLite에 저장되며
대화 생성 및 삭제와 독립적으로 관리한다.

## 2. Usage Policy

| Policy | Value |
|---|---|
| Weekly limit | 5 |
| Timezone | Asia/Seoul |
| Reset time | Monday 00:00 KST |
| Successful response | 1 usage |
| Failed response | No usage |
| Storage | SQLite |
| Current identity | mock-user |

별도의 Cron Job 없이 요청 시점의 KST 기준
week_start를 계산하여 주간 할당량을 구분한다.

주간 경계를 넘어 완료된 요청은
예약 당시의 주간 사용량으로 확정한다.

기존 대화 기록은 소급하여 차감하지 않는다.

## 3. Configuration

USE_PERSISTENT_SESSIONS=true
USE_USAGE_LIMITS=true
SESSION_DATABASE_PATH=data/chat_history.db

사용량 제한은 기본적으로 비활성화된다.

| Persistence | Usage Limits | Result |
|---|---|---|
| false | false | In-memory chat |
| true | false | Persistent chat |
| true | true | Persistent chat with quota |
| false | true | Invalid configuration |

현재 로컬 Mock 환경에서만 지원한다.

## 4. Architecture

Chat API
    -> Usage Service
    -> Usage Repository
    -> SQLite

Chat Storage
    -> Persistent Session Manager
    -> Session Repository
    -> SQLite

Usage Repository와 Session Repository는
동일한 SQLite 데이터베이스를 사용한다.

## 5. Database Migration

Schema Version: 2

기존 Version 1의 chat_sessions 및 chat_messages
테이블을 유지한다.

chat_usage_requests 테이블을 추가한다.

기존 세션과 메시지 데이터는 삭제하지 않는다.

## 6. Database Schema

Table: chat_usage_requests

| Field | Type | Description |
|---|---|---|
| request_id | TEXT | UUID, Primary Key |
| user_id | TEXT | User identifier |
| week_start | TEXT | KST Monday date |
| channel | TEXT | rest or sse |
| status | TEXT | reserved, committed, released |
| created_at | TEXT | Created time UTC |
| updated_at | TEXT | Updated time UTC |

Index:

idx_usage_user_week_status

사용량 테이블에는 대화 세션에 대한 외래키를
설정하지 않는다.

대화를 삭제해도 사용량 기록은 유지된다.

## 7. Usage Status API

GET /api/v1/chat/usage

Response example:

{
  "limit": 5,
  "used": 2,
  "reserved": 0,
  "remaining": 3,
  "week_start": "2026-11-30",
  "starts_at": "2026-11-30T00:00:00+09:00",
  "resets_at": "2026-12-07T00:00:00+09:00",
  "mock_mode": true
}

## 8. Response Fields

| Field | Description |
|---|---|
| limit | 주간 최대 이용 횟수 |
| used | 정상 완료된 요청 수 |
| reserved | 현재 처리 중인 예약 수 |
| remaining | 추가 요청 가능 횟수 |
| week_start | 해당 주 월요일 날짜 |
| starts_at | 해당 주 시작 시각 |
| resets_at | 다음 주 초기화 시각 |
| mock_mode | Mock 환경 여부 |

remaining = max(0, limit - used - reserved)

프론트엔드는 remaining 값을 기준으로
잔여 이용 횟수를 표시한다.

## 9. Reservation Lifecycle

reserved -> committed

reserved -> released

정상 답변은 committed 상태로 확정한다.

실패하거나 취소된 미확정 요청은 released 상태로
변경한다.

committed와 released는 최종 상태이다.

동일 예약의 중복 확정이나 해제는 추가 사용량을
발생시키지 않는다.

## 10. Atomic Transaction

사용자 메시지 저장, AI 답변 저장,
추천 루틴 카드 저장, 세션 정보 갱신 및
사용량 확정은 하나의 SQLite 트랜잭션에서 처리한다.

이미 확정되거나 해제된 예약으로 대화를
다시 저장하려고 하면 트랜잭션을 롤백한다.

## 11. REST Integration

POST /api/v1/chat

처리 순서:

1. 기존 세션 유효성 검사
2. 주간 사용량 예약
3. 필요 시 신규 세션 생성
4. AI Agent 실행
5. 정상 답변 및 사용량 원자적 저장
6. 응답 반환
7. 미확정 예약 정리

기존 ChatResponse 형식은 유지한다.

## 12. SSE Integration

POST /api/v1/chat/stream

HTTP 응답을 시작하기 전에 사용량을 예약한다.

사용량이 부족하면 스트리밍을 시작하지 않고
HTTP 429를 반환한다.

정상 답변 및 사용량 저장 이후 done 이벤트를
전송한다.

정상 완료, 실패 및 연결 중단 시 미확정 예약을
정리한다.

DB 저장 이후 연결이 종료된 경우에는 클라이언트가
done 이벤트를 받지 못해도 사용량이 확정될 수 있다.

## 13. Weekly Limit Exceeded

HTTP 429 Too Many Requests

Response example:

{
  "detail": {
    "code": "weekly_usage_limit_exceeded",
    "message": "이번 주 무료 이용 횟수를 모두 사용했어요.",
    "limit": 5,
    "used": 5,
    "reserved": 0,
    "remaining": 0,
    "week_start": "2026-11-30",
    "starts_at": "2026-11-30T00:00:00+09:00",
    "resets_at": "2026-12-07T00:00:00+09:00",
    "mock_mode": true
  }
}

사용량 예약에 실패한 요청은
Gemini 및 MCP Agent를 실행하지 않는다.

## 14. Failure Handling

정상 답변이 저장되지 않은 경우
미확정 사용량 예약을 해제한다.

예시:

- LLM 답변 생성 실패
- MCP 실행 실패
- 지원하지 않는 스트리밍 질문
- DB 트랜잭션 실패
- 저장 전 스트리밍 취소

이미 저장이 완료된 사용량은 반환하지 않는다.

예약 해제 자체가 실패하면 서버 시작 시
복구 대상으로 남을 수 있다.

## 15. Concurrent Requests

SQLite BEGIN IMMEDIATE 트랜잭션을 사용하여
사용량 조회 및 예약을 원자적으로 수행한다.

확정 사용량과 예약량의 합계를 기준으로
추가 요청을 제한한다.

REST 및 SSE 요청이 동시에 발생하더라도
동일한 주간 할당량을 사용한다.

## 16. Server Restart Recovery

서버 시작 시 이전 프로세스에서 남은
reserved 상태의 요청을 released로 변경한다.

committed 상태의 요청은 유지한다.

fcntl 파일 잠금을 사용하여 같은 DB를 사용하는
사용량 제한 활성 서버의 중복 실행을 제한한다.

현재 단일 프로세스 및 단일 Worker 기준이다.

## 17. Frontend Integration

1. 챗봇 화면 진입 시 GET /api/v1/chat/usage 호출
2. remaining 값으로 이용 가능 횟수 표시
3. REST 또는 SSE로 질문 전송
4. 답변 완료 또는 실패 이후 사용량 재조회
5. HTTP 429 수신 시 제한 안내 표시
6. resets_at을 KST 기준으로 표시
7. 새로운 대화 또는 삭제 후에도 사용량 유지

프론트엔드는 자체적으로 관리하는 카운터를
최종 사용량으로 사용하지 않는다.

사용량은 서버의 응답을 기준으로 판단한다.

## 18. Local Execution

USE_MOCK_API=true USE_MOCK_LLM=true USE_MCP_TOOLS=true USE_PERSISTENT_SESSIONS=true USE_USAGE_LIMITS=true python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1

## 19. Security and Limitations

- 현재 모든 요청은 고정 Mock 사용자 사용량을 공유한다.
- 실제 사용자별 사용량은 JWT 연동 이후 적용한다.
- 사용자 ID를 클라이언트 요청으로 전달받지 않는다.
- 로컬 SQLite DB는 Git에서 제외한다.
- SQLite 저장 데이터 암호화는 미구현이다.
- 사용량 및 대화 저장 기간 제한은 미구현이다.
- 요청별 HTTP Idempotency는 아직 지원하지 않는다.
- 실패 예약 정리 실패 시 재시작 전까지 예약이 남을 수 있다.
- 여러 Pod의 분산 잠금은 지원하지 않는다.
- 사용량 제한이 비활성화된 서버에는 동일 파일 잠금이 적용되지 않는다.
- 실제 네트워크 연결 중단은 별도 검증이 필요하다.
- macOS 및 Linux 환경을 대상으로 한다.
- 현재 운영 환경에 노출하지 않는다.

## 20. Automated Test Plan

| Test Group | Count |
|---|---|
| STEP 26 regression | 229 |
| Usage Repository and Migration | 21 |
| KST Policy and Usage Service | 10 |
| Usage API Integration | 20 |
| Expected total | 280 |

Automated regression tests: 280 passed

## 21. Development Status

STEP 27: Weekly Usage Management

Next:

STEP 28: Error Handling, Retry and Idempotency

## STEP 28 - Idempotency Integration

Completed requests can be replayed without an
additional usage charge.

Successful conversation persistence, usage commitment
and idempotency completion share a transaction.

Failed keyed requests use atomic reservation cleanup.

See CHAT_IDEMPOTENCY_API.md and CHAT_ERROR_API.md.
