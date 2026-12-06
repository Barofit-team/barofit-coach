from datetime import date, datetime

from pydantic import BaseModel, Field


class UsageStatusResponse(BaseModel):

    # 주간 사용량 및 잔여 횟수
    limit: int = Field(ge=1)
    used: int = Field(ge=0)
    reserved: int = Field(ge=0)
    remaining: int = Field(ge=0)

    # KST 기준 주간 이용 기간
    week_start: date
    starts_at: datetime
    resets_at: datetime

    mock_mode: bool = True
