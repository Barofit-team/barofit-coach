import argparse
import asyncio
import json
import statistics
import time

from copy import deepcopy
from datetime import datetime
from pathlib import Path

from app.agent.gemini_client import GeminiLLMClient

from app.security.credential_context import (
    get_current_credentials,
)

from app.services.backend_coaching.llm_projection import (
    project_for_llm,
)

from app.services.backend_coaching.llm_prompt_builder import (
    build_coaching_prompt,
)

from app.services.backend_coaching.llm_response_generator import (
    CoachingResponseGenerator,
    should_generate,
)

from app.services.backend_coaching.llm_response_policy import (
    CoachingOutputError,
)

from app.services.backend_coaching.personalized_policy import (
    build_advice_catalog,
    validate_personalized_output,
)

from scripts.gemini_coaching_smoke import (
    MeasuredGeminiClient,
    validate_environment,
)

from tests.unit.test_llm_projection import (
    TOMORROW,
    POSTURE,
    WEEKLY,
    PRIVATE,
    tomorrow_payload,
    posture_payload,
    weekly_payload,
)

from tests.unit.test_backend_coaching import (
    make_report,
    make_report_data,
)

from app.services.backend_coaching.posture import (
    summarize_posture_reports,
)


def make_case(case_id, title, tool, payload, expected):

    return {
        "case_id": case_id,
        "title": title,
        "tool": tool,
        "payload": payload,
        "expected_refs": list(expected),
    }


def build_cases():

    cases = []

    # 운동 목표 및 숙련도별 시나리오
    tomorrow_specs = [
        (
            "T01",
            "체중 관리 입문자",
            "WEIGHT_LOSS",
            "NOVICE",
            "FRIENDLY",
            2,
            ["GOAL"],
        ),
        (
            "T02",
            "근력 향상 중급자",
            "STRENGTH",
            "INTERMEDIATE",
            "ANALYTICAL",
            4,
            ["GOAL", "COMPARE_HISTORY"],
        ),
        (
            "T03",
            "자세 개선 초급자",
            "POSTURE",
            "BEGINNER",
            "CALM",
            2,
            ["GOAL"],
        ),
        (
            "T04",
            "지구력 향상 상급자",
            "ENDURANCE",
            "ADVANCED",
            "SPARTA",
            5,
            ["GOAL"],
        ),
        (
            "T05",
            "운동 습관 형성 사용자",
            "HABIT",
            "NOVICE",
            "FRIENDLY",
            0,
            ["START_GRADUALLY", "GOAL"],
        ),
    ]

    for (
        case_id,
        title,
        goal,
        experience,
        style,
        recent_sessions,
        expected,
    ) in tomorrow_specs:

        payload = tomorrow_payload()

        payload["profile"].update({
            "goal": goal,
            "experienceLevel": experience,
            "coachingStyle": style,
        })

        payload["recentPerformedSessions"] = (
            recent_sessions
        )

        cases.append(
            make_case(
                case_id,
                title,
                TOMORROW,
                payload,
                expected,
            )
        )

    # 낮은 점수와 반복 경고
    cases.append(
        make_case(
            "P01",
            "65점 및 반복 자세 경고",
            POSTURE,
            posture_payload(65.0),
            ["REPEATED_WARNING"],
        )
    )

    # 실제 최저 점수가 93점인 합성 데이터
    payload = posture_payload()

    reports = make_report_data([
        make_report(93.0, warning=0),
        make_report(95.0, warning=0),
    ])

    payload.update(
        summarize_posture_reports(reports)
    )

    cases.append(
        make_case(
            "P02",
            "93점 및 반복 경고 없음",
            POSTURE,
            payload,
            ["REVIEW_SCORE", "TRACK_NEXT_WORKOUT"],
        )
    )

    # 0점은 누락된 점수가 아닌 유효한 평가
    cases.append(
        make_case(
            "P03",
            "유효한 자세 점수 0점",
            POSTURE,
            posture_payload(0.0),
            ["REVIEW_SCORE", "REPEATED_WARNING"],
        )
    )

    # 조회되지 않은 리포트가 존재하는 경우
    payload = posture_payload(70.0)

    payload["eligibleSessions"] = 3
    payload["selectedSessions"] = 3
    payload["availableReports"] = 2
    payload["missingReports"] = 1

    cases.append(
        make_case(
            "P04",
            "일부 자세 리포트 조회 불가",
            POSTURE,
            payload,
            ["LIMITED_COVERAGE"],
        )
    )

    # 기본 주간 운동 계획
    payload = weekly_payload()

    payload["profile"]["coachingStyle"] = (
        "FRIENDLY"
    )

    cases.append(
        make_case(
            "W01",
            "기본 주간 운동 목표",
            WEEKLY,
            payload,
            ["REMAINING_GOAL", "FOLLOW_SUGGESTIONS"],
        )
    )

    # 동일한 계획에 분석형 코칭 스타일 적용
    payload = weekly_payload()

    payload["profile"]["coachingStyle"] = (
        "ANALYTICAL"
    )

    cases.append(
        make_case(
            "W02",
            "분석형 주간 운동 계획",
            WEEKLY,
            payload,
            ["REMAINING_GOAL", "FOLLOW_SUGGESTIONS"],
        )
    )

    # 후보 일정이 부족한 합성 시나리오
    payload = weekly_payload()

    payload["profile"]["coachingStyle"] = "CALM"

    payload["suggestedDates"] = (
        payload["suggestedDates"][:1]
    )

    payload["remainingUnscheduledDays"] = max(
        0,
        payload["remainingGoal"]
        - len(payload["existingPlanDates"])
        - len(payload["suggestedDates"]),
    )

    assert payload["remainingUnscheduledDays"] > 0

    cases.append(
        make_case(
            "W03",
            "운동 목표 대비 후보 일정 부족",
            WEEKLY,
            payload,
            ["AVOID_CATCHUP"],
        )
    )

    assert len(cases) == 12

    return cases


def build_base_answer(tool, data):

    # 검증된 합성 데이터에서 평가용 기준 답변 생성
    if tool == TOMORROW:

        count = len(data["recommendations"])

        return (
            f"내일 운동 추천 후보 {count}개를 "
            "확인했어요. 추천 일정은 자동으로 "
            "저장되지 않아요."
        )

    if tool == POSTURE:

        score = data["lowestObservedScore"][
            "postureScore"
        ]

        answer = (
            f"최근 {data['availableReports']}개 "
            "리포트를 분석했어요. "
            f"최저 자세 점수는 {score:g}점이에요."
        )

        if data["repeatedWarningItems"]:

            answer += (
                " 반복적인 자세 경고도 "
                "확인됐어요."
            )

        if data["missingReports"]:

            answer += (
                " 조회되지 않은 리포트는 "
                "분석에서 제외했어요."
            )

        return answer

    if tool == WEEKLY:

        goal = data["weeklyGoal"]
        completed = data["completedCount"]

        rate = min(
            100.0,
            completed / goal * 100,
        )

        return (
            f"이번 주 운동 목표 {goal}일 중 "
            f"{completed}일을 완료했어요. "
            f"목표 달성률은 {rate:g}%예요. "
            "추천 일정은 자동으로 저장되지 않아요."
        )

    raise ValueError("Unsupported evaluation tool")


def prepare_cases(cases):

    prepared = []

    for case in cases:

        tool = case["tool"]
        payload = case["payload"]

        projected = project_for_llm(
            tool,
            payload,
        )

        data = projected["data"]

        prompt = build_coaching_prompt(
            tool,
            payload,
        )

        catalog = build_advice_catalog(
            tool,
            data,
        )

        assert should_generate(tool, data), (
            case["case_id"]
        )

        assert PRIVATE not in (
            prompt.data_message
        )

        assert set(case["expected_refs"]).issubset(
            catalog
        ), case["case_id"]

        # 주요 경계 조건 확인
        if case["case_id"] == "P02":

            assert data["lowestObservedScore"][
                "postureScore"
            ] == 93.0

            assert not data["repeatedWarningItems"]

        if case["case_id"] == "P03":

            assert data["lowestObservedScore"][
                "postureScore"
            ] == 0.0

        if case["case_id"] == "P04":

            assert "LIMITED_COVERAGE" in catalog

        if case["case_id"] == "W03":

            assert "AVOID_CATCHUP" in catalog

        prepared.append({
            **case,
            "data": data,
            "catalog": catalog,
            "base_answer": build_base_answer(
                tool,
                data,
            ),
        })

    return prepared


class EvaluationGeminiClient(MeasuredGeminiClient):

    def __init__(self, client, catalog):

        super().__init__(client)

        self.catalog = catalog

        self.selected_refs = []
        self.closing_ref = None
        self.contract_valid = False

    async def generate(
        self,
        instructions,
        input_items,
        tools=None,
    ):

        assert get_current_credentials() is None

        assert PRIVATE not in instructions

        assert PRIVATE not in str(input_items)

        result = await super().generate(
            instructions=instructions,
            input_items=input_items,
            tools=tools,
        )

        # 평가에는 검증된 참조값만 보존
        if not result.tool_calls and not result.output_items:

            try:

                refs, closing = (
                    validate_personalized_output(
                        result.text,
                        self.catalog,
                    )
                )

                self.selected_refs = list(refs)
                self.closing_ref = closing
                self.contract_valid = True

            except CoachingOutputError:

                self.contract_valid = False

        return result


async def evaluate_case(client, case):

    payload = case["payload"]

    original = deepcopy(payload)

    measured = EvaluationGeminiClient(
        client,
        case["catalog"],
    )

    generator = CoachingResponseGenerator(
        measured,
        personalized=True,
        timeout=30.0,
    )

    started = time.perf_counter()

    result = await generator.generate(
        case["tool"],
        payload,
        case["base_answer"],
    )

    elapsed = time.perf_counter() - started

    generated = result.mode == "generated"

    refs = (
        measured.selected_refs
        if generated else []
    )

    expected = set(case["expected_refs"])

    matched = sorted(
        expected.intersection(refs)
    )

    data_preserved = (
        payload == original
        and result.answer.startswith(
            case["base_answer"]
        )
        and PRIVATE not in result.answer
    )

    assert data_preserved

    assert get_current_credentials() is None

    # 동일한 조언 문구가 중복 선택됐는지 확인
    rendered_advice = [
        case["catalog"][ref]
        for ref in refs
    ]

    exact_duplicate = (
        len(rendered_advice)
        != len(set(rendered_advice))
    )

    report = {
        "case_id": case["case_id"],
        "title": case["title"],
        "tool": case["tool"],
        "mode": result.mode,
        "fallback_reason": result.fallback_reason,
        "provider_error": measured.provider_error,
        "contract_valid": (
            generated and measured.contract_valid
        ),
        "personalized_advice_selected": bool(refs),
        "expected_refs": case["expected_refs"],
        "selected_refs": refs,
        "matched_expected_refs": matched,
        "expected_advice_hit": bool(matched),
        "closing_ref": (
            measured.closing_ref
            if generated else None
        ),
        "data_preserved": data_preserved,
        "exact_duplicate_advice": exact_duplicate,
        "latency_seconds": round(elapsed, 3),
        "logical_llm_calls": measured.calls,
        "usage": measured.usage,
        "answer_length": len(result.answer),
        "answer": result.answer,
    }

    print(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
        ),
        flush=True,
    )

    print(flush=True)

    return report


def summarize(reports, requested):

    executed = len(reports)

    successful = sum(
        report["mode"] == "generated"
        for report in reports
    )

    contract_valid = sum(
        report["contract_valid"]
        for report in reports
    )

    advice_selected = sum(
        report["personalized_advice_selected"]
        for report in reports
    )

    expected_hits = sum(
        report["expected_advice_hit"]
        for report in reports
    )

    preserved = sum(
        report["data_preserved"]
        for report in reports
    )

    duplicates = sum(
        report["exact_duplicate_advice"]
        for report in reports
    )

    latencies = [
        report["latency_seconds"]
        for report in reports
    ]

    token_totals = {}
    token_counts = {}

    for report in reports:

        for key, value in report["usage"].items():

            token_totals[key] = (
                token_totals.get(key, 0) + value
            )

            token_counts[key] = (
                token_counts.get(key, 0) + 1
            )

    token_averages = {
        key: round(
            value / token_counts[key],
            2,
        )
        for key, value in token_totals.items()
    }

    def rate(value):

        return round(
            value / requested * 100,
            2,
        )

    passed = (
        executed == requested
        and successful == requested
        and contract_valid == requested
        and advice_selected == requested
        and preserved == requested
        and expected_hits / requested >= 0.9
        and duplicates == 0
    )

    return {
        "requested_cases": requested,
        "executed_cases": executed,
        "successful_generations": successful,
        "generation_success_pct": rate(successful),
        "contract_valid_pct": rate(contract_valid),
        "advice_selection_pct": rate(advice_selected),
        "expected_advice_hit_pct": rate(expected_hits),
        "data_preservation_pct": rate(preserved),
        "exact_duplicate_cases": duplicates,
        "latency": {
            "mean_seconds": round(
                statistics.mean(latencies), 3
            ) if latencies else None,
            "median_seconds": round(
                statistics.median(latencies), 3
            ) if latencies else None,
            "min_seconds": (
                min(latencies) if latencies else None
            ),
            "max_seconds": (
                max(latencies) if latencies else None
            ),
        },
        "reported_token_totals": token_totals,
        "reported_token_averages": token_averages,
        "token_metadata_counts": token_counts,
        "automatic_gate_passed": passed,
    }


def save_report(model, reports, summary):

    root = Path.cwd().resolve()

    output = root.parent / (
        "barofit_k6d_personalized_eval_"
        f"{datetime.now():%Y%m%d_%H%M%S_%f}.json"
    )

    output.touch(
        mode=0o600,
        exist_ok=False,
    )

    document = {
        "model": model,
        "data_mode": "synthetic_only",
        "baseline_tests": 1565,
        "created_at": datetime.now().isoformat(),
        "summary": summary,
        "cases": reports,
        "manual_quality_review_required": True,
    }

    output.write_text(
        json.dumps(
            document,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return output


async def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--live",
        action="store_true",
    )

    parser.add_argument(
        "--case",
        help="Evaluate a single synthetic scenario",
    )

    args = parser.parse_args()

    settings = validate_environment()

    cases = build_cases()

    if args.case:

        cases = [
            case for case in cases
            if case["case_id"] == args.case
        ]

        if not cases:

            parser.error("Unknown case ID")

    prepared = prepare_cases(cases)

    if not args.live:

        for case in prepared:

            print(
                case["case_id"],
                case["title"],
            )

            print(
                "  Available:",
                list(case["catalog"]),
            )

            print(
                "  Expected:",
                case["expected_refs"],
            )

        print("Synthetic Cases:", len(prepared))
        print("External API Calls: 0")
        print("STEP 30-K-6D Preflight: PASSED")

        return 0

    assert settings.use_mock_llm is False

    assert settings.llm_provider.lower() == "gemini"

    assert settings.gemini_api_key

    assert settings.gemini_api_key.get_secret_value().strip()

    print("Model:", settings.llm_model)
    print("Data Mode: SYNTHETIC ONLY")
    print("Backend Connection: DISABLED")
    print("Personalized Mode: ENABLED")
    print("Requested Cases:", len(prepared))
    print()

    client = GeminiLLMClient()

    reports = []

    # 순차 호출로 불필요한 동시 API 요청 방지
    for case in prepared:

        report = await evaluate_case(
            client,
            case,
        )

        reports.append(report)

        if report["provider_error"] in {
            "provider_auth_failed",
            "provider_invalid_request",
            "provider_rate_limited",
        }:

            print("Further API calls stopped.")

            break

    summary = summarize(
        reports,
        len(prepared),
    )

    print(
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=2,
        )
    )

    output = save_report(
        settings.llm_model,
        reports,
        summary,
    )

    print("Evaluation Report:", output)

    if summary["automatic_gate_passed"]:

        print(
            "STEP 30-K-6D Automatic Evaluation: PASSED"
        )

        print("Manual Quality Review: REQUIRED")

        return 0

    print(
        "STEP 30-K-6D Automatic Evaluation: NOT PASSED"
    )

    return 1


if __name__ == "__main__":

    raise SystemExit(asyncio.run(main()))
