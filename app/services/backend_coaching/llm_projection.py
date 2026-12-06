from types import MappingProxyType

from app.services.backend_coaching.llm_validation import (
    ProjectionError,
    reject,
    require_object,
    require_field,
    require_list,
    require_bool,
    require_integer,
    require_number,
    require_enum,
    require_date,
    require_internal_identifier,
    validate_source,
)


GOALS = frozenset({
    "WEIGHT_LOSS",
    "STRENGTH",
    "ENDURANCE",
    "POSTURE",
    "HABIT",
})

EXPERIENCE_LEVELS = frozenset({
    "NOVICE",
    "BEGINNER",
    "INTERMEDIATE",
    "ADVANCED",
})

COACHING_STYLES = frozenset({
    "FRIENDLY",
    "CALM",
    "SPARTA",
    "ANALYTICAL",
})

ROUTINE_CATEGORIES = frozenset({
    "FULL_BODY",
    "LOWER_BODY",
    "UPPER_BODY",
    "BACK",
    "CORE",
    "CARDIO",
})

DIFFICULTIES = frozenset({
    "BEGINNER",
    "INTERMEDIATE",
    "ADVANCED",
})


def project_profile(profile):

    require_object(profile)

    # 개인 식별 정보와 불편 부위 정보는 기본 제외
    return {
        "goal": require_enum(
            require_field(profile, "goal"),
            GOALS,
        ),
        "experienceLevel": require_enum(
            require_field(profile, "experienceLevel"),
            EXPERIENCE_LEVELS,
        ),
        "weeklyWorkoutDays": require_integer(
            require_field(profile, "weeklyWorkoutDays"),
            minimum=2,
            maximum=6,
        ),
        "coachingStyle": require_enum(
            require_field(profile, "coachingStyle"),
            COACHING_STYLES,
        ),
    }


def project_recommendation(item, index):

    require_object(item)

    template = require_object(
        require_field(item, "template")
    )

    exercises = require_list(
        require_field(template, "exercises"),
        maximum=100,
    )

    if not exercises:
        reject()

    for exercise in exercises:
        require_object(exercise)

    result = {
        "candidateRef": index,
        "category": require_enum(
            require_field(template, "category"),
            ROUTINE_CATEGORIES,
        ),
        "exerciseCount": len(exercises),
        "estimatedKcal": require_number(
            require_field(item, "estimatedKcal"),
            maximum=100_000,
            nullable=True,
        ),
        "calorieIsEstimate": True,
        "assessmentReady": require_bool(
            require_field(item, "assessmentReady")
        ),
    }

    if "difficulty" in template:

        result["difficulty"] = require_enum(
            template["difficulty"],
            DIFFICULTIES,
        )

    return result


def project_tomorrow(payload):

    onboarded = require_bool(
        require_field(payload, "isOnboarded")
    )

    result = {
        "date": require_date(
            require_field(payload, "date")
        ),
        "isOnboarded": onboarded,
        "planSaved": False,
        "recommendations": [],
    }

    if not onboarded:
        return result

    result["profile"] = project_profile(
        require_field(payload, "profile")
    )

    existing = require_object(
        require_field(payload, "existingPlan")
    )

    has_plan = require_bool(
        require_field(existing, "hasPlan")
    )

    if require_date(
        require_field(existing, "date")
    ) != result["date"]:
        reject()

    result["hasExistingPlan"] = has_plan

    result["historyStart"] = require_date(
        require_field(payload, "historyStart")
    )

    result["historyEnd"] = require_date(
        require_field(payload, "historyEnd")
    )

    if result["historyStart"] > result["historyEnd"]:
        reject()

    if result["historyEnd"] >= result["date"]:
        reject()

    result["recentPerformedSessions"] = require_integer(
        require_field(
            payload,
            "recentPerformedSessions",
        ),
        maximum=1000,
    )

    recommendations = require_list(
        require_field(payload, "recommendations"),
        maximum=3,
    )

    result["recommendations"] = [
        project_recommendation(item, index)
        for index, item in enumerate(
            recommendations,
            start=1,
        )
    ]

    return result


def project_posture(payload):

    # 실제 식별자를 출력하지 않고 임시 참조 번호 부여
    exercise_refs = {}
    item_refs = {}

    def exercise_ref(raw):

        identifier = require_internal_identifier(raw)

        if identifier not in exercise_refs:

            exercise_refs[identifier] = (
                len(exercise_refs) + 1
            )

        return exercise_refs[identifier]

    def item_ref(raw):

        identifier = require_internal_identifier(raw)

        if identifier not in item_refs:

            item_refs[identifier] = (
                len(item_refs) + 1
            )

        return item_refs[identifier]

    start = require_date(
        require_field(payload, "historyStart")
    )

    end = require_date(
        require_field(payload, "historyEnd")
    )

    if start > end:
        reject()

    eligible = require_integer(
        require_field(payload, "eligibleSessions"),
        maximum=1000,
    )

    selected = require_integer(
        require_field(payload, "selectedSessions"),
        maximum=3,
    )

    available = require_integer(
        require_field(payload, "availableReports"),
        maximum=3,
    )

    missing = require_integer(
        require_field(payload, "missingReports"),
        maximum=3,
    )

    if selected > eligible:
        reject()

    if available + missing != selected:
        reject()

    evaluations = []

    for item in require_list(
        require_field(payload, "evaluations"),
        maximum=300,
    ):

        workout_date = require_date(
            require_field(item, "workoutDate")
        )

        if not start <= workout_date <= end:
            reject()

        evaluations.append({
            "exerciseRef": exercise_ref(
                require_field(item, "exerciseId")
            ),
            "workoutDate": workout_date,
            "postureScore": require_number(
                require_field(item, "postureScore"),
                maximum=100,
                nullable=True,
            ),
            "completedSets": require_integer(
                require_field(item, "completedSets"),
                minimum=1,
                maximum=100,
            ),
        })

    scored = [
        item for item in evaluations
        if item["postureScore"] is not None
    ]

    lowest = min(
        scored,
        key=lambda item: item["postureScore"],
        default=None,
    )

    repeated_warnings = []

    for item in require_list(
        require_field(payload, "repeatedWarningItems"),
        maximum=2000,
    ):

        basis = require_enum(
            require_field(item, "aggregationBasis"),
            {"repetition", "time"},
        )

        unit = require_enum(
            require_field(item, "unit"),
            {"repetitions", "seconds"},
        )

        # 반복 횟수와 시간 단위 혼용 방지
        if (basis, unit) not in {
            ("repetition", "repetitions"),
            ("time", "seconds"),
        }:
            reject()

        affected = require_integer(
            require_field(item, "affectedSessions"),
            minimum=2,
            maximum=3,
        )

        if affected > available:
            reject()

        observations = []

        for observation in require_list(
            require_field(item, "observations"),
            maximum=6000,
        ):

            warning = require_number(
                require_field(observation, "warning")
            )

            evaluated = require_number(
                require_field(observation, "evaluated")
            )

            if evaluated <= 0 or warning <= 0:
                reject()

            if warning > evaluated:
                reject()

            compliance = require_number(
                require_field(
                    observation,
                    "compliancePct",
                ),
                maximum=100,
            )

            workout_date = require_date(
                require_field(
                    observation,
                    "workoutDate",
                )
            )

            if not start <= workout_date <= end:
                reject()

            observations.append({
                "workoutDate": workout_date,
                "warning": warning,
                "evaluated": evaluated,
                "compliancePct": compliance,
            })

        if len(observations) < affected:
            reject()

        repeated_warnings.append({
            "exerciseRef": exercise_ref(
                require_field(item, "exerciseId")
            ),
            "itemRef": item_ref(
                require_field(item, "itemId")
            ),
            "aggregationBasis": basis,
            "unit": unit,
            "affectedSessions": affected,
            "observations": observations,
        })

    return {
        "historyStart": start,
        "historyEnd": end,
        "eligibleSessions": eligible,
        "selectedSessions": selected,
        "availableReports": available,
        "missingReports": missing,
        "evaluations": evaluations,
        "lowestObservedScore": lowest,
        "scoredExerciseObservations": len(scored),
        "unscoredExerciseObservations": (
            len(evaluations) - len(scored)
        ),
        "repeatedWarningItems": repeated_warnings,
        "exerciseLabelsVerified": False,
        "postureItemLabelsVerified": False,
    }


def project_weekly(payload):

    onboarded = require_bool(
        require_field(payload, "isOnboarded")
    )

    result = {
        "isOnboarded": onboarded,
        "planSaved": False,
        "suggestedDates": [],
    }

    if not onboarded:
        return result

    result["profile"] = project_profile(
        require_field(payload, "profile")
    )

    result["weekStart"] = require_date(
        require_field(payload, "weekStart")
    )

    result["weeklyGoal"] = require_integer(
        require_field(payload, "weeklyGoal"),
        minimum=2,
        maximum=6,
    )

    result["completedCount"] = require_integer(
        require_field(payload, "completedCount"),
        maximum=7,
    )

    result["remainingGoal"] = require_integer(
        require_field(payload, "remainingGoal"),
        maximum=6,
    )

    expected_remaining = max(
        0,
        result["weeklyGoal"] - result["completedCount"],
    )

    if result["remainingGoal"] != expected_remaining:
        reject()

    consistent = require_bool(
        require_field(
            payload,
            "completedDatesConsistent",
        )
    )

    result["completedDatesConsistent"] = consistent

    # 프로필과 Routine의 운동 목표를 다시 비교
    goal_consistent = (
        result["profile"]["weeklyWorkoutDays"]
        == result["weeklyGoal"]
    )

    if "weeklyGoalConsistent" in payload:

        declared = require_bool(
            payload["weeklyGoalConsistent"]
        )

        if declared != goal_consistent:
            reject()

    result["weeklyGoalConsistent"] = goal_consistent

    for field in [
        "existingPlanDates",
        "suggestedDates",
    ]:

        dates = [
            require_date(value)
            for value in require_list(
                require_field(payload, field),
                maximum=7,
            )
        ]

        if len(dates) != len(set(dates)):
            reject()

        result[field] = dates

    if set(result["existingPlanDates"]) & set(
        result["suggestedDates"]
    ):
        reject()

    if (
        not consistent or not goal_consistent
    ) and result["suggestedDates"]:
        reject()

    result["remainingUnscheduledDays"] = require_integer(
        require_field(
            payload,
            "remainingUnscheduledDays",
        ),
        maximum=6,
    )

    progress = require_object(
        require_field(payload, "progress")
    )

    analytics = require_object(
        require_field(progress, "analytics")
    )

    # Analytics 집계와 운동 완료 일수는 분리
    result["analytics"] = {
        "sessionCount": require_integer(
            require_field(analytics, "sessionCount")
        ),
        "aggregationMayBeDelayed": require_bool(
            require_field(
                analytics,
                "aggregationMayBeDelayed",
            )
        ),
    }

    for field in [
        "totalDurationSeconds",
        "totalReps",
    ]:

        if field in analytics:

            result["analytics"][field] = require_integer(
                analytics[field],
                maximum=10_000_000,
            )

    return result


PROJECTORS = MappingProxyType({
    "get_tomorrow_coaching": project_tomorrow,
    "get_posture_coaching": project_posture,
    "get_weekly_coaching": project_weekly,
})


def project_for_llm(tool_name, payload):

    if type(tool_name) is not str:
        reject()

    if tool_name not in PROJECTORS:

        raise ProjectionError(
            "Unsupported LLM projection tool"
        )

    validate_source(payload)

    projected = PROJECTORS[tool_name](payload)

    return {
        "schemaVersion": "1.0",
        "task": tool_name,
        "data": projected,
    }
