from typing import Annotated

from app.schemas.backend_enums import (
    ExerciseGoal,
    ExperienceLevel,
    DiscomfortArea,
    CoachingStyle,
)
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)


# Enum 문자열의 기본 형식 검증
EnumValue = Annotated[
    str,
    StringConstraints(
        min_length=1,
        max_length=64,
        pattern=r"^[A-Z][A-Z0-9_]*$",
    ),
]


class IdentityProfileResponse(BaseModel):

    model_config = ConfigDict(
        extra="ignore",
        strict=True,
    )

    goal: ExerciseGoal

    experienceLevel: ExperienceLevel

    weeklyWorkoutDays: int = Field(
        ge=2,
        le=6,
    )

    discomfortAreas: list[DiscomfortArea] = Field(
        max_length=32,
    )

    coachingStyle: CoachingStyle

    @model_validator(mode="after")
    def validate_discomfort_areas(self):

        if len(self.discomfortAreas) != len(
            set(self.discomfortAreas)
        ):

            raise ValueError(
                "Duplicate discomfort areas"
            )

        return self


class IdentityMeResponse(BaseModel):

    model_config = ConfigDict(
        extra="ignore",
        strict=True,
    )

    id: str

    role: EnumValue

    isOnboarded: bool

    profile: IdentityProfileResponse | None

    @model_validator(mode="after")
    def validate_account(self):

        # 사용자 UUID 형식 확인
        if str(UUID(self.id)) != self.id:

            raise ValueError(
                "Invalid account identifier"
            )

        if self.role != "USER":

            raise ValueError(
                "Unsupported account role"
            )

        if self.isOnboarded != (
            self.profile is not None
        ):

            raise ValueError(
                "Inconsistent onboarding status"
            )

        return self
