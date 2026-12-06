from datetime import date, timedelta
from typing import Annotated, Literal

from pydantic import (
    Field,
    AfterValidator,
    model_validator,
)

from app.schemas.backend_routine_detail import (
    BackendModel,
    UUIDText,
    RoutineDetailResponse,
    RoutineExerciseResponse,
)


def validate_iso_date(value):

    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("Invalid ISO date")

    return value


ISODate = Annotated[
    str,
    AfterValidator(validate_iso_date),
]


class WorkoutPlanStep(BackendModel):

    type: Literal["EXERCISE", "REST"]

    exercise: RoutineExerciseResponse | None

    restSeconds: int | None = Field(ge=0)

    @model_validator(mode="after")
    def validate_step(self):

        if self.type == "EXERCISE":

            if (
                self.exercise is None
                or self.restSeconds is not None
            ):
                raise ValueError(
                    "Invalid exercise step"
                )

        elif (
            self.exercise is not None
            or self.restSeconds is None
        ):
            raise ValueError("Invalid rest step")

        return self


class WorkoutPlanDay(BackendModel):

    date: ISODate

    planId: UUIDText | None

    routine: RoutineDetailResponse | None

    steps: list[WorkoutPlanStep] = Field(
        max_length=199,
    )

    estimatedMinutes: int | None = Field(ge=0)

    estimatedKcal: int | None = Field(ge=0)

    @model_validator(mode="after")
    def validate_day(self):

        # 운동 계획이 없는 날짜 처리
        if self.planId is None:

            if (
                self.routine is not None
                or self.steps
                or self.estimatedMinutes is not None
                or self.estimatedKcal is not None
            ):
                raise ValueError(
                    "Invalid unassigned workout day"
                )

            return self

        if (
            self.routine is None
            or self.estimatedMinutes is None
        ):
            raise ValueError(
                "Incomplete workout plan"
            )

        exercises = self.routine.exercises

        if len(self.steps) != len(exercises) * 2 - 1:
            raise ValueError(
                "Invalid workout step count"
            )

        for index, step in enumerate(self.steps):

            if index % 2 == 0:

                expected = exercises[index // 2]

                if (
                    step.type != "EXERCISE"
                    or step.exercise != expected
                ):
                    raise ValueError(
                        "Workout exercise mismatch"
                    )

            else:

                if (
                    step.type != "REST"
                    or step.restSeconds
                    != self.routine.interExerciseRestSeconds
                ):
                    raise ValueError(
                        "Workout rest mismatch"
                    )

        return self


class WeeklyWorkoutPlan(BackendModel):

    weekStart: ISODate

    days: list[WorkoutPlanDay] = Field(
        min_length=7,
        max_length=7,
    )

    @model_validator(mode="after")
    def validate_week(self):

        start = date.fromisoformat(self.weekStart)

        if start.weekday() != 0:
            raise ValueError(
                "Week must start on Monday"
            )

        expected = [
            (start + timedelta(days=index)).isoformat()
            for index in range(7)
        ]

        actual = [item.date for item in self.days]

        if actual != expected:
            raise ValueError(
                "Invalid weekly plan dates"
            )

        plan_ids = [
            item.planId
            for item in self.days
            if item.planId is not None
        ]

        if len(plan_ids) != len(set(plan_ids)):
            raise ValueError(
                "Duplicate workout plan ID"
            )

        return self


class WeeklyGoalProgress(BackendModel):

    weekStart: ISODate

    weeklyGoal: int = Field(ge=2, le=6)

    completedCount: int = Field(ge=0, le=7)

    goalProgress: int = Field(ge=0, le=6)

    completedDates: list[ISODate] = Field(
        max_length=7,
    )

    streakWeeks: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_progress(self):

        start = date.fromisoformat(self.weekStart)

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
                "Completed date outside requested week"
            )

        if self.completedCount != len(dates):
            raise ValueError(
                "Completed count mismatch"
            )

        if self.goalProgress != min(
            self.weeklyGoal,
            self.completedCount,
        ):
            raise ValueError(
                "Goal progress mismatch"
            )

        return self
