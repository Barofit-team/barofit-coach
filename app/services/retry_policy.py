import asyncio
import random
import time

from dataclasses import dataclass
from typing import Awaitable, Callable, TypeVar

import httpx

from app.services.error_policy import build_error_detail


T = TypeVar("T")


class ProviderFailure(RuntimeError):

    def __init__(self, code, automatic_retry=False):

        self.code = code
        self.automatic_retry = automatic_retry
        self.detail = build_error_detail(code)

        super().__init__(self.detail["message"])


def classify_provider_error(error):

    if isinstance(error, ProviderFailure):
        return error

    # Timeout과 연결 오류를 우선 구분
    if isinstance(error, (TimeoutError, httpx.TimeoutException)):

        return ProviderFailure(
            "provider_timeout",
            automatic_retry=True,
        )

    if isinstance(error, (
        ConnectionError,
        httpx.NetworkError,
        httpx.RemoteProtocolError,
    )):

        return ProviderFailure(
            "provider_connection_failed",
            automatic_retry=True,
        )

    # Gemini SDK 및 HTTP 오류 상태 코드 확인
    status = getattr(error, "status_code", None)

    if status is None:
        status = getattr(error, "code", None)

    if status is None:

        response = getattr(error, "response", None)
        status = getattr(response, "status_code", None)

    if status in (401, 403):

        return ProviderFailure(
            "provider_auth_failed"
        )

    if status in (400, 404, 422):

        return ProviderFailure(
            "provider_invalid_request"
        )

    if status == 429:

        return ProviderFailure(
            "provider_rate_limited"
        )

    if status in (500, 502, 503, 504):

        return ProviderFailure(
            "provider_unavailable",
            automatic_retry=True,
        )

    # 알 수 없는 오류는 자동 재시도하지 않음
    return ProviderFailure(
        "provider_invalid_response"
    )


@dataclass(frozen=True)
class RetryPolicy:

    max_attempts: int = 3
    total_timeout: float = 30.0
    attempt_timeout: float = 10.0
    initial_delay: float = 1.0
    max_delay: float = 4.0
    jitter: float = 0.25

    def __post_init__(self):

        if not 1 <= self.max_attempts <= 3:
            raise ValueError("Invalid retry attempts")

        if self.total_timeout <= 0:
            raise ValueError("Invalid total timeout")

        if self.attempt_timeout <= 0:
            raise ValueError("Invalid attempt timeout")

        if min(
            self.initial_delay,
            self.max_delay,
            self.jitter,
        ) < 0:
            raise ValueError("Invalid backoff settings")

    def delay(self, attempt):

        base = min(
            self.max_delay,
            self.initial_delay * (2 ** (attempt - 1)),
        )

        return min(
            self.max_delay,
            base + random.uniform(0, self.jitter),
        )


async def run_with_retry(
    operation: Callable[[], Awaitable[T]],
    policy: RetryPolicy,
    classifier=classify_provider_error,
) -> T:

    deadline = time.monotonic() + policy.total_timeout

    for attempt in range(1, policy.max_attempts + 1):

        remaining = deadline - time.monotonic()

        if remaining <= 0:

            raise ProviderFailure(
                "provider_timeout"
            )

        try:

            # 전체 예산 안에서 개별 호출 제한
            return await asyncio.wait_for(
                operation(),
                timeout=min(
                    remaining,
                    policy.attempt_timeout,
                ),
            )

        except asyncio.CancelledError:
            raise

        except Exception as error:

            failure = classifier(error)

            if (
                not failure.automatic_retry
                or attempt >= policy.max_attempts
            ):
                raise failure from None

            delay = policy.delay(attempt)

            if time.monotonic() + delay >= deadline:

                raise ProviderFailure(
                    "provider_timeout"
                ) from None

            await asyncio.sleep(delay)

    raise ProviderFailure(
        "provider_unavailable"
    )
