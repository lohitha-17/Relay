import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EventPublish(BaseModel):
    id: uuid.UUID | None = None
    event_type: str = Field(min_length=1, max_length=120)
    payload: dict[str, Any]
    endpoint_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)

    @field_validator("event_type")
    @classmethod
    def ensure_non_whitespace_type(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("event_type must contain non-whitespace characters")
        return value


class EventRead(BaseModel):
    id: uuid.UUID
    event_type: str
    payload: dict[str, Any]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
