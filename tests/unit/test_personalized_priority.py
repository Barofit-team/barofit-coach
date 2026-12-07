import json

import pytest

from app.services.backend_coaching.personalized_policy import (
    required_advice_refs,
    resolve_advice_refs,
    render_personalized_output,
    build_personalized_instruction,
)

from app.services.backend_coaching.llm_response_policy import (
    CoachingOutputError,
)


@pytest.mark.parametrize(
    "catalog,selected,expected",
    [
        (
            {
                "GOAL": "목표",
                "ROUTINE_1": "추천",
                "EXPERIENCE": "숙련도",
            },
            ["ROUTINE_1", "EXPERIENCE"],
            ["GOAL", "ROUTINE_1"],
        ),
        (
            {
                "GOAL": "목표",
                "START_GRADUALLY": "점진적 시작",
                "EXPERIENCE": "숙련도",
            },
            ["EXPERIENCE"],
            ["START_GRADUALLY", "GOAL"],
        ),
        (
            {
                "LIMITED_COVERAGE": "분석 범위 제한",
                "REPEATED_WARNING": "반복 경고",
                "REVIEW_SCORE": "점수",
            },
            ["REVIEW_SCORE", "REPEATED_WARNING"],
            ["LIMITED_COVERAGE", "REPEATED_WARNING"],
        ),
        (
            {
                "AVOID_CATCHUP": "무리한 운동 방지",
                "GOAL": "목표",
                "REMAINING_GOAL": "남은 목표",
            },
            ["REMAINING_GOAL"],
            ["AVOID_CATCHUP", "GOAL"],
        ),
        (
            {"GOAL": "목표"},
            [],
            ["GOAL"],
        ),
        (
            {
                "EXPERIENCE": "숙련도",
                "ROUTINE_1": "추천",
            },
            ["ROUTINE_1", "EXPERIENCE"],
            ["ROUTINE_1", "EXPERIENCE"],
        ),
        (
            {},
            [],
            [],
        ),
    ],
)
def test_required_advice_resolution(
    catalog,
    selected,
    expected,
):

    original = dict(catalog)

    result = resolve_advice_refs(
        selected,
        catalog,
    )

    assert result == expected
    assert len(result) <= 2
    assert len(result) == len(set(result))
    assert set(result).issubset(catalog)
    assert catalog == original


def test_required_advice_in_prompt():

    catalog = {
        "GOAL": "목표",
        "EXPERIENCE": "숙련도",
    }

    prompt = build_personalized_instruction(
        catalog
    )

    assert "필수 조언" in prompt
    assert "['GOAL']" in prompt


def test_missing_required_advice_rendered():

    catalog = {
        "GOAL": "운동 목표 반영",
        "EXPERIENCE": "숙련도 반영",
    }

    answer = render_personalized_output(
        json.dumps({
            "adviceRefs": ["EXPERIENCE"],
            "closingRef": "NONE",
        }),
        catalog,
        {},
    )

    assert "운동 목표 반영" in answer
    assert "숙련도 반영" in answer


def test_unknown_reference_still_rejected():

    with pytest.raises(CoachingOutputError):

        render_personalized_output(
            json.dumps({
                "adviceRefs": ["UNKNOWN"],
                "closingRef": "NONE",
            }),
            {"GOAL": "목표"},
            {},
        )


def test_required_advice_only_from_catalog():

    assert required_advice_refs({
        "EXPERIENCE": "숙련도",
    }) == []
