from copy import deepcopy
from fractions import Fraction
from itertools import product
from math import ceil
from time import perf_counter_ns
from statistics import mean, median

import argparse
import json
from pathlib import Path

from app.services.backend_coaching.posture_trend import (
    analyze_posture_trends,
)

from tests.unit.test_posture_trend import (
    make_reports,
    exercise,
    posture_item,
    set_warning,
)


SCORE_VALUES = (
    0, 20, 40, 60, 70,
    75, 80, 90, 100,
)

TOLERANCE = 1e-9


def calculate_reference(values):

    # 분석 엔진과 독립적으로 참조값 계산
    previous = (
        Fraction(values[0])
        + Fraction(values[1])
    ) / 2

    recent = (
        Fraction(values[2])
        + Fraction(values[3])
    ) / 2

    return previous, recent, recent - previous


def reference_direction(delta):

    if delta >= 5:
        return "INCREASED"

    if delta <= -5:
        return "DECREASED"

    return "STABLE"


def first_trend(reports):

    result = analyze_posture_trends({
        "reports": reports,
    })

    return result["exerciseTrends"][0]


def close(actual, expected):

    return abs(
        actual - float(expected)
    ) <= TOLERANCE


def percentage(count, total):

    return round(
        100 * count / total,
        6,
    ) if total else 0.0


def latency_summary(values):

    ordered = sorted(values)

    index = max(
        0,
        ceil(len(ordered) * 0.95) - 1,
    )

    return {
        "meanMs": round(mean(values), 6),
        "medianMs": round(median(values), 6),
        "p95Ms": round(ordered[index], 6),
        "maxMs": round(max(values), 6),
    }


def evaluate_scores():

    total = 0
    valid = 0
    correct = 0
    direction_correct = 0
    preserved = 0

    errors = []
    timings = []

    expected_distribution = {
        "INCREASED": 0,
        "DECREASED": 0,
        "STABLE": 0,
    }

    for scores in product(
        SCORE_VALUES,
        repeat=4,
    ):

        reports = make_reports(scores)

        original = deepcopy(reports)

        previous, recent, delta = (
            calculate_reference(scores)
        )

        expected_direction = (
            reference_direction(delta)
        )

        expected_distribution[
            expected_direction
        ] += 1

        started = perf_counter_ns()

        trend = first_trend(reports)

        elapsed = perf_counter_ns() - started

        timings.append(
            elapsed / 1_000_000
        )

        total += 1

        score = trend["scoreTrend"]

        if reports == original:
            preserved += 1

        if score is None:
            continue

        valid += 1

        errors.append(
            abs(
                score["delta"] - float(delta)
            )
        )

        if (
            close(
                score["previousAverage"],
                previous,
            )
            and close(
                score["recentAverage"],
                recent,
            )
            and close(
                score["delta"],
                delta,
            )
        ):
            correct += 1

        if score["direction"] == (
            expected_direction
        ):
            direction_correct += 1

    return {
        "totalCases": total,
        "validComparisons": valid,
        "correctCalculations": correct,
        "correctDirections": direction_correct,
        "preservedInputs": preserved,
        "scoreMAE": (
            round(mean(errors), 9)
            if errors else None
        ),
        "validComparisonRate": percentage(
            valid, total
        ),
        "calculationAgreement": percentage(
            correct, total
        ),
        "directionAgreement": percentage(
            direction_correct, total
        ),
        "dataPreservationRate": percentage(
            preserved, total
        ),
        "referenceDistribution": (
            expected_distribution
        ),
        "processingLatency": latency_summary(
            timings
        ),
    }


def evaluate_warning_rates():

    # 유효 평가량이 다른 6가지 평가 상태
    states = (
        (0, 5),
        (1, 5),
        (4, 5),
        (0, 20),
        (5, 20),
        (15, 20),
    )

    total = 0
    valid = 0
    correct = 0
    direction_correct = 0

    errors = []

    for observations in product(
        states,
        repeat=4,
    ):

        reports = make_reports()

        for report, (warning, evaluated) in zip(
            reports,
            observations,
            strict=True,
        ):

            set_warning(
                report,
                warning,
                evaluated,
            )

        # 가중 경고율의 독립 참조값
        previous = Fraction(
            sum(w for w, _ in observations[:2])
            * 100,
            sum(e for _, e in observations[:2]),
        )

        recent = Fraction(
            sum(w for w, _ in observations[2:])
            * 100,
            sum(e for _, e in observations[2:]),
        )

        delta = recent - previous

        expected_direction = (
            reference_direction(delta)
        )

        result = first_trend(
            reports
        )["warningTrends"]

        total += 1

        if len(result) != 1:
            continue

        valid += 1

        trend = result[0]

        # API 표시값의 소수점 둘째 자리 반올림 고려
        error = abs(
            trend["deltaPercentagePoints"]
            - float(delta)
        )

        errors.append(error)

        if all([
            abs(
                trend["previousRate"]
                - float(previous)
            ) <= 0.005000001,
            abs(
                trend["recentRate"]
                - float(recent)
            ) <= 0.005000001,
            error <= 0.005000001,
        ]):
            correct += 1

        if trend["direction"] == (
            expected_direction
        ):
            direction_correct += 1

    return {
        "totalCases": total,
        "validComparisons": valid,
        "correctCalculations": correct,
        "correctDirections": direction_correct,
        "warningRateMAE": (
            round(mean(errors), 9)
            if errors else None
        ),
        "maximumAbsoluteError": (
            round(max(errors), 9)
            if errors else None
        ),
        "calculationAgreement": percentage(
            correct, total
        ),
        "directionAgreement": percentage(
            direction_correct, total
        ),
        "roundingTolerance": 0.005000001,
    }


def evaluate_performance():

    values = (0, 5, 10, 20, 30)

    total = 0
    correct = 0

    errors = []

    for repetitions in product(
        values,
        repeat=4,
    ):

        reports = make_reports()

        for entry, reps in zip(
            reports,
            repetitions,
            strict=True,
        ):

            exercise(entry)[
                "actualReps"
            ] = reps

        previous, recent, delta = (
            calculate_reference(repetitions)
        )

        trend = first_trend(
            reports
        )["performanceTrend"]["actualReps"]

        total += 1

        errors.append(
            abs(
                trend["delta"] - float(delta)
            )
        )

        if (
            close(
                trend["previousAverage"],
                previous,
            )
            and close(
                trend["recentAverage"],
                recent,
            )
            and close(
                trend["delta"],
                delta,
            )
        ):
            correct += 1

    return {
        "totalCases": total,
        "correctCalculations": correct,
        "performanceMAE": round(
            mean(errors), 9
        ),
        "calculationAgreement": percentage(
            correct, total
        ),
    }


def evaluate_incompatible_records():

    scenarios = (
        "engine_changed",
        "item_changed",
        "unit_changed",
        "missing_item",
        "duplicate_item",
        "unevaluated_item",
        "missing_score",
        "invalid_score",
        "same_date",
        "duplicate_session",
    )

    outcomes = {
        scenario: {
            "total": 0,
            "rejected": 0,
        }
        for scenario in scenarios
    }

    for scenario in scenarios:

        for index in range(4):

            reports = make_reports()

            entry = reports[index]

            item = posture_item(entry)

            if scenario == "engine_changed":

                item["engineVersion"] = (
                    "synthetic-v2"
                )

            elif scenario == "item_changed":

                item["itemId"] = "other"

            elif scenario == "unit_changed":

                item["aggregationBasis"] = "time"
                item["unit"] = "seconds"

            elif scenario == "missing_item":

                entry["report"][
                    "postureSummary"
                ]["postureItems"].clear()

            elif scenario == "duplicate_item":

                entry["report"][
                    "postureSummary"
                ]["postureItems"].append(
                    deepcopy(item)
                )

            elif scenario == "unevaluated_item":

                item.update({
                    "compliant": 0,
                    "warning": 0,
                    "evaluated": 0,
                    "compliancePct": None,
                })

            elif scenario == "missing_score":

                exercise(entry)[
                    "postureScore"
                ] = None

            elif scenario == "invalid_score":

                exercise(entry)[
                    "postureScore"
                ] = 101

            elif scenario == "same_date":

                entry["workoutDate"] = (
                    reports[
                        (index + 1) % 4
                    ]["workoutDate"]
                )

            elif scenario == "duplicate_session":

                entry["report"]["sessionId"] = (
                    reports[
                        (index + 1) % 4
                    ]["report"]["sessionId"]
                )

            result = first_trend(reports)

            outcomes[scenario]["total"] += 1

            if result["scoreTrend"] is None:

                outcomes[scenario]["rejected"] += 1

    total = sum(
        item["total"]
        for item in outcomes.values()
    )

    rejected = sum(
        item["rejected"]
        for item in outcomes.values()
    )

    return {
        "totalCases": total,
        "rejectedCases": rejected,
        "rejectionRate": percentage(
            rejected, total
        ),
        "scenarioResults": outcomes,
    }


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--output",
        type=Path,
        default=None,
    )

    args = parser.parse_args()

    result = {
        "evaluationType": (
            "synthetic_deterministic_validation"
        ),
        "scoreEvaluation": evaluate_scores(),
        "warningEvaluation": (
            evaluate_warning_rates()
        ),
        "performanceEvaluation": (
            evaluate_performance()
        ),
        "incompatibleEvaluation": (
            evaluate_incompatible_records()
        ),
    }

    result["totalEvaluationCases"] = sum(
        result[key]["totalCases"]
        for key in (
            "scoreEvaluation",
            "warningEvaluation",
            "performanceEvaluation",
            "incompatibleEvaluation",
        )
    )

    output = json.dumps(
        result,
        ensure_ascii=False,
        indent=2,
    )

    print(output)

    if args.output:

        args.output.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        args.output.write_text(
            output + "\n",
            encoding="utf-8",
        )

        print(
            f"Evaluation saved: {args.output}"
        )

    score = result["scoreEvaluation"]
    warning = result["warningEvaluation"]
    performance = result["performanceEvaluation"]
    incompatible = result["incompatibleEvaluation"]

    assert score["calculationAgreement"] == 100
    assert score["directionAgreement"] == 100
    assert score["validComparisonRate"] == 100
    assert score["dataPreservationRate"] == 100

    assert warning["calculationAgreement"] == 100
    assert warning["directionAgreement"] == 100

    assert performance["calculationAgreement"] == 100

    assert incompatible["rejectionRate"] == 100

    print("[PASS] All evaluation criteria satisfied")


if __name__ == "__main__":

    main()
