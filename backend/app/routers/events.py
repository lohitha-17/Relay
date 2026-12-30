import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import Delivery, Event, WebhookEndpoint
from backend.app.schemas.deliveries import DeliveryRead
from backend.app.schemas.events import EventPublish, EventRead
from backend.app.workers.tasks import deliver_webhook

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/events", tags=["events"])


@router.get("", response_model=list[EventRead])
def list_events(
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> list[Event]:
    statement = select(Event)
    if search:
        statement = statement.where(Event.event_type.ilike(f"%{search.strip()}%"))
    return list(
        session.scalars(
            statement.order_by(Event.created_at.desc()).offset(offset).limit(limit)
        )
    )


@router.post("", response_model=EventRead, status_code=status.HTTP_202_ACCEPTED)
def publish_event(
    event_data: EventPublish, session: Session = Depends(get_db)
) -> Event:
    endpoint_ids = set(event_data.endpoint_ids)
    endpoints = list(
        session.scalars(select(WebhookEndpoint).where(WebhookEndpoint.id.in_(endpoint_ids)))
    )
    if len(endpoints) != len(endpoint_ids):
        raise HTTPException(status_code=422, detail="One or more endpoint IDs do not exist")

    event = Event(id=event_data.id, event_type=event_data.event_type, payload=event_data.payload)
    session.add(event)
    # The event primary key arbitrates concurrent retries, even across API processes.
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        existing = session.get(Event, event_data.id) if event_data.id else None
        if existing is None:
            raise
        if (existing.event_type != event_data.event_type
                or existing.payload != event_data.payload
                or {d.endpoint_id for d in existing.deliveries} != endpoint_ids):
            raise HTTPException(409, "Event ID already used for a different publication") from None
        return existing

    deliveries = [
        Delivery(event_id=event.id, endpoint_id=endpoint.id, status="queued")
        for endpoint in endpoints
    ]
    session.add_all(deliveries)
    session.commit()
    session.refresh(event)

    # Persist first; the periodic dispatcher recovers queued work if Redis is unavailable.
    for delivery in deliveries:
        try:
            deliver_webhook.delay(str(delivery.id))
        except (OperationalError, RedisError, OSError):
            logger.warning(
                "delivery_enqueue_failed",
                extra={"event_id": str(event.id), "delivery_id": str(delivery.id)},
            )
    return event


@router.get("/{event_id}", response_model=EventRead)
def get_event(event_id: uuid.UUID, session: Session = Depends(get_db)) -> Event:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return event


@router.get("/{event_id}/deliveries", response_model=list[DeliveryRead])
def list_event_deliveries(
    event_id: uuid.UUID, session: Session = Depends(get_db)
) -> list[Delivery]:
    if session.get(Event, event_id) is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return list(
        session.scalars(
            select(Delivery)
            .where(Delivery.event_id == event_id)
            .order_by(Delivery.created_at.asc())
        )
    )
