# 알려진 제한 사항 및 우선순위

| 우선순위 | 내용 | 조치 |
|---|---|---|
| P0 | 최종 런타임 패치 후 Startup·회귀 미확인 | 로컬 로그 확보 |
| P0 | 실제 인증 Gateway REST/SSE 요청 미검증 | 승인된 테스트 계정으로 공동 E2E |
| P0 | Live 외부 모델 비활성 | 데이터 처리 승인 후 별도 활성화 설계 |
| P0 | 운영 네트워크 및 DNS 제어 미검증 | egress allowlist, TLS, DNS 검증 |
| P1 | UsageService.get_status mock_mode=True 고정 | 실제 모드 표기 계약 수정 및 테스트 |
| P1 | validate_backend_agent_mode(None)은 즉시 반환 | Live DI 누락·오버라이드 시 fail-closed 보강 검토; 기본 Factory는 실제 모드에서 반환됨 |
| P1 | 인증 질문 매핑이 기존 일반 Mock Agent 전체에는 미적용 | 데모/운영 경로 분리 및 테스트 |
| P1 | 실제 Pose 엔진 버전과 60개 Registry 의미 검증 미완료 | FE pin 및 엔진 소스 대조, 전문가 검토 |
| P1 | SQLite 단일 서버 lock | 다중 replica 및 장애복구 저장소 설계 |
| P1 | 운영 APP_ENV 제한, 배포 파일 미확인 | Backend/Infra 공동 배포 검증 |
| P2 | 추가 개인화 필수 조언은 장애 시 보장되지 않음 | 정책 개선 여부 검토 |
| P2 | 테스트 수 50개 차이 | 수집 목록 비교 |
| P2 | 기존 error_policy.py 중복 update 블록 | 의미 변화 없이 정리 검토 |

## 인계 상태
개발 연동 후보 상태. 최종 소스 Export 헤더에 미커밋 파일이 다수 포함되어 있다. HEAD만으로 현재 구현을 재현할 수 없으므로 PR 리뷰와 승인 전까지 최신 원격 반영 완료로 간주하지 않는다. 실제 운영 배포 승인은 별도다.
