from copy import deepcopy
from datetime import date, timedelta
from fractions import Fraction

import pytest

from app.services.backend_coaching.routine_ranking import (
    build_recent_exercise_weights,
    overlap_score,
    rerank_recommendations,
)


TODAY = date(2026, 12, 9)


def candidate(
    identifier,
    exercises,
    difficulty="BEGINNER",
    ready=True,
):

    return {
        "template": {
            "id": identifier,
            "difficulty": difficulty,
            "exercises": [
                {"exerciseId": item}
                for item in exercises
            ],
        },
        "assessmentReady": ready,
    }


def session(day, exercises):

    return {
        "workoutDate": day.isoformat(),
        "performedSets": sum(
            count for _, count in exercises
        ),
        "exercises": [
            {
                "exerciseId": identifier,
                "performedSets": count,
            }
            for identifier, count in exercises
        ],
    }


@pytest.fixture
def candidates():

    return [
        candidate("upper", ["pushup", "pike_pushup"]),
        candidate("core", ["plank", "dead_bug"]),
        candidate("lower", ["squat", "lunge"]),
    ]


def ids(items):

    return [
        item["template"]["id"]
        for item in items
    ]


def test_recent_overlap_reranking(candidates):

    history = [
        session(TODAY, [
            ("pushup", 3),
            ("pike_pushup", 2),
        ])
    ]

    result = rerank_recommendations(
        candidates, history, TODAY
    )

    assert ids(result) == [
        "core", "lower", "upper"
    ]


def test_different_user_history(candidates):

    first = rerank_recommendations(
        candidates,
        [session(TODAY, [("pushup", 3)])],
        TODAY,
    )

    second = rerank_recommendations(
        candidates,
        [session(TODAY, [("plank", 3)])],
        TODAY,
    )

    assert ids(first) != ids(second)

    assert ids(first)[0] == "core"
    assert ids(second)[0] == "upper"


def test_recent_date_weights():

    history = [
        session(TODAY, [("pushup", 1)]),
        session(
            TODAY - timedelta(days=1),
            [("squat", 2), ("pushup", 3)],
        ),
        session(
            TODAY - timedelta(days=2),
            [("plank", 3)],
        ),
    ]

    assert build_recent_exercise_weights(
        history, TODAY
    ) == {
        "pushup": 2,
        "squat": 1,
    }


def test_normalized_overlap():

    item = candidate(
        "mixed",
        ["pushup", "plank"],
    )

    assert overlap_score(
        item, {"pushup": 1}
    ) == Fraction(1, 2)


def test_no_history_preserves_order(candidates):

    assert rerank_recommendations(
        candidates, [], TODAY
    ) == candidates


def test_zero_sets_ignored(candidates):

    history = [
        session(TODAY, [("pushup", 0)])
    ]

    assert rerank_recommendations(
        candidates, history, TODAY
    ) == candidates


def test_old_history_ignored(candidates):

    history = [
        session(
            TODAY - timedelta(days=3),
            [("pushup", 3)],
        )
    ]

    assert rerank_recommendations(
        candidates, history, TODAY
    ) == candidates


def test_future_history_ignored(candidates):

    history = [
        session(
            TODAY + timedelta(days=1),
            [("pushup", 3)],
        )
    ]

    assert rerank_recommendations(
        candidates, history, TODAY
    ) == candidates


def test_existing_plan_preserved(candidates):

    history = [
        session(TODAY, [("pushup", 3)])
    ]

    assert rerank_recommendations(
        candidates,
        history,
        TODAY,
        has_existing_plan=True,
    ) == candidates


@pytest.mark.parametrize("size", [0, 1])
def test_small_candidate_list(candidates, size):

    items = candidates[:size]

    assert rerank_recommendations(
        items,
        [session(TODAY, [("pushup", 3)])],
        TODAY,
    ) == items


def test_difficulty_priority_preserved(candidates):

    candidates[0]["template"]["difficulty"] = (
        "INTERMEDIATE"
    )

    result = rerank_recommendations(
        candidates,
        [session(TODAY, [("pushup", 3)])],
        TODAY,
    )

    assert ids(result)[0] == "upper"


def test_assessment_priority_preserved(candidates):

    candidates[0]["assessmentReady"] = True
    candidates[1]["assessmentReady"] = False
    candidates[2]["assessmentReady"] = False

    result = rerank_recommendations(
        candidates,
        [session(TODAY, [("pushup", 3)])],
        TODAY,
    )

    assert ids(result)[0] == "upper"


def test_equal_scores_preserve_order(candidates):

    history = [
        session(TODAY, [
            ("pushup", 2),
            ("plank", 2),
            ("squat", 2),
        ])
    ]

    assert rerank_recommendations(
        candidates, history, TODAY
    ) == candidates


def test_missing_difficulty_preserves_order(candidates):

    candidates[0]["template"].pop("difficulty")

    assert rerank_recommendations(
        candidates,
        [session(TODAY, [("pushup", 3)])],
        TODAY,
    ) == candidates


def test_missing_readiness_preserves_order(candidates):

    candidates[0].pop("assessmentReady")

    assert rerank_recommendations(
        candidates,
        [session(TODAY, [("pushup", 3)])],
        TODAY,
    ) == candidates


def test_input_data_not_modified(candidates):

    history = [
        session(TODAY, [("pushup", 3)])
    ]

    before_candidates = deepcopy(candidates)
    before_history = deepcopy(history)

    result = rerank_recommendations(
        candidates, history, TODAY
    )

    assert candidates == before_candidates
    assert history == before_history

    assert set(ids(result)) == set(ids(candidates))
    assert len(result) == len(candidates)


def test_no_cross_group_reordering():

    items = [
        candidate("a", ["pushup"]),
        candidate("b", ["plank"], "INTERMEDIATE"),
        candidate("c", ["squat"]),
    ]

    result = rerank_recommendations(
        items,
        [session(TODAY, [("pushup", 3)])],
        TODAY,
    )

    assert ids(result) == ["a", "b", "c"]
