# 로피 AI 자세 점수 및 운동 성과 추세 분석

## 1. 개발 개요

- 프로젝트: Barofit Ropi AI Coach
- 개발 브랜치: feature/posture-trend-analysis
- 기준 Commit: b154105
- 검증일: 2026-12-15
- 대상 MCP Tool: get_posture_coaching
- 개발 상태: 구현 및 로컬 검증 완료

### 개발 목적

기존 자세 코칭 기능에 과거 운동 기록과 최근 운동 기록을
비교하는 추세 분석 기능을 추가한다.

자세 점수, 자세 경고 발생률, 실제 운동 수행량의 변화를
분석하여 사용자에게 개인화된 운동 정보를 제공한다.

기존 Backend 점수 산출 정책을 유지하며,
별도의 LLM 모델이나 Backend API를 추가하지 않는다.

## 2. 시스템 아키텍처

    사용자 자세 개선 질문
            |
       REST / SSE API
            |
    Authenticated Coaching Agent
            |
    MCP get_posture_coaching
            |
    Backend Coaching Facade
            |
    최근 30일 운동 기록 조회
            |
       최대 6개 Report
            |
       +----+----+
       |         |
    기존 분석   추세 분석
    최대 3개    최대 6개
       |         |
       +----+----+
            |
    개인화 및 LLM 보조 응답
            |
    채팅 응답 및 세션 저장

## 3. 데이터 조회 정책

| 항목 | 정책 |
|---|---|
| 운동 기록 조회 기간 | 최근 30일 |
| 기존 자세 분석 | 최대 3개 선택 세션 |
| 신규 추세 분석 | 최대 6개 선택 세션 |
| 대상 세션 | COMPLETED, ABANDONED |
| 최소 실제 수행 세트 | 1세트 |
| 추세 분석 최소 기록 | 동일 운동의 4개 세션 |
| 인증 및 소유권 | 기존 JWT 구조 유지 |

운동 이력은 한 번 조회하며 최대 6개 리포트를 조회한다.

기존 자세 분석과 신규 추세 분석의 범위를 분리한다.

리포트 누락 시 selectedIndex를 사용하여 최초 선택된
세션의 순서를 보존한다.

누락된 리포트를 오래된 리포트로 대체하여 기존 최근
3개 세션의 분석 범위를 변경하지 않는다.

## 4. 추세 분석 알고리즘

### 4.1 자세 점수 변화 분석

Backend에서 계산한 운동별 자세 점수를 사용한다.

동일 운동의 최근 4개 관측 기록을 시간순으로 정렬하고,
이전 2회와 최근 2회의 평균 점수를 비교한다.

    previousAverage = (S1 + S2) / 2
    recentAverage   = (S3 + S4) / 2
    delta           = recentAverage - previousAverage

| 조건 | 방향 |
|---|---|
| delta >= 5 | INCREASED |
| delta <= -5 | DECREASED |
| -5 < delta < 5 | STABLE |

5점 기준은 초기 서비스 휴리스틱이며,
통계적 유의성 또는 임상적 개선을 의미하지 않는다.

### 4.2 비교 가능성 검증

- 동일 운동 ID
- 최소 4개 관측 기록
- 서로 다른 운동 날짜
- 유효한 0~100점 자세 점수
- 동일 평가 항목 구성
- 동일 평가 엔진 버전
- 동일 평가 기준 및 단위
- 양수의 유효 평가량
- 중복 평가 항목 없음

0점은 유효한 값으로 처리한다.
None은 미평가 값이며 0점으로 변환하지 않는다.

평가 항목의 엔진 버전과 구성은 종합 점수의
비교 가능성을 확인하기 위한 대리 기준이다.

현재 데이터 계약에는 종합 점수 전체 산출 정책을
식별하는 독립적인 score version이 존재하지 않는다.

따라서 평가 기준의 완전한 동일성을 보장하지 않는다.

### 4.3 자세 경고 발생률

평가 항목별 비교 키는 다음과 같다.

- exerciseId
- itemId
- engineVersion
- aggregationBasis
- unit

경고 발생률 계산식은 다음과 같다.

    warningRate = 100 * sum(warning) / sum(evaluated)

    deltaPercentagePoints = recentRate - previousRate

개별 세션 비율의 단순 평균 대신 유효 평가량을 반영한
가중 경고 발생률을 사용한다.

유효 평가량이 양수이면 경고 0건도 정상적인 관측값이다.

시간 기반 평가와 반복 횟수 기반 평가를 혼합하지 않는다.

종합 점수 비교가 불가능하더라도 동일 기준의
공통 자세 평가 항목은 별도로 비교할 수 있다.

경고 변화 방향의 기준은 +/-5 percentage points이다.

### 4.4 실제 운동 수행량

다음 항목의 세션당 평균 수행량을 비교한다.

- completedSets
- actualReps
- actualDurationSeconds

자세 점수 비교가 불가능한 경우에도 유효한 수행량은
독립적으로 분석할 수 있다.

운동 목표 및 강도가 달라질 수 있으므로 수행량 증가를
운동 능력 향상으로 단정하지 않는다.

## 5. 사용자 응답 정책

- 최대 2개 운동의 추세 상세 안내
- 운동별 최대 2개 경고 항목 안내
- 기존 조회 범위와 신규 추세 범위 구분
- 리포트 누락 및 비교 불가능한 기록 안내
- 기존 8,000자 응답 제한 유지
- 검증되지 않은 자세 평가 항목 명칭 생성 금지

### 합성 응답 예시

| 항목 | 이전 | 최근 | 변화 |
|---|---:|---:|---:|
| 자세 점수 | 67점 | 81점 | +14점 |
| 경고 발생률 | 33% | 19% | -14%p |
| 평균 수행 횟수 | 21회 | 26회 | +5회 |

이는 조회된 운동 기록의 변화이며,
실제 운동 능력이나 건강 상태에 대한 확정적인 평가가 아니다.

## 6. 보안 및 LLM 연동

- 기존 JWT 인증 및 사용자 소유권 검증 유지
- 기존 Backend GET API 사용
- 운동 기록 및 평가 데이터 변경 없음
- 새로운 Backend 쓰기 API 추가 없음
- 기존 LLM Projection 범위 유지
- trendAnalysis 및 trendScope의 외부 모델 전달 제외
- 신규 추세 정보는 Python에서 결정론적으로 계산
- LLM은 검증된 보조 답변만 추가
- LLM 실패 시 기본 코칭 답변 유지

기존 Frontend REST/SSE 응답 구조와 MCP Tool 이름을
변경하지 않는다.

## 7. 합성 데이터 기반 정량 평가

### 7.1 평가 규모

| 평가 항목 | 사례 수 |
|---|---:|
| 자세 점수 변화 | 6,561 |
| 자세 경고 발생률 | 1,296 |
| 운동 수행 횟수 | 625 |
| 비교 불가능한 점수 기록 | 40 |
| 합계 | 8,522 |

참조 계산에는 Fraction을 사용하여
분석 엔진의 계산 로직과 분리하였다.

### 7.2 평가 결과

| 평가 지표 | 측정 결과 |
|---|---:|
| 자세 점수 계산 일치율 | 100% |
| 자세 점수 변화량 MAE | 0.0 |
| 자세 점수 방향 일치율 | 100% |
| 유효 점수 비교 성공률 | 100% |
| 점수 평가 원본 데이터 보존율 | 100% |
| 경고 발생률 계산 일치율 | 100% |
| 경고 발생률 방향 일치율 | 100% |
| 경고 발생률 MAE | 0.0 |
| 경고 발생률 최대 절대 오차 | 0.0 |
| 운동 수행 횟수 계산 일치율 | 100% |
| 운동 수행 횟수 변화량 MAE | 0.0 |
| 비교 불가능한 점수 비교 차단율 | 100% |

### 7.3 자세 점수 추세 분포

| 방향 | 사례 수 |
|---|---:|
| INCREASED | 2,986 |
| DECREASED | 2,986 |
| STABLE | 589 |
| 합계 | 6,561 |

이는 합성 데이터 조합의 분포이며,
실제 사용자 자세 개선 비율이 아니다.

### 7.4 처리 시간

로컬 자세 점수 합성 평가 6,561개 사례에서 측정하였다.

| 지표 | 처리 시간 |
|---|---:|
| Mean | 0.042361 ms |
| Median | 0.040708 ms |
| P95 | 0.051291 ms |
| Max | 0.267417 ms |

측정 시간에는 입력 데이터 생성, Backend 네트워크 통신,
DB 조회 및 외부 LLM 호출 시간이 포함되지 않는다.

### 7.5 비교 불가능한 기록 검증

| 시나리오 | 평가 | 차단 |
|---|---:|---:|
| 엔진 버전 변경 | 4 | 4 |
| 평가 항목 변경 | 4 | 4 |
| 평가 단위 변경 | 4 | 4 |
| 평가 항목 누락 | 4 | 4 |
| 평가 항목 중복 | 4 | 4 |
| 유효 평가량 없음 | 4 | 4 |
| 자세 점수 누락 | 4 | 4 |
| 유효하지 않은 점수 | 4 | 4 |
| 동일 날짜 | 4 | 4 |
| 중복 세션 | 4 | 4 |
| 합계 | 40 | 40 |

정의된 40개 사례에서 모두 종합 점수 비교를 보류하였다.

## 8. 테스트 검증 결과

| 구분 | 결과 |
|---|---:|
| 기존 핵심 테스트 | 240 passed |
| 신규 단위 테스트 | 42 passed |
| 신규 E2E 테스트 | 20 passed |
| 핵심 통합 검증 | 302 passed |
| 핵심 통합 검증 실행 시간 | 6.02 s |
| 전체 회귀 테스트 | 2031 passed, 2 failed |
| 전체 회귀 테스트 실행 시간 | 40.49 s |
| 신규 회귀 실패 | 0 |

신규 E2E 테스트는 Mock Backend 및 Mock LLM을 사용한다.

인증 기반 사용자 격리, REST/SSE 응답 일치,
채팅 세션 저장 및 재조회, 최대 조회 개수 제한,
LLM 실패 시 계산 결과 보존을 검증하였다.

### 기존 실패 테스트

    tests/unit/test_live_backend_activation.py
    ::test_missing_live_protection_rejected[use_mock_llm]

    tests/unit/test_live_backend_factory.py
    ::test_live_mode_requires_approved_settings[use_mock_llm-False]

개발 이전과 동일한 live backend 보호 정책 관련 실패다.

이번 기능 개발에서는 해당 정책을 수정하지 않았다.
pytest lastfailed Cache에서 동일성을 확인하였다.

## 9. 변경 파일

| 파일 | 변경 내용 |
|---|---|
| app/services/backend_coaching/posture_trend.py | 신규 분석 엔진 |
| app/services/backend_coaching/posture.py | 기존 자세 코칭 연동 |
| app/services/backend_coaching/facade.py | 조회 범위 및 선택 순서 |
| app/services/backend_coaching/policy.py | 추세 조회 정책 |
| tests/unit/test_posture_trend.py | 신규 단위 테스트 |
| tests/unit/test_backend_coaching.py | 리포트 Fixture 보완 |
| tests/integration/test_posture_trend_e2e.py | 신규 E2E 테스트 |
| tests/integration/test_posture_coaching_e2e.py | 기존 범위 보존 검증 |
| scripts/evaluate_posture_trend.py | 정량 평가 스크립트 |
| docs/POSTURE_TREND_ANALYSIS.md | 기술 문서 |

## 10. 검증 재현 방법

### 신규 단위 테스트

    python -m pytest tests/unit/test_posture_trend.py -q

예상 결과: 42 passed

### 신규 E2E 테스트

    python -m pytest tests/integration/test_posture_trend_e2e.py -q

예상 결과: 20 passed

### 합성 데이터 정량 평가

    python -m scripts.evaluate_posture_trend --output /tmp/barofit_posture_trend_evaluation.json

### 전체 회귀 테스트

    APP_ENV=local USE_JWT_AUTH=false USE_MOCK_API=true USE_MOCK_LLM=true USE_MCP_TOOLS=false USE_PERSISTENT_SESSIONS=false USE_USAGE_LIMITS=false USE_IDEMPOTENCY=false ENABLE_LIVE_BACKEND=false DATABASE_URL="" DB_HOST="" python -m pytest tests/unit tests/integration -q --tb=short -W default

개발 이전 결과: 1969 passed, 2 failed

개발 이후 결과: 2031 passed, 2 failed

기존 실패 테스트 2건은 동일하다.

## 11. 한계 및 후속 개선

1. 실제 사용자 데이터에 대한 독립 검증은 미수행 상태다.
2. 5점 및 5%p 기준은 검증된 임상 기준이 아니다.
3. 종합 점수에 독립적인 산출 정책 버전 연결이 필요하다.
4. 최대 6개 전체 세션 중 동일 운동 기록이 4개 미만이면
   추세 비교가 제한된다.
5. 동일 날짜의 여러 세션은 시간순 비교를 보류한다.
6. 평가 기준 변경과 실제 자세 변화를 구분해야 한다.
7. Report 조회량 증가에 따른 실제 응답 지연 및
   Backend 부하 검증이 필요하다.
8. 정량 평가 결과는 결정론적 계산 및 정책 일치율이며,
   CV 자세 판정 정확도나 실제 운동 개선 효과가 아니다.
9. 실제 배포 환경 및 외부 LLM 연동은 별도 검증이 필요하다.
10. 비교 불가능한 데이터 차단율은 정의된 합성 시나리오에
    한정되며 모든 오류 유형을 보장하지 않는다.
