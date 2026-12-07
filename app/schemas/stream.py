import json

from typing import Any, Literal


StreamEventType = Literal[
    "start",
    "status",
    "delta",
    "routine_cards",
    "done",
    "error",
]


def encode_sse(
    event: StreamEventType,
    data: dict[str, Any],
) -> str:

    # SSE 이벤트를 UTF-8 JSON 형태로 구성
    allowed = {
        "start",
        "status",
        "delta",
        "routine_cards",
        "done",
        "error",
    }

    if event not in allowed:
        raise ValueError("Unsupported SSE event")

    payload = json.dumps(
        data,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )

    return f"event: {event}\ndata: {payload}\n\n"
