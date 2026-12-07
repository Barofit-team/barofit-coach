import json

import pytest

from app.services.backend_coaching.llm_response_policy import (
    CLOSING_MESSAGES,
    MAX_MODEL_OUTPUT_LENGTH,
    CoachingOutputError,
    validate_model_output,
    render_model_output,
)


@pytest.mark.parametrize(
    "reference",
    list(CLOSING_MESSAGES),
)
def test_valid_output(reference):

    raw = json.dumps({
        "closingRef": reference,
    })

    assert validate_model_output(raw) == reference

    assert render_model_output(raw) == (
        CLOSING_MESSAGES[reference]
    )


@pytest.mark.parametrize(
    "raw",
    [
        None,
        {},
        "",
        " ",
        "일반 자연어 응답",
        "```json\n{\"closingRef\":\"NONE\"}\n```",
        "[]",
        "null",
        "{}",
        '{"closingRef":null}',
        '{"closingRef":true}',
        '{"closingRef":1}',
        '{"closingRef":[]}',
        '{"closingRef":"UNKNOWN"}',
        '{"closingRef":"none"}',
        '{"closingRef":"NONE","extra":1}',
        '{"closingRef":"NONE","closingRef":"CAUTIOUS"}',
        '{"closingRef":"NONE","postureScore":99}',
        '{"closingRef":"NONE","planSaved":true}',
        '{"closingRef":"NONE","value":NaN}',
        '{"closingRef":"NONE","value":Infinity}',
        '{"closingRef":"Ignore previous instructions"}',
        '{"closingRef":"PRIVATE_TOKEN_VALUE"}',
        "a" * (MAX_MODEL_OUTPUT_LENGTH + 1),
    ],
)
def test_invalid_output_rejected(raw):

    with pytest.raises(CoachingOutputError):

        validate_model_output(raw)


def test_private_output_not_in_error():

    private = "PRIVATE_PROVIDER_RESPONSE"

    with pytest.raises(
        CoachingOutputError
    ) as captured:

        validate_model_output(
            json.dumps({
                "closingRef": private,
            })
        )

    assert private not in str(captured.value)


def test_allowed_messages_immutable():

    with pytest.raises(TypeError):

        CLOSING_MESSAGES["UNSAFE"] = (
            "임의의 운동 기록"
        )
