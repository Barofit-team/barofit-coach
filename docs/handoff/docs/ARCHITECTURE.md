# 아키텍처

```mermaid
flowchart TD
  FE[Frontend] --> API[FastAPI REST / SSE]
  API --> AUTH[JWT / ownership / request context]
  AUTH --> ROUTER[Question allowlist]
  ROUTER --> AGENT[Authenticated Coaching Agent]
  AGENT --> MCP[Request scoped MCP client / server]
  MCP --> FACADE[BackendToolExecutor / Facade]
  FACADE --> ADAPTER[Identity Routine Workout Report Analytics adapters]
  ADAPTER --> HTTP[SecureBackendClient]
  HTTP --> GW[Approved Gateway]
  AGENT --> RULE[Deterministic coaching / correction registry]
  RULE -. optional DI; disabled in live .-> LLM[Projection / Gemini / validated advice refs]
  RULE --> API
  API --> DB[SQLite sessions / usage / idempotency]
```

- Authenticated MCP는 SDK Client와 서버를 요청마다 같은 프로세스에 구성한다. 별도 외부 MCP 포트가 필수는 아니다.
- Backend Adapter는 응답 스키마·날짜·식별자 검증 후 필요한 정보만 전달한다. 운동 기록과 예정 계획을 분리하고 없는 점수는 0으로 대체하지 않는다.
- 자세 분석: 최근 30일 중 최대 3개 수행 세션, 서로 다른 세션에서 반복 경고가 확인된 항목, 운동/항목/엔진/집계 기준/단위 정확 일치 Registry, 최대 2개 교정 가이드. 시간과 횟수 합산 금지.
- 모델 경로: 정규화 Projection → 조언 카탈로그 → 제한된 참조값 선택 → 출력 검증/필수 조언 정책 → 기존 답변에 추가. 원본 답변 재작성이나 임의 Tool 실행을 허용하지 않는 인증 Generator 구조. 장애 시 기준 답변 유지. 기본 DI는 None이며 실제 데이터에 대한 모델 호출은 현재 금지.
- 대화 저장은 성공한 요청 기준. SQLite transaction으로 메시지/카드/사용량/멱등성 처리. 단일 프로세스 DB lock을 사용하므로 다중 worker/replica 구성은 별도 설계 필요.
