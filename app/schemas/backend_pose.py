from typing import Literal

from pydantic import Field, model_validator

from app.schemas.backend_routine_detail import (
    BackendModel,
    UUIDText,
    ShortText,
)

from app.schemas.backend_report import (
    PostureItem,
    ExerciseCode,
    ItemCode,
    Quantity,
    Count,
)


class PoseSetItem(PostureItem):

    unknown: Quantity

    notApplicable: Quantity

    evaluated: Quantity

    @model_validator(mode="after")
    def validate_evaluation(self):

        if abs(
            self.evaluated
            - self.compliant
            - self.warning
        ) > 0.000001:

            raise ValueError(
                "Invalid evaluated quantity"
            )

        return self


class PoseSummary(BackendModel):

    schemaVersion: Literal["2.0"]

    exercise: ExerciseCode

    engineVersion: ShortText

    count: Count | None = None

    holdSeconds: Quantity | None = None

    observedSeconds: Quantity | None = None

    gapSeconds: Quantity | None = None

    items: dict[ItemCode, dict] = Field(
        max_length=200,
    )


class PoseSetPayload(BackendModel):

    schemaVersion: Literal["2.0"]

    type: Literal["set.completed"]

    exercise: ExerciseCode

    engineVersion: ShortText

    timestampMs: Quantity | None = None

    summary: PoseSummary

    @model_validator(mode="after")
    def validate_contract(self):

        if self.exercise != self.summary.exercise:
            raise ValueError("Pose exercise mismatch")

        if self.engineVersion != self.summary.engineVersion:
            raise ValueError("Pose engine mismatch")

        return self


class StoredPoseSet(BackendModel):

    setId: UUIDText

    exercise: ExerciseCode

    engineVersion: ShortText

    rawResult: str = Field(
        min_length=1,
        max_length=1_000_000,
    )
