import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DeliveryRead(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    endpoint_id: uuid.UUID
    status: str
    attempt_count: int
    retry_count: int
    response_status: int | None
    response_duration_ms: int | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime
    next_attempt_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class DeliverySummary(DeliveryRead):
    event_type: str
    endpoint_name: str


class DeliveryAttemptRead(BaseModel):
    id: uuid.UUID
    delivery_id: uuid.UUID
    attempt_number: int
    response_status: int | None
    response_duration_ms: int | None
    error_message: str | None
    started_at: datetime | None
    created_at: datetime
    finished_at: datetime | None

    model_config = ConfigDict(from_attributes=True)
