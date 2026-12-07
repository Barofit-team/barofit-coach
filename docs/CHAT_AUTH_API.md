# Barofit AI Coach Authentication API

## 1. 목적

AI Coach의 대화 기록, 주간 사용량 및
Idempotency 요청을 인증된 사용자별로 관리한다.

## 2. 현재 지원 환경

- Local development
- Mock Backend API
- Mock LLM
- SQLite persistent sessions
- Local JWT authentication testing

운영 환경의 실제 사용자 및 백엔드 데이터 연동은
STEP 30 이후 별도로 검증한다.

## 3. JWT 규격

| 항목 | 값 |
|---|---|
| Algorithm | RS256 |
| Issuer | barofit-identity |
| Audience | barofit-api |
| Subject | User UUID |
| Role | USER |
| Access Token TTL | 900 seconds |
| Clock skew | 30 seconds |
| Required claims | iss, aud, sub, iat, exp, jti, role |
| Key identifier | kid |

Role 제한 및 Clock skew는 AI Coach 정책이다.

Refresh Token은 Chat API 인증에 사용하지 않는다.

## 4. Authorization Header

Authorization: Bearer ACCESS_TOKEN

JWT는 URL Query Parameter, 요청 JSON,
MCP Tool Argument 및 LLM Prompt로 전달하지 않는다.

## 5. 환경 설정

USE_JWT_AUTH=false
JWT_JWKS_URL=
JWT_ALLOW_LOCAL_HTTP=false

JWT 인증 테스트 모드를 활성화하려면:

APP_ENV=local
USE_JWT_AUTH=true
USE_MOCK_API=true
USE_MOCK_LLM=true
USE_PERSISTENT_SESSIONS=true
USE_USAGE_LIMITS=true
USE_IDEMPOTENCY=true

별도의 SQLite 테스트 DB를 사용해야 한다.

기존 data/chat_history.db는 인증 테스트 DB로
사용하지 않는다.

## 6. 인증 적용 API

| Method | Endpoint |
|---|---|
| POST | /api/v1/chat |
| POST | /api/v1/chat/stream |
| POST | /api/v1/chat/sessions |
| GET | /api/v1/chat/sessions |
| GET | /api/v1/chat/sessions/{session_id} |
| DELETE | /api/v1/chat/sessions/{session_id} |
| GET | /api/v1/chat/usage |

## 7. 인증 오류

| HTTP Status | Meaning |
|---|---|
| 401 | Missing or invalid access token |
| 403 | Unsupported authentication mode |
| 404 | Session not found or inaccessible |
| 409 | Idempotency conflict or processing |
| 429 | Weekly usage limit exceeded |
| 503 | Authentication or storage unavailable |

대표 인증 오류 코드:

- AUTH_INVALID_TOKEN
- AUTH_SERVICE_UNAVAILABLE

인증 실패 시 Mock 사용자로 자동 전환하지 않는다.

## 8. 사용자 소유권

SQLite Schema Version 4를 사용한다.

- Session owner: user_id
- Usage owner: user_id
- Idempotency owner: user_id

기존 Mock 세션은 mock-user에 속한다.

인증 사용자는 다른 사용자의 세션을 조회,
수정 또는 삭제할 수 없다.

## 9. 주간 이용 제한

- 사용자별 주간 5회
- Asia/Seoul 기준 월요일 초기화
- REST 및 SSE 사용량 공유
- 완료된 요청만 사용량 확정
- 실패한 요청의 예약 반환
- 완료 응답 재생 시 중복 차감 방지

## 10. Idempotency

Idempotency-Key는 사용자별로 격리된다.

동일한 사용자와 요청 키, 요청 본문에 대해서는
완료 응답을 재사용한다.

서로 다른 사용자는 동일한 요청 키를 사용할 수 있다.

클라이언트는 재시도 시 기존 요청 키와
원래 요청 본문을 유지해야 한다.

## 11. SSE Authentication

POST 요청 헤더에 Bearer Access Token을 전달한다.

인증은 스트리밍 응답 시작 전에 수행한다.

스트리밍 도중 토큰이 만료되면 이후 백엔드 인증
헤더 생성은 차단한다.

실제 SSE 세션의 강제 종료 정책은 추가 검증 대상이다.

## 12. Credential Context

검증된 JWT는 BackendCredentials에서 관리한다.

- SecretStr 사용
- 요청별 Credential Context
- 사용자 소유권 확인
- 백엔드 헤더 생성 시 만료 검사
- 요청 종료 시 Credential Lease 폐기

Credential 객체를 장기 저장하거나
LLM 입력 및 Tool Argument에 포함하지 않는다.

## 13. MCP Authentication Boundary

현재 STDIO MCP는 Mock 전용이다.

JWT를 STDIO 환경 변수 또는 Tool Argument에
전달하지 않는다.

실제 Backend API 인증 전달은 STEP 30에서
신뢰된 목적지와 전송 구조를 검증한 후 연결한다.

## 14. 알려진 제한 사항

- 운영 JWKS URL 미확정
- 실제 백엔드 인증 통신 미검증
- Access Token 즉시 폐기 정책 미확정
- 프로세스 단위 JWKS Cache
- SQLite 단일 프로세스 중심 운영 구조
- 실제 SSE 네트워크 중단 검증 필요
- 이미 복사된 Credential 또는 HTTP Header는
  Lease 폐기만으로 삭제할 수 없음
- 자식 Task는 요청 수명 내에서 종료해야 함

## 15. Verification Status

STEP 29-H:

- Automated tests: 556 passed
- Existing database schema: Version 3
- Sensitive file permissions: 600
- Sensitive files not tracked by Git

STEP 29-I/J:

- Automated tests: 582 passed
- Credential lifecycle tests: PASSED
- Middleware cleanup tests: PASSED
- Authenticated Chat API security tests: PASSED
- Existing database preservation: PASSED
- Local source validation: PASSED
- Production integration: Not yet validated
