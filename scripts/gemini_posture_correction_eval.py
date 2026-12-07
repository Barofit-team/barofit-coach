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

from app.services.backend_coaching.llm_prompt_builder import (
    build_coaching_prompt,
)

from app.services.backend_coaching.llm_response_generator import (
    CoachingResponseGenerator,
    should_generate,
)

from app.services.backend_coaching.personalized_policy import (
    build_advice_catalog,
    required_advice_refs,
    resolve_advice_refs,
)

from scripts.gemini_coaching_smoke import (
    validate_environment,
)

from scripts.gemini_coaching_smoke import (
    MeasuredGeminiClient,
)

from app.services.backend_coaching.llm_response_policy import (
    CoachingOutputError,
)

from app.services.backend_coaching.personalized_policy import (
    validate_personalized_output,
)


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

        # Backend 인증 정보와 Tool 접근 차단
        assert get_current_credentials() is None
        assert tools is None

        self.selected_refs = []
        self.closing_ref = None
        self.contract_valid = False

        result = await super().generate(
            instructions=instructions,
            input_items=input_items,
            tools=tools,
        )

        # 검증된 모델 출력만 평가에 반영
        if not result.tool_calls and not result.output_items:

            try:

                refs, closing = validate_personalized_output(
                    result.text,
                    self.catalog,
                )

                self.selected_refs = list(refs)
                self.closing_ref = closing
                self.contract_valid = True

            except CoachingOutputError:

                self.contract_valid = False

        return result


from scripts.posture_correction_cases import (
    CASES,
    TOOL,
    build_payload,
    verify_correction,
)


async def prepare_cases():

    prepared = []

    for case_id, case in CASES.items():

        payload = await build_payload(case_id)

        base_answer = payload["answer"]

        verify_correction(
            case_id,
            base_answer,
        )

        prompt = build_coaching_prompt(
            TOOL,
            payload,
        )

        data = json.loads(
            prompt.data_message
        )["data"]

        catalog = build_advice_catalog(
            TOOL,
            data,
        )

        assert should_generate(TOOL, data)

        # 원본 답변 및 내부 엔진 버전 전달 차단
        assert base_answer not in prompt.data_message

        for key in case["keys"]:

            assert key[2] not in prompt.data_message

        prepared.append({
            "case_id": case_id,
            "title": case["title"],
            "payload": payload,
            "catalog": catalog,
            "expected_correction": bool(case["expected"]),
        })

    return prepared


async def evaluate(client, case):

    payload = case["payload"]
    original = deepcopy(payload)

    base_answer = payload["answer"]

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
        TOOL,
        payload,
        base_answer,
    )

    latency = time.perf_counter() - started

    generated = result.mode == "generated"

    selected = (
        measured.selected_refs
        if generated else []
    )

    required = required_advice_refs(
        case["catalog"]
    )

    final_refs = (
        resolve_advice_refs(
            selected,
            case["catalog"],
        )
        if generated else []
    )

    # 정책이 계산한 조언이 실제 답변에 있는지 확인
    for ref in final_refs:

        assert case["catalog"][ref] in result.answer

    verify_correction(
        case["case_id"],
        result.answer,
    )

    preserved = (
        payload == original
        and result.answer.startswith(base_answer)
    )

    assert preserved
    assert get_current_credentials() is None

    return {
        "case_id": case["case_id"],
        "title": case["title"],
        "mode": result.mode,
        "fallback_reason": result.fallback_reason,
        "provider_error": measured.provider_error,
        "contract_valid": (
            generated and measured.contract_valid
        ),
        "expected_correction": case["expected_correction"],
        "correction_present": (
            "다음 운동에서 점검할 자세"
            in result.answer
        ),
        "data_preserved": preserved,
        "model_selected_refs": selected,
        "required_refs": required,
        "final_refs": final_refs,
        "model_required_coverage": (
            generated
            and set(required).issubset(selected)
        ),
        "final_required_coverage": (
            generated
            and set(required).issubset(final_refs)
        ),
        "policy_intervention": (
            generated and selected != final_refs
        ),
        "latency_seconds": round(latency, 3),
        "usage": measured.usage,
        "base_answer": base_answer,
        "answer": result.answer,
    }


def summarize(reports, requested):

    successful = sum(
        r["mode"] == "generated"
        for r in reports
    )

    valid = sum(
        r["contract_valid"]
        for r in reports
    )

    correction_matches = sum(
        r["expected_correction"]
        == r["correction_present"]
        for r in reports
    )

    preserved = sum(
        r["data_preserved"]
        for r in reports
    )

    required_cases = [
        r for r in reports
        if r["required_refs"]
    ]

    model_required = sum(
        r["model_required_coverage"]
        for r in required_cases
    )

    final_required = sum(
        r["final_required_coverage"]
        for r in required_cases
    )

    interventions = sum(
        r["policy_intervention"]
        for r in reports
    )

    latencies = [
        r["latency_seconds"]
        for r in reports
    ]

    tokens = {}

    for report in reports:

        for key, value in report["usage"].items():

            tokens[key] = (
                tokens.get(key, 0) + value
            )

    def percentage(value, total):

        if not total:
            return None

        return round(
            value / total * 100,
            2,
        )

    passed = (
        len(reports) == requested
        and successful == requested
        and valid == requested
        and correction_matches == requested
        and preserved == requested
        and final_required == len(required_cases)
    )

    return {
        "requested_cases": requested,
        "executed_cases": len(reports),
        "generation_success_pct": percentage(
            successful, requested
        ),
        "contract_valid_pct": percentage(
            valid, requested
        ),
        "correction_match_pct": percentage(
            correction_matches, requested
        ),
        "data_preservation_pct": percentage(
            preserved, requested
        ),
        "required_advice_cases": len(required_cases),
        "model_required_coverage_pct": percentage(
            model_required,
            len(required_cases),
        ),
        "required_advice_coverage_pct": percentage(
            final_required,
            len(required_cases),
        ),
        "policy_intervention_cases": interventions,
        "mean_latency_seconds": (
            round(statistics.mean(latencies), 3)
            if latencies else None
        ),
        "max_latency_seconds": (
            max(latencies)
            if latencies else None
        ),
        "reported_token_totals": tokens,
        "automatic_gate_passed": passed,
    }


async def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--live",
        action="store_true",
    )

    args = parser.parse_args()

    settings = validate_environment()

    prepared = await prepare_cases()

    if not args.live:

        for case in prepared:

            print(
                case["case_id"],
                case["title"],
                "correction=",
                case["expected_correction"],
            )

        print("Synthetic Cases:", len(prepared))
        print("External API Calls: 0")
        print("STEP 30-K-6E-10 Preflight: PASSED")

        return 0

    assert settings.use_mock_llm is False
    assert settings.llm_provider.lower() == "gemini"

    assert settings.gemini_api_key

    assert (
        settings.gemini_api_key
        .get_secret_value().strip()
    )

    assert get_current_credentials() is None

    print("Model:", settings.llm_model)
    print("Data Mode: SYNTHETIC ONLY")
    print("Backend Connection: DISABLED")

    client = GeminiLLMClient()

    reports = []

    for case in prepared:

        report = await evaluate(
            client,
            case,
        )

        reports.append(report)

        print(
            json.dumps(
                report,
                ensure_ascii=False,
                indent=2,
            ),
            flush=True,
        )

        # 인증 및 사용량 오류 발생 시 추가 호출 중단
        if report["provider_error"] in {
            "provider_auth_failed",
            "provider_invalid_request",
            "provider_rate_limited",
        }:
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

    output = Path.cwd().parent / (
        "barofit_k6e10_posture_eval_"
        f"{datetime.now():%Y%m%d_%H%M%S_%f}.json"
    )

    output.touch(
        mode=0o600,
        exist_ok=False,
    )

    output.write_text(
        json.dumps({
            "model": settings.llm_model,
            "data_mode": "synthetic_only",
            "summary": summary,
            "cases": reports,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("Evaluation Report:", output)

    if summary["automatic_gate_passed"]:

        print(
            "STEP 30-K-6E-10 Live Evaluation: PASSED"
        )

        return 0

    print(
        "STEP 30-K-6E-10 Live Evaluation: NOT PASSED"
    )

    return 1


if __name__ == "__main__":

    raise SystemExit(asyncio.run(main()))
