import time

from contextlib import aclosing

from app.services.retry_policy import (
    RetryPolicy,
    ProviderFailure,
    classify_provider_error,
)

import asyncio

from google import genai
from google.genai import types

from app.agent.gemini_client import GeminiLLMClient


class GeminiStreamingError(RuntimeError):
    pass


class GeminiStreamingClient(GeminiLLMClient):

    async def _stream_once(
        self,
        instructions,
        input_items,
        timeout=None,
    ):

        contents = self.convert_messages(input_items)

        config = types.GenerateContentConfig(
            system_instruction=instructions,
            max_output_tokens=self.max_output_tokens,
            automatic_function_calling=(
                types.AutomaticFunctionCallingConfig(
                    disable=True
                )
            ),
            candidate_count=1,
        )

        finish_reason = None
        emitted_text = False

        # 실제 생성되는 텍스트 조각을 순차적으로 반환
        async with asyncio.timeout(
            self.timeout if timeout is None else timeout
        ):

            async with genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(
                    retry_options=types.HttpRetryOptions(
                        attempts=1,
                    )
                ),
            ).aio as client:

                stream = await (
                    client.models.generate_content_stream(
                        model=self.model,
                        contents=contents,
                        config=config,
                    )
                )

                try:

                    async for chunk in stream:

                        if not chunk.candidates:
                            continue

                        candidate = chunk.candidates[0]

                        if candidate.finish_reason:

                            finish_reason = getattr(
                                candidate.finish_reason,
                                "value",
                                candidate.finish_reason,
                            )

                        if not candidate.content:
                            continue

                        for part in (
                            candidate.content.parts or []
                        ):

                            # 내부 추론은 사용자에게 전송하지 않음
                            if part.thought:
                                continue

                            if part.function_call:
                                raise GeminiStreamingError(
                                    "Unexpected function call"
                                )

                            if part.text:
                                emitted_text = True
                                yield part.text

                finally:

                    # 스트림 중단 시 연결 자원 정리
                    close = getattr(
                        stream,
                        "aclose",
                        None,
                    )

                    if close is not None:
                        await close()

        if finish_reason != "STOP":
            raise GeminiStreamingError(
                "Gemini stream did not finish normally"
            )

        if not emitted_text:
            raise GeminiStreamingError(
                "Gemini returned empty text"
            )



    async def stream_answer(
        self,
        instructions,
        input_items,
    ):

        policy = RetryPolicy(
            total_timeout=self.timeout,
        )

        deadline = (
            time.monotonic()
            + policy.total_timeout
        )

        emitted = False

        for attempt in range(
            1, policy.max_attempts + 1
        ):

            remaining = (
                deadline - time.monotonic()
            )

            if remaining <= 0:

                raise ProviderFailure(
                    "provider_timeout"
                )

            try:

                async with aclosing(
                    self._stream_once(
                        instructions,
                        input_items,
                        timeout=remaining,
                    )
                ) as stream:

                    # 첫 텍스트를 받기 전까지만 재시도 허용
                    first = await anext(stream)

                    emitted = True

                    yield first

                    async for chunk in stream:

                        emitted = True
                        yield chunk

                return

            except asyncio.CancelledError:
                raise

            except Exception as error:

                if emitted:

                    raise ProviderFailure(
                        "partial_stream_failed"
                    ) from None

                failure = classify_provider_error(
                    error
                )

                if (
                    not failure.automatic_retry
                    or attempt >= policy.max_attempts
                ):
                    raise failure from None

                delay = policy.delay(attempt)

                if (
                    time.monotonic() + delay
                    >= deadline
                ):

                    raise ProviderFailure(
                        "provider_timeout"
                    ) from None

                await asyncio.sleep(delay)
