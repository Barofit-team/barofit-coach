from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from typing import Literal
from pydantic import Field
from app.schemas.routine import RoutineCard


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(
        min_length=1,
        max_length=2000,
        description="User question",
    )

    session_id: UUID | None = None

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Message cannot be empty")

        return value


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    response_type: Literal["text", "routine_recommendation"] = "text"
    recommended_routines: list[RoutineCard] = Field(default_factory=list)


class ChatResponse(BaseModel):
    session_id: UUID
    answer: str

    tools_used: list[str] = Field(
        default_factory=list
    )

    iterations: int = 0
    success: bool = True
    mock_mode: bool = True
    mock_llm: bool = True
    error: str | None = None
    response_type: Literal["text", "routine_recommendation"] = "text"
    recommended_routines: list[RoutineCard] = Field(default_factory=list)


class SessionResponse(BaseModel):
    session_id: UUID
    created_at: datetime
    updated_at: datetime
    message_count: int


class SessionHistoryResponse(SessionResponse):
    messages: list[ChatMessage] = Field(
        default_factory=list
    )


class SessionListItem(SessionResponse):

    title: str
    last_message: str


class SessionListResponse(BaseModel):

    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)

    items: list[SessionListItem] = Field(
        default_factory=list
    )
