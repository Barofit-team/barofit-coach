# 보안 정책 및 검증 경계

- JWT RS256, issuer barofit-identity, audience barofit-api, access token TTL 900초 및 clock skew 30초. JWKS cache 300초, refresh interval 10초, timeout 5초, 최대64개 키, RSA 2048비트 이상. 인증 실패 시 Mock 사용자로 전환하지 않는다.
- 요청별 소유권과 credential lease 확인; 인증 토큰은 모델 입력과 MCP Tool 인자에 포함하지 않는다. Backend 공개 운동 카탈로그에는 Bearer 전달하지 않는다. 종료 시 Context 정리.
- Gateway Origin과 설정 일치, HTTPS, TLS 검증, 환경 프록시 및 redirect 차단, GET Allowlist 16개, 요청 timeout, 2MiB 응답 한도, JSON 검증. DNS 해석 결과 및 사설 IP/재바인딩 제어는 미구현이므로 승인 도메인에 대한 인프라 egress 제한 별도 필요.
- 인증 Agent의 30개 질문 전체 문장 매핑; NFC/공백/일부 문장부호 정규화. 미등록 질문은 MCP 및 Backend 호출 전에 차단. 의미 기반 분류나 전체 Mock Agent에 적용된 전역 방어라고 해석하지 않는다. 인증/세션/사용량 처리는 질문 분류보다 앞설 수 있다.
- ChatRequest는 추가 필드 금지, 2000자 제한, 파일 업로드 없음. 문서 요약, 외부 URL 조회는 인증 코칭 지원 범위 아님.
- 실제 운동 데이터와 Mock DB 분리. `data/live-dev/` 경로만 Live 허용, Mock에서 Live DB 금지. 파일 권한 및 Secret 관리, 백업, 보존·삭제 기간, 암호화·감사 정책은 운영팀 합의 필요. SQLite 저장 자체가 암호화를 보장하지 않는다.
- 실제 LLM 연동은 합성 데이터에서만 검증. 현재 실제 Backend 모드에서는 외부 모델 차단, Generator 기본 None. Fallback에서 기준 답변 및 결정적 교정은 유지되지만 추가 개인화 조언 전체를 보장하지는 않는다.
