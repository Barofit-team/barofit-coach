from typing import Annotated
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    AfterValidator,
    model_validator,
)

from app.schemas.backend_enums import (
    AssessmentStatus,
    Difficulty,
    Equipment,
    MeasurementType,
    RoutineCategory,
    RoutineType,
)


def canonical_uuid(value):

    if str(UUID(value)) != value:
        raise ValueError("Invalid UUID")

    return value


UUIDText = Annotated[
    str,
    AfterValidator(canonical_uuid),
]

ShortText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=200,
    ),
]

SafeText = Annotated[
    str,
    StringConstraints(max_length=2000),
]


class BackendModel(BaseModel):

    model_config = ConfigDict(
        strict=True,
        extra="ignore",
        allow_inf_nan=False,
    )


class RoutineSetResponse(BackendModel):

    id: UUIDText

    order: int = Field(ge=1)

    targetReps: int | None = Field(ge=1)

    targetDurationSeconds: int | None = Field(ge=1)

    weightKg: float | None = Field(ge=0)

    restSeconds: int = Field(ge=0)

    timeLimitSeconds: int | None = Field(ge=1)


class RoutineExerciseResponse(BackendModel):

    id: UUIDText

    exerciseId: ShortText

    name: ShortText

    measurementType: MeasurementType

    order: int = Field(ge=1)

    category: RoutineCategory

    equipment: Equipment

    assessmentStatus: AssessmentStatus

    sets: list[RoutineSetResponse] = Field(
        min_length=1,
        max_length=100,
    )

    @model_validator(mode="after")
    def validate_sets(self):

        ids = [item.id for item in self.sets]
        orders = [item.order for item in self.sets]

        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate set ID")

        if len(orders) != len(set(orders)):
            raise ValueError("Duplicate set order")

        for item in self.sets:

            # 반복 횟수 및 시간 기반 운동 구분
            if self.measurementType == "REPS":

                if (
                    item.targetReps is None
                    or item.targetDurationSeconds is not None
                ):
                    raise ValueError(
                        "Invalid repetition set"
                    )

            elif self.measurementType == "DURATION":

                if (
                    item.targetDurationSeconds is None
                    or item.targetReps is not None
                    or item.timeLimitSeconds is not None
                ):
                    raise ValueError(
                        "Invalid duration set"
                    )

        return self


class RoutineDetailResponse(BackendModel):

    id: UUIDText

    name: ShortText

    difficulty: Difficulty

    type: RoutineType

    templateId: UUIDText | None

    category: RoutineCategory | None

    exercises: list[RoutineExerciseResponse] = Field(
        min_length=1,
        max_length=100,
    )

    interExerciseRestSeconds: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_exercises(self):

        ids = [item.id for item in self.exercises]
        orders = [item.order for item in self.exercises]

        if len(ids) != len(set(ids)):
            raise ValueError(
                "Duplicate routine exercise ID"
            )

        if len(orders) != len(set(orders)):
            raise ValueError(
                "Duplicate routine exercise order"
            )

        return self


class RecommendationResponse(BackendModel):

    template: RoutineDetailResponse

    reason: SafeText

    assessmentReady: bool

    estimatedKcal: int | None = Field(ge=0)

    @model_validator(mode="after")
    def validate_recommendation(self):

        if self.template.type != "TEMPLATE":
            raise ValueError(
                "Recommendation must contain a template"
            )

        if self.template.category is None:
            raise ValueError(
                "Recommendation category is required"
            )

        ready = all(
            exercise.assessmentStatus == "READY"
            for exercise in self.template.exercises
        )

        if self.assessmentReady != ready:
            raise ValueError(
                "Inconsistent assessment readiness"
            )

        return self


class RecommendationResult(BackendModel):

    recommendations: list[RecommendationResponse] = Field(
        max_length=3,
    )

    notice: SafeText

    @model_validator(mode="after")
    def validate_unique_templates(self):

        ids = [
            item.template.id
            for item in self.recommendations
        ]

        if len(ids) != len(set(ids)):
            raise ValueError(
                "Duplicate recommended template"
            )

        return self
