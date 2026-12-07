from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from pydantic import (
    Field,
    StringConstraints,
    AfterValidator,
    model_validator,
)

from app.schemas.backend_routine_detail import (
    BackendModel,
    UUIDText,
    ShortText,
)

from app.schemas.backend_weekly_plan import ISODate


def validate_timestamp(value):

    parsed = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    if parsed.utcoffset() is None:
        raise ValueError(
            "Timezone-aware timestamp required"
        )

    return value


TimestampText = Annotated[
    str,
    AfterValidator(validate_timestamp),
]

FeedbackCode = Annotated[
    str,
    StringConstraints(
        pattern=r"^[A-Z_]{1,50}$",
    ),
]

NonNegativeInt = Annotated[
    int,
    Field(ge=0),
]


class SnapshotSet(BackendModel):

    id: UUIDText


class SnapshotExercise(BackendModel):

    exerciseId: ShortText

    name: ShortText

    sets: list[SnapshotSet] = Field(
        max_length=100,
    )


class WorkoutSnapshot(BackendModel):

    id: UUIDText

    name: ShortText

    type: Literal["USER", "TEMPLATE"]

    exercises: list[SnapshotExercise] = Field(
        min_length=1,
        max_length=100,
    )

    @model_validator(mode="after")
    def validate_set_ids(self):

        ids = [
            target.id
            for exercise in self.exercises
            for target in exercise.sets
        ]

        if len(ids) != len(set(ids)):
            raise ValueError(
                "Duplicate planned set ID"
            )

        return self


class WorkoutSetResult(BackendModel):

    routineSetId: UUIDText

    actualReps: int | None = Field(
        ge=0,
        le=10000,
    )

    actualDurationSeconds: int | None = Field(
        ge=0,
    )

    feedbackCodes: list[FeedbackCode] = Field(
        max_length=20,
    )

    errorCounts: dict[
        FeedbackCode,
        NonNegativeInt,
    ] = Field(max_length=20)

    trackingAvailablePct: float | None = Field(
        ge=0,
        le=100,
    )

    completedAt: TimestampText

    @model_validator(mode="after")
    def validate_performance(self):

        if (
            self.actualReps is None
            and self.actualDurationSeconds is None
        ):
            raise ValueError(
                "Missing performance measurements"
            )

        return self


class WorkoutSessionResponse(BackendModel):

    id: UUIDText

    routineId: UUIDText

    routineSnapshot: WorkoutSnapshot

    status: Literal["COMPLETED", "ABANDONED"]

    revision: int = Field(ge=0)

    startedAt: TimestampText

    endedAt: TimestampText

    activeDurationSeconds: int = Field(ge=0)

    restDurationSeconds: int | None = Field(
        default=None,
        ge=0,
    )

    sets: list[WorkoutSetResult] = Field(
        max_length=100,
    )

    @model_validator(mode="after")
    def validate_session(self):

        if self.routineId != self.routineSnapshot.id:
            raise ValueError(
                "Routine snapshot mismatch"
            )

        start = datetime.fromisoformat(
            self.startedAt.replace("Z", "+00:00")
        )

        end = datetime.fromisoformat(
            self.endedAt.replace("Z", "+00:00")
        )

        if start > end:
            raise ValueError(
                "Invalid workout timestamps"
            )

        if (
            self.restDurationSeconds is not None
            and self.restDurationSeconds
            > (end - start).total_seconds()
        ):
            raise ValueError(
                "Invalid workout rest duration"
            )

        allowed = {
            target.id
            for exercise in self.routineSnapshot.exercises
            for target in exercise.sets
        }

        ids = [
            target.routineSetId
            for target in self.sets
        ]

        if len(ids) != len(set(ids)):
            raise ValueError(
                "Duplicate performed set ID"
            )

        if not set(ids).issubset(allowed):
            raise ValueError(
                "Unknown performed set ID"
            )

        return self


class WorkoutHistoryItem(BackendModel):

    session: WorkoutSessionResponse

    completed: bool

    @model_validator(mode="after")
    def validate_completed(self):

        if (
            self.completed
            and self.session.status != "COMPLETED"
        ):
            raise ValueError(
                "Invalid workout completion state"
            )

        return self


class WorkoutWeeklyProgress(BackendModel):

    weekStart: ISODate

    completedDates: list[ISODate] = Field(
        max_length=7,
    )

    @model_validator(mode="after")
    def validate_week(self):

        start = date.fromisoformat(
            self.weekStart
        )

        if start.weekday() != 0:
            raise ValueError(
                "Week must start on Monday"
            )

        end = start + timedelta(days=6)

        dates = [
            date.fromisoformat(value)
            for value in self.completedDates
        ]

        if len(dates) != len(set(dates)):
            raise ValueError(
                "Duplicate completed date"
            )

        if any(
            not start <= value <= end
            for value in dates
        ):
            raise ValueError(
                "Completed date outside week"
            )

        return self
