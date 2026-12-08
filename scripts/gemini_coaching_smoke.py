import argparse
import asyncio
import json
import time

from copy import deepcopy

from app.config import get_settings

from app.agent.gemini_client import GeminiLLMClient

from app.services.retry_policy import ProviderFailure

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

from tests.unit.test_llm_projection import (
    TOMORROW,
    POSTURE,
    WEEKLY,
    PRIVATE,
    tomorrow_payload,
    posture_payload,
    weekly_payload,
)


BASE_ANSWER = "검증된 합성 운동 데이터 기반 코칭 답변입니다."

CASES = [
    (TOMORROW, tomorrow_payload),
    (POSTURE, posture_payload),
    (WEEKLY, weekly_payload),
]


class MeasuredGeminiClient:

    def __init__(self, client):

        self.client = client
        self.calls = 0
        self.usage = {}
        self.provider_error = None

    async def generate(
        self,
        instructions,
        input_items,
        tools=None,
    ):

        # Backend 인증 정보 및 Tool 실행 차단 확인
        assert get_current_credentials() is None
        assert tools is None
        assert len(input_items) == 1

        self.calls += 1

        try:

            result = await self.client.generate(
                instructions=instructions,
                input_items=input_items,
                tools=None,
            )

        except ProviderFailure as failure:

            self.provider_error = failure.code

            raise

        self.usage = dict(result.usage)

        return result


def validate_environment():

    settings = get_settings()

    assert settings.app_env == "local"
    assert settings.use_mock_api is True
    assert settings.use_jwt_auth is False
    assert settings.use_mcp_tools is False
    assert settings.use_persistent_sessions is False
    assert settings.use_usage_limits is False
    assert settings.use_idempotency is False

    assert get_current_credentials() is None

    return settings


def prepare_cases():

    prepared = []

    # 검증된 합성 데이터만 사용
    for tool, factory in CASES:

        payload = factory()

        prompt = build_coaching_prompt(
            tool,
            payload,
        )

        data = json.loads(
            prompt.data_message
        )["data"]

        assert PRIVATE not in prompt.data_message

        assert should_generate(tool, data), tool

        prepared.append(
            (tool, payload, prompt)
        )

    return prepared


async def run_live(settings, prepared):

    assert settings.use_mock_llm is False

    assert settings.llm_provider.lower() == "gemini"

    assert settings.llm_model.lower().startswith(
        "gemini-"
    ), "Configure a valid Gemini model"

    assert (
        settings.gemini_api_key
        and settings.gemini_api_key.get_secret_value().strip()
    ), "Gemini API Key is not configured"

    print("Provider: Gemini")
    print("Model:", settings.llm_model)
    print("Data Mode: SYNTHETIC ONLY")
    print("Backend Connection: DISABLED")
    print()

    client = GeminiLLMClient()

    reports = []

    for tool, payload, prompt in prepared:

        original = deepcopy(payload)

        measured = MeasuredGeminiClient(client)

        generator = CoachingResponseGenerator(
            measured,
            timeout=30.0,
        )

        started = time.perf_counter()

        result = await generator.generate(
            tool,
            payload,
            BASE_ANSWER,
        )

        elapsed = time.perf_counter() - started

        # 기존 데이터와 답변이 변경되지 않았는지 검사
        assert payload == original

        assert result.answer.startswith(BASE_ANSWER)

        assert PRIVATE not in result.answer

        assert get_current_credentials() is None

        report = {
            "tool": tool,
            "mode": result.mode,
            "fallback_reason": result.fallback_reason,
            "provider_error": measured.provider_error,
            "latency_seconds": round(elapsed, 3),
            "logical_llm_calls": measured.calls,
            "projection_bytes": len(
                prompt.data_message.encode("utf-8")
            ),
            "usage": measured.usage,
        }

        reports.append(report)

        print(
            json.dumps(
                report,
                ensure_ascii=False,
                indent=2,
            )
        )

        print()

        # 인증, 요청 설정, 사용량 제한 오류 시 추가 호출 중단
        if measured.provider_error in {
            "provider_auth_failed",
            "provider_invalid_request",
            "provider_rate_limited",
        }:

            print("Further API calls stopped.")

            break

    successful = sum(
        report["mode"] == "generated"
        for report in reports
    )

    print("Successful Generations:", successful)
    print("Requested Cases:", len(prepared))
    print("Executed Cases:", len(reports))

    # 성공 응답에서 확보한 사용량만 합산
    totals = {}

    for report in reports:

        for key, value in report["usage"].items():

            totals[key] = totals.get(key, 0) + value

    print(
        "Reported Token Usage:",
        json.dumps(totals),
    )

    if successful != len(prepared):

        print("STEP 30-K-5 Live Smoke: NOT PASSED")

        return 1

    print("STEP 30-K-5 Live Smoke: PASSED")

    return 0


async def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--live",
        action="store_true",
        help="Explicitly enable paid Gemini API calls",
    )

    args = parser.parse_args()

    settings = validate_environment()

    prepared = prepare_cases()

    if not args.live:

        for tool, _, prompt in prepared:

            print(
                tool,
                "projection_bytes=",
                len(prompt.data_message.encode("utf-8")),
            )

        print("Synthetic Cases:", len(prepared))
        print("External API Calls: 0")
        print("STEP 30-K-5 Preflight: PASSED")

        return 0

    return await run_live(
        settings,
        prepared,
    )


if __name__ == "__main__":

    raise SystemExit(asyncio.run(main()))
