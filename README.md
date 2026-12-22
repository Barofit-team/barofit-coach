# barofit-coach

**barofit** AI 코칭 서비스(앱 내 코치 "로피")입니다. 사용자의 운동 질문을 받아, 바로핏 백엔드 데이터(프로필·루틴·운동 기록·
자세 리포트·통계)를 MCP 도구로 조회한 뒤 개인화된 코칭 답변과 루틴 카드를 돌려주는 FastAPI 서비스입니다.

## 기술 스택

- Python 3.12, FastAPI, Uvicorn, Pydantic Settings
- MCP Python SDK(`mcp` 2.3.0, STDIO) — 읽기 전용 코칭 도구 서버
- LLM: OpenAI(`openai`) 또는 Google Gemini(`google-genai`) 선택, 기본은 Mock LLM
- 저장소: SQLite(기본) 또는 PostgreSQL(`psycopg`, `DATABASE_URL`/`DB_HOST` 설정 시)
- 인증: identity의 JWKS로 JWT 검증(`PyJWT`)
- 스트리밍: SSE(`sse-starlette`)
- 테스트: pytest, pytest-asyncio

## 구조 개요

```
Frontend ──▶ FastAPI (REST / SSE)  app/api/
              │  JWT 검증 · 소유권 · 요청별 자격 증명 정리
              ▼
         Coaching Agent  app/agent/
              │  질문 허용 목록 라우팅 → MCP 도구 호출
              ▼
         MCP 서버/클라이언트  services/mcp/
              ▼
         Backend 어댑터  app/clients/adapters/   (identity · routine · workout · report · analytics)
              │  응답 스키마·날짜·식별자 검증 후 필요한 값만 전달
              ▼
         바로핏 백엔드 API (게이트웨이 경유)

  코칭 규칙·자세 교정 레지스트리  app/services/backend_coaching/
  세션·사용량·멱등성 저장        app/repositories/
```

상세 설계는 [docs/handoff/docs/ARCHITECTURE.md](docs/handoff/docs/ARCHITECTURE.md),
보안은 [docs/CHAT_SECURITY_ARCHITECTURE.md](docs/CHAT_SECURITY_ARCHITECTURE.md)를 참고하세요.

## API

| 메서드 · 경로 | 설명 |
|---|---|
| `GET /` | 서비스 정보 |
| `GET /health` | 헬스체크(서비스명, 버전, 환경, mock 모드 여부) |
| `POST /api/v1/chat` | 코칭 질문 → 답변(+ 루틴 카드) |
| `POST /api/v1/chat/stream` | 같은 요청을 SSE로 스트리밍 응답 |
| `POST /api/v1/chat/sessions` | 대화 세션 생성 |
| `GET /api/v1/chat/sessions` | 세션 목록 |
| `GET /api/v1/chat/sessions/{session_id}` | 세션 대화 이력 |
| `DELETE /api/v1/chat/sessions/{session_id}` | 세션 삭제 |
| `GET /api/v1/chat/usage` | 주간 채팅 사용량 |
| `GET /docs` | Swagger UI(FastAPI 기본) |

`/api/v1/chat/*`은 `require_local_mock` 가드를 거칩니다. `APP_ENV=local`이면서 `USE_MOCK_API=true`이거나,
`ENABLE_LIVE_BACKEND=true`로 실제 백엔드 연결이 승인된 경우에만 열리고, 그 외에는 403을 돌려줍니다.

API 상세: [인증](docs/CHAT_AUTH_API.md) · [에러](docs/CHAT_ERROR_API.md) · [이력](docs/CHAT_HISTORY_API.md) ·
[멱등성](docs/CHAT_IDEMPOTENCY_API.md) · [루틴 카드](docs/CHAT_ROUTINE_CARD_API.md) ·
[스트리밍](docs/CHAT_STREAMING_API.md) · [사용량](docs/CHAT_USAGE_API.md)

## MCP 도구

`services/mcp/`에 읽기 전용 도구 9개가 있습니다(데이터 변경 없음, DB 직접 접근 없음).

| 도구 | 내용 |
|---|---|
| `get_user_profile` | 사용자 프로필 |
| `get_exercise_catalog` | 운동 카탈로그 |
| `get_workout_history` | 운동 기록 |
| `get_weekly_progress` | 주간 진행률 |
| `get_recommended_routines` | 추천 루틴 |
| `get_weekly_plan` | 주간 운동 계획 |
| `get_tomorrow_coaching` | 내일 운동 코칭 |
| `get_posture_coaching` | 자세 교정 코칭 |
| `get_weekly_coaching` | 주간 코칭 |

- `services/mcp/server.py` — Mock 데이터용 로컬 서버(`python -m services.mcp.server`)
- `services/mcp/authenticated_server.py` — 요청마다 같은 프로세스 안에서 구성되는 인증 서버

백엔드 어댑터가 호출하는 API는 `app/clients/backend_endpoints.py`에 허용 목록으로 고정되어 있습니다
(`/api/v1/users/me`, `/api/v1/exercises`, `/api/v1/routine-templates/recommendations`,
`/api/v1/workout-sessions/*`, `/api/v1/workout-plans/*`, `/api/v1/reports/*`, `/api/v1/statistics/*`).

더 보기: [MCP_SERVER.md](docs/MCP_SERVER.md) · [MCP_AGENT_INTEGRATION.md](docs/MCP_AGENT_INTEGRATION.md) ·
[ONBOARDING_PERSONALIZATION.md](docs/ONBOARDING_PERSONALIZATION.md)

## 환경 변수

`.env.example`과 `app/config.py` 기준 주요 항목입니다.

| 변수 | 기본값 | 설명 |
|---|---|---|
| `APP_ENV` | `local` | 실행 환경 |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | 바인드 주소 |
| `BAROFIT_API_BASE_URL` | `http://127.0.0.1:8080` | 바로핏 백엔드(게이트웨이) 주소 |
| `USE_MOCK_API` | `true` | 백엔드 대신 Mock 데이터 사용 |
| `ENABLE_LIVE_BACKEND` | `false` | 실제 백엔드 연결 승인 |
| `LIVE_BACKEND_APPROVED_ORIGIN` / `LIVE_BACKEND_JWKS_URL` | — | 실제 연결 시 허용 origin / JWKS 주소 |
| `LLM_PROVIDER` | `openai` | `openai` 또는 `gemini` |
| `LLM_MODEL` | `gpt-4.1-mini` | 모델 이름 |
| `USE_MOCK_LLM` | `true` | Mock LLM 사용 |
| `OPENAI_API_KEY` / `GEMINI_API_KEY` | — | LLM API 키 |
| `USE_MCP_TOOLS` | `false` | MCP 도구 기반 에이전트 사용 |
| `USE_PERSISTENT_SESSIONS` | `false` | 대화 세션 영구 저장 |
| `SESSION_DATABASE_PATH` | `data/chat_history.db` | SQLite 경로 |
| `DATABASE_URL` 또는 `DB_HOST`·`DB_PORT`·`DB_NAME`·`DB_USERNAME`·`DB_PASSWORD`·`DB_SSLMODE` | — | 설정 시 SQLite 대신 PostgreSQL 사용(`sslmode` 기본 `require`) |
| `USE_USAGE_LIMITS` | `false` | 주간 채팅 사용량 제한 |
| `USE_IDEMPOTENCY` | `false` | 요청 멱등성 처리 |
| `USE_JWT_AUTH` | `false` | JWT 인증 사용 |
| `JWT_JWKS_URL` / `JWT_ALLOW_LOCAL_HTTP` | — / `false` | identity JWKS 주소 / 로컬 HTTP JWKS 허용 |

## 로컬 실행

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # 기본값은 Mock API + Mock LLM
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`http://127.0.0.1:8000/docs`에서 API를 확인할 수 있습니다.

## 테스트

```bash
python -m pytest tests/unit
python -m pytest tests/integration
```

`tests/manual/`은 장애 주입 등 수동 점검용이고, `scripts/`에는 Gemini 코칭 품질 점검 스크립트가 있습니다.

## 빌드·배포 (CI/CD)

```bash
docker build --platform linux/amd64 -t barofit-coach .
```

이미지는 `python:3.12-slim` 기반이며 UID 1000 `appuser`로 `uvicorn --workers 1`(포트 8000)을 실행합니다.
SQLite 세션·사용량·멱등성 저장소가 단일 프로세스 잠금을 쓰기 때문에 worker는 1개입니다.

`.github/workflows/ecr-publish.yml`:

1. `dev`·`main` 대상 PR/push에서 Docker 이미지 빌드
2. `main` push일 때만 AWS OIDC로 인증해 ECR `barofit-coach:<커밋 SHA 7자리>`로 푸시
3. [barofit-infra](https://github.com/Barofit-team/barofit-infra) `main`의 `infra/values-ecr-prod.yaml`에서
   `coach.image.tag`를 새 태그로 바꿔 커밋 → ArgoCD가 EKS에 반영

Helm 차트는 barofit-infra의 `infra/charts/coach`에 있습니다.

## 디렉터리 구조

```
barofit-coach/
├─ app/
│  ├─ main.py           FastAPI 앱(health, chat 라우터, 자격 증명 정리 미들웨어)
│  ├─ config.py         환경 변수 설정
│  ├─ api/              chat / health 라우터, 인증·멱등성·사용량 의존성
│  ├─ agent/            코칭 에이전트, MCP 실행기, 스트리밍, OpenAI·Gemini·Mock LLM 클라이언트
│  ├─ clients/          백엔드 HTTP 클라이언트, 엔드포인트 허용 목록, 서비스별 어댑터·정규화
│  ├─ services/         코칭 정책, 자세 교정 레지스트리, 사용량·멱등성 서비스
│  ├─ repositories/     SQLite / PostgreSQL 저장소, 마이그레이션
│  ├─ schemas/          요청·응답 및 백엔드 응답 스키마
│  └─ security/         JWT·JWKS 검증, principal, 자격 증명 컨텍스트
├─ services/mcp/        MCP 서버·클라이언트, 도구(profile / routine / workout / coaching)
├─ tests/               unit / integration / manual, fixtures
├─ scripts/             Gemini 코칭·자세 교정 평가 스크립트
├─ docs/                API·보안·MCP 문서, handoff 문서
├─ .github/workflows/ecr-publish.yml
├─ Dockerfile
├─ requirements.txt
└─ .env.example
```

## 관련 레포

- [barofit-identity](https://github.com/Barofit-team/barofit-identity) — JWT 발급, JWKS
- [barofit-routine](https://github.com/Barofit-team/barofit-routine) · [barofit-workout](https://github.com/Barofit-team/barofit-workout) · [barofit-report](https://github.com/Barofit-team/barofit-report) · [barofit-analytics](https://github.com/Barofit-team/barofit-analytics) — 코칭에 쓰는 데이터 출처
- [barofit-infra](https://github.com/Barofit-team/barofit-infra) — Helm 차트, ArgoCD 배포
- [frontend](https://github.com/Barofit-team/frontend) — 앱 클라이언트
