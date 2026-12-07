from typing import Literal


# Identity Service 계약
ExerciseGoal = Literal[
    "WEIGHT_LOSS",
    "STRENGTH",
    "ENDURANCE",
    "POSTURE",
    "HABIT",
]

ExperienceLevel = Literal[
    "NOVICE",
    "BEGINNER",
    "INTERMEDIATE",
    "ADVANCED",
]

DiscomfortArea = Literal[
    "NECK_SHOULDER",
    "ARM_WRIST",
    "BACK",
    "LEG_ANKLE",
]

CoachingStyle = Literal[
    "FRIENDLY",
    "CALM",
    "SPARTA",
    "ANALYTICAL",
]


# Routine Service 계약
AssessmentStatus = Literal[
    "READY",
    "IN_PROGRESS",
    "PLANNED",
]

Difficulty = Literal[
    "BEGINNER",
    "INTERMEDIATE",
    "ADVANCED",
]

Equipment = Literal[
    "NONE",
    "SUPPORT",
    "BAR",
    "WALL",
]

MeasurementType = Literal[
    "REPS",
    "DURATION",
]

RoutineCategory = Literal[
    "FULL_BODY",
    "LOWER_BODY",
    "UPPER_BODY",
    "BACK",
    "CORE",
    "CARDIO",
]

RoutineType = Literal[
    "USER",
    "TEMPLATE",
]
