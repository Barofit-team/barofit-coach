from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    StringConstraints,
    field_validator,
)

from app.schemas.backend_enums import (
    MeasurementType,
    RoutineCategory,
    Equipment,
    AssessmentStatus,
)


ExerciseId = Annotated[
    str,
    StringConstraints(
        min_length=1,
        max_length=128,
    ),
]

ExerciseName = Annotated[
    str,
    StringConstraints(
        min_length=1,
        max_length=200,
    ),
]


class ExerciseSummaryResponse(BaseModel):

    model_config = ConfigDict(
        extra="ignore",
        strict=True,
    )

    id: ExerciseId

    name: ExerciseName

    measurementType: MeasurementType

    description: str | None

    category: RoutineCategory

    equipment: Equipment

    assessmentStatus: AssessmentStatus

    @field_validator("id", "name")
    @classmethod
    def validate_text(cls, value):

        # 빈 문자열 및 제어문자 차단
        if not value.strip():

            raise ValueError(
                "Empty exercise field"
            )

        if any(
            ord(char) < 32 or ord(char) == 127
            for char in value
        ):

            raise ValueError(
                "Invalid exercise field"
            )

        return value
