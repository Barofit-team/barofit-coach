from pydantic import BaseModel, ConfigDict, Field


class RoutineCard(BaseModel):
    # 프론트엔드 루틴 카드 응답 모델
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    routine_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    category: str = Field(min_length=1)

    exercises: list[str] = Field(
        default_factory=list
    )

    exercise_count: int = Field(ge=0)

    estimated_minutes: int | None = Field(
        default=None,
        ge=0,
    )

    estimated_kcal: float | None = Field(
        default=None,
        ge=0,
    )

    is_mock: bool = True
