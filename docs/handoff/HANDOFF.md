# Barofit Coach — Backend 인수인계

기준: 2026-12-07 소스 Export / feature/mcp-coach / HEAD `e7f40934271c65494fef4e4e233ac9bc3bf1a3e5` (미커밋 변경 포함). 이 문서는 운영 승인서가 아닌 개발 연동 가이드다.

## 현황
- 핵심 코칭 3종, MCP Tool 9종, Backend GET 허용 목록 16종, 인증 REST/SSE, SQLite 대화 기록·사용량·멱등성 구현.
- 자세 교정 Registry 18종·60개 등록. 실제 배포 Pose 버전 및 전문가 검토는 별도.
- 사용자 보고 기준 1,904개 테스트 통과(최종 L-1 변경 이전). L-1 이후 Startup 및 전체 회귀 결과 미확인.
- 실제 Gateway 연동 미검증. Live 모드는 결정적 데이터 기반 답변만 제공하며 Gemini Generator는 기본 비활성화.

## 역할 및 인계 순서
| 담당 | 작업 |
|---|---|
| AI | 코칭 로직, Registry, MCP, 답변 품질, 모델 데이터 정책, 코드 리뷰 |
| Backend | 승인된 Gateway/JWKS, 테스트 계정 2개, API 계약 및 소유권 검증 |
| Infra | TLS/egress, Secret, 저장소·백업·배포·관측성 |
| Frontend | API 호출, SSE 파싱, 카드 표시, 오류·재시도 처리 |
| 공동 | 실제 인증 요청 E2E, Pose 호환성, 데이터 전송 승인, 릴리스 승인 |

1. 로컬 Startup 및 회귀 재검증, 테스트 수 차이 확인.
2. 팀 리뷰 및 PR 업데이트 승인. 현재 Draft PR #1은 사용자 확인 이력 기준이며 최신 원격 상태 미확인. 미커밋 소스 검토 후 선택적 stage/commit/push; merge는 별도 승인.
3. 개발 Gateway·JWKS·테스트 계정 확보, 네트워크 egress 승인. 실제 사용자 대신 전용 테스트 계정으로 조회만 수행.
4. REST/SSE, 타 사용자 접근 차단, 세션·사용량·멱등성, 실패 복구 검증.
5. 배포 및 외부 LLM 전송은 별도 승인. 운영용 환경 제한·저장소 구조를 검토하기 전 production 배포 금지.

## 문서
[실행](README_HANDOFF.md) · [API](docs/API_SPEC.md) · [MCP](docs/MCP_TOOL_SPEC.md) · [아키텍처](docs/ARCHITECTURE.md) · [Backend 연동](docs/BACKEND_INTEGRATION.md) · [보안](docs/SECURITY_POLICY.md) · [시험](docs/TEST_REPORT.md) · [제한](docs/KNOWN_LIMITATIONS.md)

## 인수 승인 체크
- [ ] L-1 이후 전체 회귀 및 Startup 성공 로그
- [ ] 실제 Gateway/JWKS 승인 및 TLS/egress 검증
- [ ] 두 테스트 계정으로 전체 인증 REST/SSE 및 격리 검증
- [ ] 사용량 mock_mode 표기 수정 또는 FE 계약 명시
- [ ] Pose 버전 및 교정 문구 검토
- [ ] 운영 저장소·배포·개인정보 정책 합의
- [ ] Git 변경 검토 및 PR 승인
