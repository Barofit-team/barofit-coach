# 검증 결과 및 재현 방법

## 확인된 결과와 범위
| 검증 | 결과 | 증거 수준 |
|---|---|---|
| 로컬 회귀 | 1,904 passed | 사용자 보고, L-1 변경 이전 |
| 직전 실패 로그 | 1 failed / 1,903 passed, 35.64s | 사용자 제공 로그; 이후 수정 통과 보고 |
| K6E10 실제 Gemini | 9/9, 평균 Generator 0.703초, 전체 8,731토큰 | 이전 합성 데이터 평가 보고; 최신 정책 변경 이전 |
| K6D 실제 Gemini | 12/12, 평균 0.768초 | 이전 합성 데이터 평가 보고 |
| 최종 Export | 255개 파일 | 직접 정적 확인 |
| L-1 이후 Startup/회귀 | 미확인 | 별도 실행 로그 필요 |
| 실제 Gateway·Live E2E·배포 | 미검증 | 공동 검증 필요 |

테스트 개수 1,954 예상과 실제 1,904 차이 50개는 미해결. 개수만 맞추지 말고 수집 목록과 이전 결과를 비교할 것. 100% 통과는 테스트 범위 내 결과이며 실제 코칭 정확도나 운영 SLA를 뜻하지 않는다.

## 재현
```bash
APP_ENV=local USE_JWT_AUTH=false USE_MOCK_API=true USE_MOCK_LLM=true \
USE_MCP_TOOLS=false USE_PERSISTENT_SESSIONS=false USE_USAGE_LIMITS=false \
USE_IDEMPOTENCY=false ENABLE_LIVE_BACKEND=false \
python -m pytest tests/unit tests/integration -q -W default
```
동일 환경에서 `python -m pytest tests/unit tests/integration --collect-only -q`로 수집 목록 확인. 같은 환경으로 `python -m scripts.gemini_personalized_eval`, `python -m scripts.gemini_posture_correction_eval` 실행 시 기본 Preflight, 외부 API 호출 없음. `--live`는 합성 데이터 전용이며 비용 발생 가능. 실제 데이터로 실행 금지.

첨부 Export는 실행 가능한 전체 저장소가 아니다(파일명 필터로 credentials.py 등 제외). 따라서 여기서 테스트를 재실행하지 않았다. 기존 평가 파일의 EOFcat 문자열은 최신 Export에서 발견되지 않았다.
