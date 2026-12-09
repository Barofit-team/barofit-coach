from app.services.retry_policy import (
    RetryPolicy,
    ProviderFailure,
    run_with_retry,
)

import asyncio
import json

from uuid import uuid4

from google import genai
from google.genai import types

from app.config import get_settings

from app.agent.llm_client import (
    LLMResult,
    ToolCall,
)


def extract_usage_metadata(response):

    metadata = getattr(
        response, "usage_metadata", None
    )

    if metadata is None:
        return {}

    fields = {
        "prompt_token_count": "input_tokens",
        "candidates_token_count": "output_tokens",
        "thoughts_token_count": "thinking_tokens",
        "total_token_count": "total_tokens",
        "cached_content_token_count": "cached_tokens",
    }

    usage = {}

    # 유효한 정수형 토큰 사용량만 저장
    for source, target in fields.items():

        value = getattr(metadata, source, None)

        if type(value) is int and value >= 0:
            usage[target] = value

    return usage


class GeminiLLMClient:

    def __init__(self):

        settings = get_settings()

        if settings.app_env != "local" or (
            not settings.use_mock_api
            and settings.enable_live_backend is not True
        ):
            raise RuntimeError(
                "Gemini requires local mock API or approved live backend mode"
            )

        if not settings.gemini_api_key:
            raise RuntimeError(
                "Gemini API Key is not configured"
            )

        self.api_key = (
            settings.gemini_api_key
            .get_secret_value()
        )

        if not self.api_key.strip():
            raise RuntimeError(
                "Gemini API Key is empty"
            )

        self.model = settings.llm_model
        self.timeout = settings.llm_timeout

        self.max_output_tokens = (
            settings.llm_max_output_tokens
        )

    @staticmethod
    def convert_tools(tools):

        # 기존 Function Schema를 Gemini 형식으로 변환
        declarations = []

        for tool in tools or []:

            if tool.get("type") != "function":
                continue

            parameters = tool.get("parameters")

            kwargs = {
                "name": tool["name"],
                "description": tool.get(
                    "description", ""
                ),
            }

            if parameters:
                kwargs["parameters_json_schema"] = (
                    parameters
                )

            declarations.append(
                types.FunctionDeclaration(**kwargs)
            )

        if not declarations:
            return []

        return [
            types.Tool(
                function_declarations=declarations
            )
        ]

    @staticmethod
    def convert_messages(input_items):

        contents = []
        pending_calls = {}
        response_parts = []

        def flush_responses():

            if response_parts:

                contents.append(
                    types.Content(
                        role="user",
                        parts=list(response_parts),
                    )
                )

                response_parts.clear()

        for item in input_items:

            item_type = item.get("type")

            # Gemini 원본 응답 및 Thought Signature 보존
            if item_type == "gemini_model_content":

                flush_responses()

                content = item["content"]

                if not isinstance(content, types.Content):
                    raise ValueError(
                        "Invalid Gemini model content"
                    )

                contents.append(content)

                for call_id, metadata in (
                    item["calls"].items()
                ):
                    pending_calls[call_id] = metadata

                continue

            # 기존 Agent의 Tool 실행 결과 변환
            if item_type == "function_call_output":

                call_id = item["call_id"]

                metadata = pending_calls.pop(
                    call_id, None
                )

                if metadata is None:
                    raise ValueError(
                        "Unknown function call ID"
                    )

                payload = json.loads(item["output"])

                if not isinstance(payload, dict):
                    payload = {"result": payload}

                kwargs = {
                    "name": metadata["name"],
                    "response": payload,
                }

                if metadata.get("provider_id"):
                    kwargs["id"] = metadata[
                        "provider_id"
                    ]

                response_parts.append(
                    types.Part(
                        function_response=(
                            types.FunctionResponse(
                                **kwargs
                            )
                        )
                    )
                )

                continue

            role = item.get("role")

            if role not in ("user", "assistant"):
                raise ValueError(
                    "Unsupported message type"
                )

            flush_responses()

            text = item.get("content", "")

            if not isinstance(text, str):
                raise ValueError(
                    "Invalid message content"
                )

            contents.append(
                types.Content(
                    role=(
                        "model"
                        if role == "assistant"
                        else "user"
                    ),
                    parts=[
                        types.Part(text=text)
                    ],
                )
            )

        flush_responses()

        if pending_calls:
            raise ValueError(
                "Missing function responses"
            )

        return contents

    @staticmethod
    def parse_response(response):

        if not response.candidates:
            raise RuntimeError(
                "Gemini returned no candidates"
            )

        candidate = response.candidates[0]
        content = candidate.content

        if not content or not content.parts:
            raise RuntimeError(
                "Gemini returned empty content"
            )

        finish_reason = candidate.finish_reason

        reason = (
            getattr(
                finish_reason,
                "value",
                finish_reason,
            )
        )

        if reason != "STOP":
            raise RuntimeError(
                "Gemini response did not finish normally"
            )

        calls = []
        call_metadata = {}
        text_parts = []

        for part in content.parts:

            function_call = part.function_call

            if function_call:

                if not function_call.name:
                    raise RuntimeError(
                        "Function name is missing"
                    )

                call_id = f"call_{uuid4().hex}"

                calls.append(
                    ToolCall(
                        call_id=call_id,
                        name=function_call.name,
                        arguments=json.dumps(
                            dict(
                                function_call.args
                                or {}
                            ),
                            ensure_ascii=False,
                        ),
                    )
                )

                call_metadata[call_id] = {
                    "name": function_call.name,
                    "provider_id": getattr(
                        function_call, "id", None
                    ),
                }

            elif part.text and not part.thought:

                # 내부 추론 텍스트는 답변에서 제외
                text_parts.append(part.text)

        output_items = []

        if calls:

            # 원본 Content를 재구성하지 않고 보존
            output_items.append({
                "type": "gemini_model_content",
                "content": content,
                "calls": call_metadata,
            })

        return LLMResult(
            text="\n".join(text_parts).strip(),
            tool_calls=calls,
            output_items=output_items,
            usage=extract_usage_metadata(response),
        )

    async def generate(
        self,
        instructions,
        input_items,
        tools=None,
    ):

        contents = self.convert_messages(input_items)

        config_kwargs = {
            "system_instruction": instructions,
            "max_output_tokens": (
                self.max_output_tokens
            ),
            "automatic_function_calling": (
                types.AutomaticFunctionCallingConfig(
                    disable=True
                )
            ),
        }

        gemini_tools = self.convert_tools(tools)

        if gemini_tools:

            config_kwargs["tools"] = gemini_tools

        config = types.GenerateContentConfig(
            **config_kwargs
        )

        async def generate_once():

            # 각 시도마다 독립적인 연결 사용
            async with genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(
                    retry_options=types.HttpRetryOptions(
                        attempts=1,
                    )
                ),
            ).aio as client:

                return await client.models.generate_content(
                    model=self.model,
                    contents=contents,
                    config=config,
                )

        response = await run_with_retry(
            generate_once,
            RetryPolicy(
                max_attempts=3,
                total_timeout=self.timeout,
                attempt_timeout=min(
                    10.0,
                    self.timeout,
                ),
            ),
        )

        # 응답 파싱 실패는 재시도 대상에서 제외
        try:
            return self.parse_response(response)

        except (ValueError, RuntimeError):

            raise ProviderFailure(
                "provider_invalid_response"
            ) from None
