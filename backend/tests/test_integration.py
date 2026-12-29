import os
import time
import uuid

import pytest
from sqlalchemy import select

from backend.app.database import SessionLocal
from backend.app.models import Delivery, DeliveryAttempt, Event, WebhookEndpoint

pytestmark = pytest.mark.skipif(
    os.getenv("RELAY_RUN_INTEGRATION_TESTS") != "1",
    reason="set RELAY_RUN_INTEGRATION_TESTS=1 with the Compose services running",
)


def test_real_celery_worker_delivers_to_local_receiver():
    import httpx

    readiness = httpx.get("http://api:8000/health/ready", timeout=3)
    assert readiness.status_code == 200
    response = httpx.post(
        "http://api:8000/api/v1/endpoints",
        json={
            "name": "worker integration receiver",
            "url": "http://demo-receiver:9000/success",
        },
        timeout=3,
    )
    assert response.status_code == 201
    endpoint_id = response.json()["id"]
    published = httpx.post(
        "http://api:8000/api/v1/events",
        json={
            "event_type": "integration.test",
            "payload": {"run": "real-worker"},
            "endpoint_ids": [endpoint_id],
        },
        timeout=3,
    )
    assert published.status_code == 202
    event_id = published.json()["id"]

    deadline = time.monotonic() + 30
    delivery = None
    while time.monotonic() < deadline:
        with SessionLocal() as session:
            delivery = session.scalar(select(Delivery).where(Delivery.event_id == event_id))
            if delivery and delivery.status in {"succeeded", "failed"}:
                delivery_id = str(delivery.id)
                status = delivery.status
                break
        time.sleep(0.5)
    else:
        pytest.fail("The real Celery worker did not finish the queued delivery within 30 seconds")

    assert status == "succeeded"
    with SessionLocal() as session:
        attempts = list(
            session.scalars(
                select(DeliveryAttempt).where(DeliveryAttempt.delivery_id == delivery_id)
            )
        )
        assert len(attempts) == 1
        assert attempts[0].response_status == 200
    with SessionLocal() as session:
        event = session.get(Event, uuid.UUID(event_id))
        session.delete(event)
        session.commit()


def test_real_worker_retries_temporary_http_failures_and_records_each_attempt():
    import httpx

    endpoint_response = httpx.post(
        "http://api:8000/api/v1/endpoints",
        json={
            "name": "worker retry integration receiver",
            "url": "http://demo-receiver:9000/temporary-failure",
        },
        timeout=3,
    )
    assert endpoint_response.status_code == 201
    response = httpx.post(
        "http://api:8000/api/v1/events",
        json={
            "event_type": "integration.retry",
            "payload": {"run": "real-worker-retry"},
            "endpoint_ids": [endpoint_response.json()["id"]],
        },
        timeout=3,
    )
    assert response.status_code == 202
    event_id = response.json()["id"]

    deadline = time.monotonic() + 60
    delivery_id = None
    terminal_status = None
    while time.monotonic() < deadline:
        with SessionLocal() as session:
            delivery = session.scalar(select(Delivery).where(Delivery.event_id == event_id))
            if delivery and delivery.status in {"succeeded", "failed"}:
                delivery_id = str(delivery.id)
                terminal_status = delivery.status
                break
        time.sleep(0.5)
    else:
        pytest.fail("The real worker did not finish its retry cycle within 60 seconds")

    assert terminal_status == "failed"
    with SessionLocal() as session:
        attempts = list(
            session.scalars(
                select(DeliveryAttempt)
                .where(DeliveryAttempt.delivery_id == uuid.UUID(delivery_id))
                .order_by(DeliveryAttempt.attempt_number)
            )
        )
    assert len(attempts) == 3
    assert [attempt.response_status for attempt in attempts] == [503, 503, 503]
    assert all(attempt.started_at and attempt.finished_at for attempt in attempts)
    assert all(attempt.error_message == "http_503" for attempt in attempts)

    with SessionLocal() as session:
        event = session.get(Event, uuid.UUID(event_id))
        session.delete(event)
        session.commit()


def test_real_worker_manual_replay_appends_to_original_attempt_history():
    import httpx

    endpoint_response = httpx.post(
        "http://api:8000/api/v1/endpoints",
        json={
            "name": "worker replay integration receiver",
            "url": "http://demo-receiver:9000/temporary-failure",
        },
        timeout=3,
    )
    assert endpoint_response.status_code == 201
    endpoint_id = uuid.UUID(endpoint_response.json()["id"])
    response = httpx.post(
        "http://api:8000/api/v1/events",
        json={
            "event_type": "integration.replay",
            "payload": {"run": "real-worker-replay"},
            "endpoint_ids": [str(endpoint_id)],
        },
        timeout=3,
    )
    assert response.status_code == 202
    event_id = response.json()["id"]

    deadline = time.monotonic() + 60
    delivery_id = None
    while time.monotonic() < deadline:
        with SessionLocal() as session:
            delivery = session.scalar(select(Delivery).where(Delivery.event_id == event_id))
            if delivery and delivery.status == "failed":
                delivery_id = delivery.id
                break
        time.sleep(0.5)
    else:
        pytest.fail("The replay test delivery did not reach failed state")

    with SessionLocal() as session:
        endpoint = session.get(WebhookEndpoint, endpoint_id)
        endpoint.url = "http://demo-receiver:9000/success"
        session.commit()
    replay_response = httpx.post(
        f"http://api:8000/api/v1/deliveries/{delivery_id}/replay", timeout=3
    )
    assert replay_response.status_code == 202
    assert replay_response.json()["attempt_count"] == 3

    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        with SessionLocal() as session:
            delivery = session.get(Delivery, delivery_id)
            if delivery and delivery.status == "succeeded":
                break
        time.sleep(0.5)
    else:
        pytest.fail("The worker did not finish the manually replayed delivery")

    with SessionLocal() as session:
        attempts = list(
            session.scalars(
                select(DeliveryAttempt)
                .where(DeliveryAttempt.delivery_id == delivery_id)
                .order_by(DeliveryAttempt.attempt_number)
            )
        )
    assert len(attempts) == 4
    assert [attempt.response_status for attempt in attempts] == [503, 503, 503, 200]
    with SessionLocal() as session:
        event = session.get(Event, uuid.UUID(event_id))
        session.delete(event)
        session.commit()
