# Backend 개발 연동 가이드

## 사전 조건
팀 승인된 HTTPS Gateway Origin(경로 없음), JWKS 전체 URL, 유효한 테스트 계정 2개 및 운동 기록, Pose 배포 버전, 네트워크 접근 정책. 예시 환경 파일은 안전한 기본 비활성 상태이며 실제 연동에는 아래 값을 승인 후 로컬에서 설정한다. 키/토큰은 채팅·Git·문서에 저장하지 않는다.

```dotenv
APP_ENV=local
ENABLE_LIVE_BACKEND=true
USE_MOCK_API=false
USE_MOCK_LLM=true
USE_JWT_AUTH=true
USE_MCP_TOOLS=true
USE_PERSISTENT_SESSIONS=true
USE_USAGE_LIMITS=true
USE_IDEMPOTENCY=true
BAROFIT_API_BASE_URL=<승인된 HTTPS Origin>
LIVE_BACKEND_APPROVED_ORIGIN=<동일 Origin>
JWT_JWKS_URL=<승인된 HTTPS JWKS URL>
LIVE_BACKEND_JWKS_URL=<동일 JWKS URL>
JWT_ALLOW_LOCAL_HTTP=false
SESSION_DATABASE_PATH=data/live-dev/chat_history.db
```
설정 변경 후 프로세스 재시작 (설정 캐시). 실제 `.env`는 수동 설정하며 예시를 그대로 복사하여 활성화하지 않는다. Python 3.12, 단일 worker, loopback 실행 권장. `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1`.

## Backend 조회 허용 목록 (GET 전용)
| Endpoint enum | Path | Query | JSON 형식 | 인증 |
|---|---|---|---|---|
| USER_PROFILE | `/api/v1/users/me` | — | dict | Bearer |
| EXERCISE_CATALOG | `/api/v1/exercises` | — | list | 공개 |
| ROUTINE_RECOMMENDATIONS | `/api/v1/routine-templates/recommendations` | — | dict | Bearer |
| WORKOUT_HISTORY | `/api/v1/workout-sessions/history` | startDate, endDate | list | Bearer |
| WORKOUT_WEEKLY_PROGRESS | `/api/v1/workout-sessions/weekly-progress` | weekStart | dict | Bearer |
| WEEKLY_PLAN | `/api/v1/workout-plans` | weekStart | dict | Bearer |
| WEEKLY_GOAL_PROGRESS | `/api/v1/workout-plans/weekly-progress` | weekStart | dict | Bearer |
| REPORT_RESULT | `/api/v1/reports/sessions/{sessionId}/result` | — | dict | Bearer |
| REPORT_SUMMARY | `/api/v1/reports/sessions/{sessionId}/summary` | — | dict | Bearer |
| REPORT_GENERATED | `/api/v1/reports/sessions/{sessionId}/generated` | — | dict | Bearer |
| REPORT_SETS | `/api/v1/reports/sessions/{sessionId}/sets` | — | list | Bearer |
| REPORT_RECENT_SCORES | `/api/v1/reports/recent-scores` | limit | dict | Bearer |
| REPORT_EXERCISE_SCORES | `/api/v1/reports/exercises/{exerciseId}/scores` | limit | list | Bearer |
| STATISTICS_WEEKLY | `/api/v1/statistics/weekly` | date | dict | Bearer |
| STATISTICS_DAILY | `/api/v1/statistics/daily` | startDate, endDate | list | Bearer |
| STATISTICS_SUMMARY | `/api/v1/statistics/summary` | startDate, endDate | dict | Bearer |

세션 경로는 canonical UUID, exerciseId는 소문자 카탈로그 코드, limit 1~20, weekStart 월요일. 기간 조회는 운동 기록 API 최대31일/기타 최대90일. 실제 호출 여부는 기능별 Facade 흐름에 따르며 목록 전체가 각 요청에 호출되는 것은 아니다. 응답 형식은 Coach가 기대하는 계약이며 실제 Gateway 응답은 미검증.

## 공동 검증 순서
1. 승인 전에는 외부 통신하지 않는 Startup 검증과 회귀 테스트 수행.
2. 개발 Gateway TLS, DNS, egress 및 JWKS 확인. 토큰 서명/issuer/audience/기간 검증.
3. 테스트 계정 A/B로 프로필·추천·기록·Report·Analytics 계약 확인. HTTP 상태 및 스키마 불일치만 비식별 기록.
4. REST/SSE 핵심 질문 3종, 카드와 저장 기록, 서로 다른 계정 격리, 만료 JWT·미지원 질문·멱등성·사용량 검증.
5. 실제 Pose engineVersion과 itemId/basis/unit 비교. 불일치 시 가이드 적용 금지.
6. 외부 모델 사용은 개인정보 처리·전송 승인 및 별도 코드 검토 후 활성화. 현재 플래그를 바꾸는 것만으로 활성화 불가.
