# Barofit AI Coach — 개발 실행 안내

FastAPI + Python 3.12 + MCP + Gemini 연동 기반 운동 코칭 서비스. 기존 README를 덮어쓰지 않도록 별도 파일로 제공한다.

```bash
conda activate barofit-coach
cd ~/Barofit-MCP/barofit-coach
python -m pip install -r requirements.txt
python -m pip check
```

로컬 Mock 실행(실제 모델/Backend 호출 없음):
```bash
APP_ENV=local USE_MOCK_API=true USE_MOCK_LLM=true \
ENABLE_LIVE_BACKEND=false USE_JWT_AUTH=false \
USE_MCP_TOOLS=true USE_PERSISTENT_SESSIONS=false \
USE_USAGE_LIMITS=false USE_IDEMPOTENCY=false \
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```
`GET /health`, `/docs` (OpenAPI) 확인. 이 기본 Mock 경로는 인증 Agent와 질문 제한 방식이 다르다. 실제 인증 코칭은 승인된 Live 설정으로만 실행한다. [연동 가이드](docs/BACKEND_INTEGRATION.md) 참고.

회귀 테스트 명령은 [TEST_REPORT](docs/TEST_REPORT.md). requirements는 Export 기준 고정 버전이며 새 OS/컨테이너 설치는 미검증. 현재 `APP_ENV=production`은 허용되지 않는다. Dockerfile/K8s 배포 파일은 Export에 없으므로 존재 여부와 동작을 확인하지 못했다.
