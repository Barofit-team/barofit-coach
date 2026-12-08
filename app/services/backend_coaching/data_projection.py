import math


MAX_DEPTH = 20
MAX_NODES = 20000
MAX_STRING_LENGTH = 2000


# LLM에 전달 가능한 코칭 데이터 필드
ALLOWED_FIELDS = frozenset({
    "isOnboarded",
    "profile",
    "goal",
    "experienceLevel",
    "weeklyWorkoutDays",
    "discomfortAreas",
    "coachingStyle",

    "recommendations",
    "template",
    "assessmentReady",
    "difficulty",
    "category",
    "equipment",
    "measurementType",
    "assessmentStatus",
    "exerciseCount",
    "totalSetCount",
    "exercises",
    "sets",
    "order",
    "targetReps",
    "targetDurationSeconds",
    "timeLimitSeconds",
    "weightKg",
    "restSeconds",
    "interExerciseRestSeconds",
    "estimatedMinutes",
    "estimatedKcal",

    "weekStart",
    "weekEnd",
    "startDate",
    "endDate",
    "days",
    "date",
    "hasPlan",
    "routine",
    "plannedDays",
    "weeklyGoal",
    "completedCount",
    "completedDates",
    "goalProgress",
    "achievementRate",
    "remainingDays",
    "streakWeeks",
    "workoutProgress",
    "completedDays",
    "completedDatesConsistent",

    "status",
    "completed",
    "workoutDate",
    "activeDurationSeconds",
    "restDurationSeconds",
    "plannedSets",
    "performedSets",
    "completedSets",
    "actualReps",
    "actualDurationSeconds",
    "trackingAvailablePct",

    "routineScore",
    "postureScore",
    "scoreCoverage",
    "scoredExercises",
    "plannedExercises",
    "postureSummary",
    "postureItems",
    "aggregationBasis",
    "unit",
    "compliant",
    "warning",
    "unknown",
    "notApplicable",
    "evaluated",
    "compliancePct",
    "totalReps",
    "totalHoldSeconds",
    "totalObservedSeconds",
    "setCount",

    "analytics",
    "source",
    "aggregationMayBeDelayed",
    "sessionCount",
    "totalDurationSeconds",
})


def project_coaching_data(payload):

    nodes = 0

    def project(value, depth):

        nonlocal nodes

        nodes += 1

        if depth > MAX_DEPTH or nodes > MAX_NODES:

            raise ValueError(
                "Coaching data limit exceeded"
            )

        if value is None or type(value) is bool:

            return value

        if type(value) is int:

            return value

        if type(value) is float:

            if not math.isfinite(value):

                raise ValueError(
                    "Invalid coaching numeric value"
                )

            return value

        if type(value) is str:

            if len(value) > MAX_STRING_LENGTH:

                raise ValueError(
                    "Coaching text limit exceeded"
                )

            return value

        if type(value) is list:

            return [
                project(item, depth + 1)
                for item in value
            ]

        if type(value) is dict:

            # 허용된 코칭 정보만 재귀적으로 선별
            return {
                key: project(item, depth + 1)
                for key, item in value.items()
                if key in ALLOWED_FIELDS
            }

        raise ValueError(
            "Unsupported coaching data type"
        )

    return project(payload, 0)
