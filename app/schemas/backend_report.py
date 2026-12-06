from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.schemas.backend_routine_detail import (
    BackendModel,
    UUIDText,
    ShortText,
)

from app.schemas.backend_workout import TimestampText


Count = Annotated[int, Field(ge=0)]
Quantity = Annotated[float, Field(ge=0)]
Score = Annotated[float, Field(ge=0, le=100)]

ExerciseCode = Annotated[
    str,
    StringConstraints(
        pattern=r"^[a-z][a-z0-9_-]{0,49}$",
    ),
]

ItemCode = Annotated[
    str,
    StringConstraints(
        pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,99}$",
    ),
]


class PostureItem(BackendModel):

    itemId: ItemCode

    aggregationBasis: Literal["repetition", "time"]

    unit: Literal["repetitions", "seconds"]

    compliant: Quantity

    warning: Quantity

    compliancePct: Score | None

    @model_validator(mode="after")
    def validate_item(self):

        # 평가 방식과 단위의 일치 여부 검증
        expected_unit = (
            "repetitions"
            if self.aggregationBasis == "repetition"
            else "seconds"
        )

        if self.unit != expected_unit:
            raise ValueError("Invalid posture item unit")

        evaluated = self.compliant + self.warning

        if evaluated == 0:

            if self.compliancePct is not None:
                raise ValueError(
                    "Unevaluated item must have null score"
                )

        else:

            expected = (
                100 * self.compliant / evaluated
            )

            if (
                self.compliancePct is None
                or abs(self.compliancePct - expected) > 0.1
            ):
                raise ValueError(
                    "Invalid compliance percentage"
                )

        return self


class PostureSummaryItem(PostureItem):

    exercise: ExerciseCode

    engineVersion: ShortText

    unknown: Quantity

    notApplicable: Quantity

    evaluated: Quantity

    @model_validator(mode="after")
    def validate_evaluated(self):

        if abs(
            self.evaluated
            - self.compliant
            - self.warning
        ) > 0.000001:

            raise ValueError(
                "Invalid evaluated total"
            )

        return self


class SessionPostureSummary(BackendModel):

    sessionId: UUIDText

    setCount: Count

    totalReps: Count

    totalHoldSeconds: Quantity

    totalObservedSeconds: Quantity

    postureItems: list[PostureSummaryItem] = Field(
        max_length=2000,
    )


class ExerciseResult(BackendModel):

    exerciseId: ExerciseCode

    name: ShortText

    plannedSets: Count

    completedSets: Count

    actualReps: Count

    actualDurationSeconds: Count

    postureScore: Score | None

    @model_validator(mode="after")
    def validate_performance(self):

        if self.completedSets > self.plannedSets:
            raise ValueError(
                "Completed sets exceed planned sets"
            )

        if (
            self.completedSets == 0
            and self.postureScore is not None
        ):
            raise ValueError(
                "Unperformed exercise cannot have a score"
            )

        return self


class WorkoutReportResult(BackendModel):

    sessionId: UUIDText

    routineId: UUIDText

    routineName: ShortText

    status: Literal[
        "IN_PROGRESS",
        "COMPLETED",
        "ABANDONED",
        "PAUSED",
    ]

    plannedSets: Count

    completedSets: Count

    totalReps: Count

    activeDurationSeconds: Count

    elapsedSeconds: Count | None

    restSeconds: Count | None

    exercises: list[ExerciseResult] = Field(
        max_length=100,
    )

    routineScore: Score | None

    scoredExercises: Count

    plannedExercises: Count

    postureSummary: SessionPostureSummary

    @model_validator(mode="after")
    def validate_report(self):

        if self.postureSummary.sessionId != self.sessionId:
            raise ValueError("Report session mismatch")

        if self.completedSets > self.plannedSets:
            raise ValueError("Invalid completed sets")

        if self.scoredExercises > self.plannedExercises:
            raise ValueError("Invalid scored exercises")

        if self.plannedSets != sum(
            item.plannedSets for item in self.exercises
        ):
            raise ValueError("Invalid planned set total")

        if self.completedSets != sum(
            item.completedSets for item in self.exercises
        ):
            raise ValueError("Invalid completed set total")

        planned = [
            item for item in self.exercises
            if item.plannedSets > 0
        ]

        scored = [
            item for item in planned
            if item.postureScore is not None
        ]

        if self.plannedExercises != len(planned):
            raise ValueError("Invalid planned exercise total")

        if self.scoredExercises != len(scored):
            raise ValueError("Invalid score coverage")

        if not planned or len(scored) != len(planned):

            if self.routineScore is not None:
                raise ValueError(
                    "Incomplete routine score coverage"
                )

        else:

            expected = sum(
                item.postureScore for item in scored
            ) / len(scored)

            if (
                self.routineScore is None
                or abs(self.routineScore - expected) > 0.1
            ):
                raise ValueError(
                    "Invalid routine score"
                )

        return self


class GeneratedExercise(BackendModel):

    routineExerciseId: UUIDText

    exerciseId: ExerciseCode

    name: ShortText

    performedSets: Count

    actualReps: Count

    actualDurationSeconds: Count

    postureScore: Score | None

    errorCounts: dict[ItemCode, Count] = Field(
        max_length=200,
    )

    postureItems: list[PostureItem] = Field(
        max_length=200,
    )

    @model_validator(mode="after")
    def validate_items(self):

        ids = [item.itemId for item in self.postureItems]

        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate posture item")

        return self


class GeneratedReport(BackendModel):

    sessionId: UUIDText

    routineName: ShortText

    sessionStatus: Literal["COMPLETED", "ABANDONED"]

    performedSets: Count

    plannedSets: Count

    restSeconds: Count | None

    activeDurationSeconds: Count

    elapsedSeconds: Count | None

    routineScore: Score | None

    exercises: list[GeneratedExercise] = Field(
        max_length=100,
    )

    generationMethod: Literal[
        "TEMPLATE_V1",
        "LLM_V1",
    ]

    estimatedKcal: Count | None = None

    @model_validator(mode="after")
    def validate_report(self):

        if not 0 < self.performedSets <= self.plannedSets:
            raise ValueError("Invalid performed sets")

        if self.performedSets != sum(
            item.performedSets for item in self.exercises
        ):
            raise ValueError("Performed set total mismatch")

        ids = [
            item.routineExerciseId
            for item in self.exercises
        ]

        if len(ids) != len(set(ids)):
            raise ValueError(
                "Duplicate generated exercise"
            )

        return self


class ScoreHistoryEntry(BackendModel):

    sessionId: UUIDText

    score: Score

    completedAt: TimestampText


class RecentScoreTrend(BackendModel):

    weeklyWorkoutCount: Count

    recentScores: list[ScoreHistoryEntry] = Field(
        max_length=30,
    )
