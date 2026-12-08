import pytest

from app.security.json_safety import (
    strict_json_loads,
    validate_json_value,
    MAX_JSON_DEPTH,
    MAX_JSON_NODES,
)

from app.clients.exceptions import (
    BarofitResponseError,
)

from services.mcp.authenticated_client import (
    decode_mcp_result,
)

from tests.unit.test_authenticated_mcp_response import (
    response,
)


def test_valid_json():

    result = strict_json_loads(
        '{"score":80.5,"evaluated":10}'
    )

    assert result == {
        "score": 80.5,
        "evaluated": 10,
    }


@pytest.mark.parametrize(
    "text",
    [
        '{"score":NaN}',
        '{"score":Infinity}',
        '{"score":-Infinity}',
        '{"score":1e999}',
        '{"score":-1e999}',
        '{"score":80,"score":90}',
        '{"data":{"score":80,"score":90}}',
    ],
)
def test_invalid_json_values(text):

    with pytest.raises(ValueError):

        strict_json_loads(text)


def test_excessive_integer_rejected():

    with pytest.raises(ValueError):

        validate_json_value({
            "count": 2 ** 100,
        })


def test_excessive_depth_rejected():

    value = None

    for _ in range(MAX_JSON_DEPTH + 2):

        value = [value]

    with pytest.raises(ValueError):

        validate_json_value(value)


def test_excessive_nodes_rejected():

    with pytest.raises(ValueError):

        validate_json_value(
            [None] * (MAX_JSON_NODES + 1)
        )


def test_non_string_object_key():

    with pytest.raises(ValueError):

        validate_json_value({
            123: "invalid",
        })


def test_unsupported_python_type():

    with pytest.raises(ValueError):

        validate_json_value({
            "data": object(),
        })


def test_zero_and_null_preserved():

    result = strict_json_loads(
        '{"evaluations":[null,0,0.0]}'
    )

    assert result["evaluations"][0] is None

    assert result["evaluations"][1] == 0

    assert result["evaluations"][2] == 0.0


@pytest.mark.parametrize(
    "number",
    ["1e999", "-1e999"],
)
def test_mcp_numeric_overflow_rejected(number):

    text = (
        '{"ok":true,"data":{"score":'
        + number
        + '}}'
    )

    with pytest.raises(BarofitResponseError):

        decode_mcp_result(response(text))


def test_structured_nonfinite_rejected():

    with pytest.raises(BarofitResponseError):

        decode_mcp_result(
            response(
                structured={
                    "ok": True,
                    "data": {
                        "score": float("inf"),
                    },
                }
            )
        )


def test_structured_invalid_key_rejected():

    with pytest.raises(BarofitResponseError):

        decode_mcp_result(
            response(
                structured={
                    "ok": True,
                    "data": {
                        123: "invalid",
                    },
                }
            )
        )
