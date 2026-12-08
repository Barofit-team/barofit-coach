import json
import math


MAX_JSON_DEPTH = 32
MAX_JSON_NODES = 100000
MAX_JSON_INTEGER_BITS = 64


def reject_duplicate_keys(pairs):

    result = {}

    for key, value in pairs:

        if key in result:

            raise ValueError("Duplicate JSON key")

        result[key] = value

    return result


def reject_constant(value):

    raise ValueError("Invalid JSON numeric constant")


def validate_json_value(value):

    # 반복문 기반 검사로 과도한 재귀 방지
    stack = [(value, 0)]
    nodes = 0

    while stack:

        current, depth = stack.pop()

        nodes += 1

        if nodes > MAX_JSON_NODES:

            raise ValueError("JSON node limit exceeded")

        if depth > MAX_JSON_DEPTH:

            raise ValueError("JSON depth limit exceeded")

        if current is None or type(current) is bool:

            continue

        if type(current) is int:

            if current.bit_length() > MAX_JSON_INTEGER_BITS:

                raise ValueError("JSON integer limit exceeded")

            continue

        if type(current) is float:

            if not math.isfinite(current):

                raise ValueError("Non-finite JSON number")

            continue

        if type(current) is str:

            continue

        if type(current) is list:

            if len(current) > MAX_JSON_NODES - nodes:

                raise ValueError("JSON array limit exceeded")

            stack.extend(
                (item, depth + 1)
                for item in current
            )

            continue

        if type(current) is dict:

            if len(current) > MAX_JSON_NODES - nodes:

                raise ValueError("JSON object limit exceeded")

            for key, item in current.items():

                if type(key) is not str:

                    raise ValueError("Invalid JSON object key")

                stack.append((item, depth + 1))

            continue

        raise ValueError("Unsupported JSON value")

    return value


def strict_json_loads(text):

    if type(text) is not str:

        raise ValueError("JSON text required")

    payload = json.loads(
        text,
        object_pairs_hook=reject_duplicate_keys,
        parse_constant=reject_constant,
    )

    return validate_json_value(payload)
