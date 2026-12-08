from typing import Annotated

from pydantic import Field

from app.schemas.backend_routine_detail import (
    BackendModel,
)

from app.schemas.backend_weekly_plan import ISODate


NonNegativeInt = Annotated[
    int,
    Field(ge=0),
]


class StatisticsSummaryResponse(BackendModel):

    sessionCount: NonNegativeInt

    totalDurationSeconds: NonNegativeInt

    totalReps: NonNegativeInt


class DailyStatisticResponse(
    StatisticsSummaryResponse
):

    workoutDate: ISODate
