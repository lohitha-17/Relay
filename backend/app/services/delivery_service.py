import logging
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database import SessionLocal
from backend.app.models import Delivery, DeliveryAttempt, Event, WebhookEndpoint
from backend.app.services.destinations import validate_destination_url

logger = logging.getLogger(__name__)
LEASE_SECONDS = 120


def _record_result(
    session: Session,
    delivery: Delivery,
    attempt_number: int,
    *,
    response_status: int | None,
    duration_ms: int,
    started_at: datetime,
    error_code: str | None,
    retryable: bool,
) -> str:
    settings = get_settings()
    if error_code is None:
        status = "succeeded"
        retry_at = None
        retry_count = 0
    elif retryable and delivery.retry_count < settings.max_delivery_attempts:
        status = "retrying"
        delay = min(
            settings.retry_base_delay_seconds * (2 ** max(delivery.retry_count - 1, 0)),
            settings.retry_max_delay_seconds,
        )
        retry_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
        retry_count = delivery.retry_count
    else:
        status = "failed"
        retry_at = None
        retry_count = delivery.retry_count

    session.add(
        DeliveryAttempt(
            delivery_id=delivery.id,
            attempt_number=attempt_number,
            response_status=response_status,
            response_duration_ms=duration_ms,
            error_message=error_code,
            started_at=started_at,
            finished_at=datetime.now(timezone.utc),
        )
    )
    session.execute(
        update(Delivery)
        .where(Delivery.id == delivery.id)
        .values(
            status=status,
            response_status=response_status,
            response_duration_ms=duration_ms,
            last_error=error_code,
            processing_started_at=None,
            retry_count=retry_count,
            next_attempt_at=retry_at,
            updated_at=datetime.now(timezone.utc),
        )
    )
    session.commit()
    return status


def perform_delivery(delivery_id: str) -> dict[str, str]:
    """Claim one delivery atomically, perform one bounded HTTP request, and persist its result."""
    identifier = uuid.UUID(delivery_id)
    now = datetime.now(timezone.utc)
    lease_expired = and_(
        Delivery.processing_started_at.is_not(None),
        Delivery.processing_started_at < now - timedelta(seconds=LEASE_SECONDS),
    )
    with SessionLocal() as session:
        claimed = session.execute(
            update(Delivery)
            .where(
                Delivery.id == identifier,
                or_(
                    and_(
                        Delivery.status == "queued",
                        or_(Delivery.next_attempt_at.is_(None), Delivery.next_attempt_at <= now),
                    ),
                    and_(
                        Delivery.status == "retrying",
                        Delivery.next_attempt_at.is_not(None),
                        Delivery.next_attempt_at <= now,
                    ),
                    and_(Delivery.status == "processing", lease_expired),
                ),
            )
            .values(
                status="processing",
                attempt_count=Delivery.attempt_count + 1,
                retry_count=Delivery.retry_count + 1,
                processing_started_at=now,
                next_attempt_at=None,
                updated_at=now,
            )
            .returning(Delivery.attempt_count)
        ).scalar_one_or_none()
        if claimed is None:
            session.rollback()
            return {"status": "skipped"}
        session.commit()

        event, endpoint = session.execute(
            select(Event, WebhookEndpoint)
            .join(Delivery, Delivery.event_id == Event.id)
            .join(WebhookEndpoint, Delivery.endpoint_id == WebhookEndpoint.id)
            .where(Delivery.id == identifier)
        ).one()
        endpoint_url = endpoint.url
        event_id = str(event.id)
        payload = {"id": event_id, "type": event.event_type, "data": event.payload}

    settings = get_settings()
    started = time.monotonic()
    attempt_started_at = datetime.now(timezone.utc)
    response_status: int | None = None
    error_code: str | None = None
    retryable = False
    try:
        validate_destination_url(endpoint_url, settings.allowed_destination_origins)
        with httpx.Client(
            timeout=settings.delivery_timeout_seconds,
            follow_redirects=False,
        ) as client:
            response = client.post(
                endpoint_url,
                json=payload,
                headers={"X-Relay-Event-Id": event_id, "X-Relay-Delivery-Id": delivery_id},
            )
        response_status = response.status_code
        if not 200 <= response_status < 300:
            error_code = f"http_{response_status}"
            retryable = response_status in (408, 429) or 500 <= response_status <= 599
    except httpx.TimeoutException:
        error_code = "timeout"
        retryable = True
    except httpx.RequestError:
        error_code = "connection_error"
        retryable = True
    except (ValueError, httpx.InvalidURL):
        error_code = "destination_not_allowed"

    duration_ms = round((time.monotonic() - started) * 1000)
    with SessionLocal() as session:
        current_delivery = session.get(Delivery, identifier)
        if current_delivery is None or current_delivery.status != "processing":
            return {"status": "skipped"}
        status = _record_result(
            session,
            current_delivery,
            claimed,
            response_status=response_status,
            duration_ms=duration_ms,
            started_at=attempt_started_at,
            error_code=error_code,
            retryable=retryable,
        )

    logger.info(
        "delivery_attempt_finished",
        extra={
            "delivery_id": delivery_id,
            "attempt": claimed,
            "status": status,
            "error_code": error_code,
        },
    )
    return {"status": status}


def pending_delivery_ids() -> list[str]:
    now = datetime.now(timezone.utc)
    stale_before = now - timedelta(seconds=LEASE_SECONDS)
    with SessionLocal() as session:
        rows = session.scalars(
            select(Delivery.id).where(
                or_(
                    and_(
                        Delivery.status == "queued",
                        or_(Delivery.next_attempt_at.is_(None), Delivery.next_attempt_at <= now),
                    ),
                    and_(
                        Delivery.status == "retrying",
                        Delivery.next_attempt_at.is_not(None),
                        Delivery.next_attempt_at <= now,
                    ),
                    and_(
                        Delivery.status == "processing",
                        Delivery.processing_started_at.is_not(None),
                        Delivery.processing_started_at < stale_before,
                    ),
                )
            )
        )
        return [str(identifier) for identifier in rows]
