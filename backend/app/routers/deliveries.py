import uuid
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import Delivery, DeliveryAttempt, Event, WebhookEndpoint
from backend.app.schemas.deliveries import (
    DeliveryAttemptRead,
    DeliveryRead,
    DeliverySummary,
)
from backend.app.workers.tasks import deliver_webhook

router = APIRouter(prefix="/api/v1", tags=["deliveries"])
logger = logging.getLogger(__name__)
DELIVERY_STATUSES = ("queued", "processing", "retrying", "succeeded", "failed")


@router.get("/deliveries", response_model=list[DeliverySummary])
def list_deliveries(
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> list[dict[str, object]]:
    statement = select(
        Delivery, Event.event_type, WebhookEndpoint.name
    ).join(Event).join(WebhookEndpoint)
    if status_filter:
        if status_filter not in DELIVERY_STATUSES:
            raise HTTPException(status_code=422, detail="Invalid delivery status")
        statement = statement.where(Delivery.status == status_filter)
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(
            or_(Event.event_type.ilike(term), WebhookEndpoint.name.ilike(term))
        )
    rows = session.execute(
        statement.order_by(Delivery.created_at.desc()).offset(offset).limit(limit)
    ).all()
    return [
        {
            **DeliveryRead.model_validate(delivery).model_dump(),
            "event_type": event_type,
            "endpoint_name": endpoint_name,
        }
        for delivery, event_type, endpoint_name in rows
    ]


@router.get("/deliveries/{delivery_id}", response_model=DeliveryRead)
def get_delivery(delivery_id: uuid.UUID, session: Session = Depends(get_db)) -> Delivery:
    delivery = session.get(Delivery, delivery_id)
    if delivery is None:
        raise HTTPException(status_code=404, detail="Delivery not found")
    return delivery


@router.get("/deliveries/{delivery_id}/details")
def get_delivery_details(
    delivery_id: uuid.UUID, session: Session = Depends(get_db)
) -> dict[str, object]:
    row = session.execute(
        select(Delivery, Event.event_type, WebhookEndpoint.name, WebhookEndpoint.url)
        .join(Event, Delivery.event_id == Event.id)
        .join(WebhookEndpoint, Delivery.endpoint_id == WebhookEndpoint.id)
        .where(Delivery.id == delivery_id)
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Delivery not found")
    delivery, event_type, endpoint_name, endpoint_url = row
    return {
        **DeliveryRead.model_validate(delivery).model_dump(mode="json"),
        "event_type": event_type,
        "endpoint_name": endpoint_name,
        "endpoint_url": endpoint_url,
    }


@router.post(
    "/deliveries/{delivery_id}/replay",
    response_model=DeliveryRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def replay_delivery(
    delivery_id: uuid.UUID, session: Session = Depends(get_db)
) -> Delivery:
    # A conditional update makes replay a single-winner transition under concurrent requests.
    replayed = session.execute(
        update(Delivery)
        .where(Delivery.id == delivery_id, Delivery.status == "failed")
        .values(
            status="queued",
            retry_count=0,
            next_attempt_at=datetime.now(timezone.utc),
            processing_started_at=None,
            last_error=None,
            updated_at=datetime.now(timezone.utc),
        )
        .returning(Delivery.id)
    ).scalar_one_or_none()
    if replayed is None:
        session.rollback()
        if session.get(Delivery, delivery_id) is None:
            raise HTTPException(status_code=404, detail="Delivery not found")
        raise HTTPException(
            status_code=409,
            detail="Only failed deliveries can be replayed; a replay may already be in progress",
        )
    session.commit()
    delivery = session.get(Delivery, delivery_id)
    if delivery is None:
        raise HTTPException(status_code=404, detail="Delivery not found")
    try:
        deliver_webhook.delay(str(delivery_id))
    except (OperationalError, RedisError, OSError):
        logger.warning(
            "delivery_replay_enqueue_failed",
            extra={"delivery_id": str(delivery_id)},
        )
    return delivery


@router.get(
    "/deliveries/{delivery_id}/attempts", response_model=list[DeliveryAttemptRead]
)
def list_delivery_attempts(
    delivery_id: uuid.UUID, session: Session = Depends(get_db)
) -> list[DeliveryAttempt]:
    if session.get(Delivery, delivery_id) is None:
        raise HTTPException(status_code=404, detail="Delivery not found")
    return list(
        session.scalars(
            select(DeliveryAttempt)
            .where(DeliveryAttempt.delivery_id == delivery_id)
            .order_by(DeliveryAttempt.attempt_number.asc())
        )
    )


@router.get("/attempts/{attempt_id}", response_model=DeliveryAttemptRead)
def get_attempt(
    attempt_id: uuid.UUID, session: Session = Depends(get_db)
) -> DeliveryAttempt:
    attempt = session.get(DeliveryAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Delivery attempt not found")
    return attempt
