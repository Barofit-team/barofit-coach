import math

from datetime import date

from app.security.json_safety import (
    validate_json_value,
)


class ProjectionError(ValueError):
    """안전한 코칭 데이터 변환 실패."""


def reject():

    raise ProjectionError(
        "Invalid coaching projection data"
    )


def require_object(value):

    if type(value) is not dict:
        reject()

    return value


def require_field(value, key):

    require_object(value)

    if key not in value:
        reject()

    return value[key]


def require_list(value, maximum=100):

    if type(value) is not list:
        reject()

    if len(value) > maximum:
        reject()

    return value


def require_bool(value):

    if type(value) is not bool:
        reject()

    return value


def require_integer(
    value,
    minimum=0,
    maximum=1_000_000,
):

    if type(value) is not int:
        reject()

    if not minimum <= value <= maximum:
        reject()

    return value


def require_number(
    value,
    minimum=0,
    maximum=1_000_000,
    nullable=False,
):

    if nullable and value is None:
        return None

    if type(value) not in (int, float):
        reject()

    if type(value) is float and not math.isfinite(value):
        reject()

    if not minimum <= value <= maximum:
        reject()

    return value


def require_enum(value, allowed):

    if type(value) is not str:
        reject()

    if value not in allowed:
        reject()

    return value


def require_date(value):

    if type(value) is not str:
        reject()

    try:

        parsed = date.fromisoformat(value)

    except ValueError:

        reject()

    if parsed.isoformat() != value:
        reject()

    return value


def validate_source(payload):

    try:

        validate_json_value(payload)

    except (ValueError, TypeError, RecursionError):

        raise ProjectionError(
            "Invalid coaching source data"
        ) from None

    require_object(payload)

    if payload.get("dataSource") != "backend_contract":
        reject()

    return payload


def require_internal_identifier(value):

    # 내부 참조 연결에만 사용하며 LLM에는 전달하지 않음
    if (
        type(value) is not str
        or not value.strip()
        or len(value) > 200
    ):
        reject()

    return value
