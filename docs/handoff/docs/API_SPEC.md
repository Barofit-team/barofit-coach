# Frontend REST/SSE API 계약

기준: `app/api/chat.py`, `app/schemas/chat.py`, `routine.py`, `usage.py`, `error_policy.py`. 실제 Gateway를 통한 Coach 서비스 공개 주소는 미확정.

## Endpoint
| Method | Path | 계약 |
|---|---|---|
| GET | /health | status, service, version, environment, mock_mode; 외부 연결 readiness 아님 |
| POST | /api/v1/chat | ChatRequest → ChatResponse |
| POST | /api/v1/chat/stream | 동일 입력 → text/event-stream |
| POST | /api/v1/chat/sessions | 201, SessionResponse |
| GET | /api/v1/chat/sessions | total, limit, offset, items (영속성 필요; limit 1~100 기본20) |
| GET | /api/v1/chat/sessions/{session_id} | SessionResponse + messages; limit 1~200 기본100, offset 기본0 |
| DELETE | /api/v1/chat/sessions/{session_id} | 204, 처리 중이면 409 |
| GET | /api/v1/chat/usage | limit, used, reserved, remaining, week_start, starts_at, resets_at, mock_mode |

Chat 경로는 Live 모드에서 Bearer access token 필수. `Idempotency-Key`는 채팅 POST에서 선택적이며 16~128자 영숫자/하이픈/밑줄. 재시도는 동일 키·동일 본문 사용. 요청 본문과 session_id가 달라지면 충돌. 사용량은 KST 월요일 자정 기준 주 5회.

## 요청 예시
```json
{"message":"내일 운동 루틴 추천해줘","session_id":null}
```
message 1~2000자, 공백만 불가, session_id UUID 또는 null, 추가 필드 금지. 파일 첨부 계약 없음.

## 응답 예시 (합성 예시, 실제 결과 아님)
```json
{"session_id":"11111111-1111-4111-8111-111111111111","answer":"운동 기록을 확인했어요.","tools_used":["get_tomorrow_coaching"],"iterations":1,"success":true,"mock_mode":false,"mock_llm":true,"error":null,"response_type":"text","recommended_routines":[]}
```
`mock_mode=false`는 실제 Backend 모드 설정을 뜻하며 모델 호출 성공을 뜻하지 않는다. `mock_llm=true`는 외부 모델 사용 안 함. 카드가 있으면 `response_type=routine_recommendation`. 카드 필드: routine_id/name/category 문자열, exercises 문자열 배열, exercise_count 정수, estimated_minutes 정수 또는 null, estimated_kcal 숫자 또는 null, is_mock boolean. 칼로리는 추정치. 추천은 계획 저장이 아니다.

## SSE
POST fetch 스트림으로 파싱 (GET 전용 EventSource 방식 아님). `start`(session_id), `status`(stage/message), `delta`(text), 선택적 `routine_cards`(recommended_routines), `done`(ChatResponse), 실패 시 `error`(code/message/retryable 등). 인증 Agent는 완성된 답변을 64자 단위로 전송한다. 모델 토큰 실시간 생성과 다름. 네트워크 분할과 SSE 프레임 경계는 다르므로 빈 줄 기준 버퍼링. `done`을 성공 기준으로 사용, delta와 done.answer 중복 표시 금지. 재생 응답은 start.replayed=true 및 X-Idempotency-Replayed 헤더를 사용할 수 있다.

## 오류 처리
HTTP 401 인증 실패, 403 실행 환경/접근 제한, 404 세션 없음 또는 타인 세션, 409 멱등성 충돌/처리 중, 422 입력 검증, 429 주간 한도, 503 서비스/저장소 불가. REST Agent 실패는 HTTP 200 + success=false/error로 반환될 수 있고 SSE는 연결 후 error 이벤트로 전달된다. 따라서 HTTP 상태만으로 성공 판정 금지. `unsupported_question`은 등록되지 않은 질문. `/usage`의 mock_mode는 현재 True 고정(알려진 표기 문제). 일반 Mock 경로의 동작을 실제 인증 경로 계약과 혼동하지 말 것.
