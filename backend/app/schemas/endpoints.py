import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.config import get_settings
from backend.app.services.destinations import validate_destination_url


class EndpointCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=1, max_length=2048)

    @field_validator("url")
    @classmethod
    def ensure_approved_destination(cls, value: str) -> str:
        try:
            validate_destination_url(value, get_settings().allowed_destination_origins)
        except ValueError as error:
            raise ValueError(
                "Destination must use an explicitly approved local origin"
            ) from error
        return value

    @field_validator("name")
    @classmethod
    def ensure_non_whitespace_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("name must contain non-whitespace characters")
        return value.strip()


class EndpointRead(BaseModel):
    id: uuid.UUID
    name: str
    url: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
