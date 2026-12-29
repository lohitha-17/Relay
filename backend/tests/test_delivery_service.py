import uuid
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from backend.app.config import Settings
from backend.app.models import Delivery, DeliveryAttempt, Event, WebhookEndpoint
from backend.app.services import delivery_service


def seed_delivery():
    from backend.app.database import SessionLocal

    with SessionLocal() as session:
        endpoint = WebhookEndpoint(
            name="test receiver", url="http://demo-receiver:9000/success"
        )
        event = Event(event_type="test.event", payload={"key": "value"})
        session.add_all([endpoint, event])
        session.flush()
        delivery = Delivery(
            event_id=event.id, endpoint_id=endpoint.id, status="queued", attempt_count=0
        )
        session.add(delivery)
        session.commit()
        return str(delivery.id)


def test_successful_delivery_records_attempt(client, monkeypatch):
    delivery_id = seed_delivery()
    response = Mock(status_code=200)
    http_client = Mock()
    http_client.__enter__ = Mock(return_value=http_client)
    http_client.__exit__ = Mock(return_value=False)
    http_client.post.return_value = response
    monkeypatch.setattr(delivery_service.httpx, "Client", lambda **_: http_client)

    result = delivery_service.perform_delivery(delivery_id)

    assert result == {"status": "succeeded"}
    with delivery_service.SessionLocal() as session:
        delivery = session.get(Delivery, uuid.UUID(delivery_id))
        attempt = session.query(DeliveryAttempt).filter_by(
            delivery_id=uuid.UUID(delivery_id)
        ).one()
        assert delivery.status == "succeeded"
        assert delivery.attempt_count == 1
        assert attempt.response_status == 200
        assert attempt.finished_at is not None


def test_duplicate_job_cannot_repeat_completed_delivery(client, monkeypatch):
    delivery_id = seed_delivery()
    response = Mock(status_code=204)
    http_client = Mock()
    http_client.__enter__ = Mock(return_value=http_client)
    http_client.__exit__ = Mock(return_value=False)
    http_client.post.return_value = response
    monkeypatch.setattr(delivery_service.httpx, "Client", lambda **_: http_client)

    assert delivery_service.perform_delivery(delivery_id) == {"status": "succeeded"}
    assert delivery_service.perform_delivery(delivery_id) == {"status": "skipped"}
    assert http_client.post.call_count == 1


def test_permanent_http_failure_is_recorded_without_retry(client, monkeypatch):
    delivery_id = seed_delivery()
    response = Mock(status_code=400)
    http_client = Mock()
    http_client.__enter__ = Mock(return_value=http_client)
    http_client.__exit__ = Mock(return_value=False)
    http_client.post.return_value = response
    monkeypatch.setattr(delivery_service.httpx, "Client", lambda **_: http_client)

    assert delivery_service.perform_delivery(delivery_id) == {"status": "failed"}
    with delivery_service.SessionLocal() as session:
        delivery = session.get(Delivery, uuid.UUID(delivery_id))
        attempt = session.query(DeliveryAttempt).filter_by(
            delivery_id=uuid.UUID(delivery_id)
        ).one()
        assert delivery.status == "failed"
        assert attempt.error_message == "http_400"


def test_connection_failure_is_sanitized_and_scheduled_for_retry(client, monkeypatch):
    import httpx

    delivery_id = seed_delivery()

    class FailedClient:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def post(self, *_args, **_kwargs):
            raise httpx.ConnectError("sensitive connection details")

    monkeypatch.setattr(delivery_service.httpx, "Client", lambda **_: FailedClient())
    assert delivery_service.perform_delivery(delivery_id) == {"status": "retrying"}
    with delivery_service.SessionLocal() as session:
        attempt = session.query(DeliveryAttempt).filter_by(
            delivery_id=uuid.UUID(delivery_id)
        ).one()
        assert attempt.error_message == "connection_error"
        assert "sensitive" not in attempt.error_message


def test_timeout_is_retryable(client, monkeypatch):
    import httpx

    delivery_id = seed_delivery()

    class TimedOutClient:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def post(self, *_args, **_kwargs):
            raise httpx.ReadTimeout("private destination details")

    monkeypatch.setattr(delivery_service.httpx, "Client", lambda **_: TimedOutClient())
    assert delivery_service.perform_delivery(delivery_id) == {"status": "retrying"}
    with delivery_service.SessionLocal() as session:
        attempt = session.query(DeliveryAttempt).filter_by(
            delivery_id=uuid.UUID(delivery_id)
        ).one()
        assert attempt.error_message == "timeout"


@pytest.mark.parametrize("response_code", [408, 429, 500, 503, 599])
def test_temporary_http_status_schedules_exponential_retry(
    client, monkeypatch, response_code
):
    delivery_id = seed_delivery()
    response = Mock(status_code=response_code)
    http_client = Mock()
    http_client.__enter__ = Mock(return_value=http_client)
    http_client.__exit__ = Mock(return_value=False)
    http_client.post.return_value = response
    monkeypatch.setattr(delivery_service.httpx, "Client", lambda **_: http_client)
    monkeypatch.setattr(
        delivery_service,
        "get_settings",
        lambda: Settings(
            max_delivery_attempts=3,
            retry_base_delay_seconds=4,
            retry_max_delay_seconds=30,
        ),
    )

    assert delivery_service.perform_delivery(delivery_id) == {"status": "retrying"}
    with delivery_service.SessionLocal() as session:
        delivery = session.get(Delivery, uuid.UUID(delivery_id))
        assert delivery.retry_count == 1
        assert delivery.next_attempt_at is not None
        retry_at = delivery.next_attempt_at
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        assert (retry_at - datetime.now(timezone.utc)).total_seconds() <= 4
        assert delivery.last_error == f"http_{response_code}"


def test_retry_limit_marks_transient_failures_as_failed(client, monkeypatch):
    delivery_id = seed_delivery()
    response = Mock(status_code=503)
    http_client = Mock()
    http_client.__enter__ = Mock(return_value=http_client)
    http_client.__exit__ = Mock(return_value=False)
    http_client.post.return_value = response
    monkeypatch.setattr(delivery_service.httpx, "Client", lambda **_: http_client)
    monkeypatch.setattr(
        delivery_service, "get_settings", lambda: Settings(max_delivery_attempts=1)
    )

    assert delivery_service.perform_delivery(delivery_id) == {"status": "failed"}
    with delivery_service.SessionLocal() as session:
        delivery = session.get(Delivery, uuid.UUID(delivery_id))
        assert delivery.status == "failed"
        assert delivery.retry_count == 1


def test_retry_delay_doubles_after_each_failed_attempt(client, monkeypatch):
    delivery_id = seed_delivery()
    with delivery_service.SessionLocal() as session:
        delivery = session.get(Delivery, uuid.UUID(delivery_id))
        delivery.retry_count = 1
        delivery.attempt_count = 1
        session.commit()

    response = Mock(status_code=503)
    http_client = Mock()
    http_client.__enter__ = Mock(return_value=http_client)
    http_client.__exit__ = Mock(return_value=False)
    http_client.post.return_value = response
    monkeypatch.setattr(delivery_service.httpx, "Client", lambda **_: http_client)
    monkeypatch.setattr(
        delivery_service,
        "get_settings",
        lambda: Settings(
            max_delivery_attempts=3,
            retry_base_delay_seconds=4,
            retry_max_delay_seconds=30,
        ),
    )

    assert delivery_service.perform_delivery(delivery_id) == {"status": "retrying"}
    with delivery_service.SessionLocal() as session:
        delivery = session.get(Delivery, uuid.UUID(delivery_id))
        retry_at = delivery.next_attempt_at
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        remaining = (retry_at - datetime.now(timezone.utc)).total_seconds()
        assert 7.5 <= remaining <= 8


def test_retry_dispatcher_respects_persisted_backoff(client, monkeypatch):
    from datetime import timedelta

    delivery_id = seed_delivery()
    with delivery_service.SessionLocal() as session:
        delivery = session.get(Delivery, uuid.UUID(delivery_id))
        delivery.status = "retrying"
        delivery.next_attempt_at = datetime.now(timezone.utc) + timedelta(minutes=5)
        session.commit()

    assert delivery_id not in delivery_service.pending_delivery_ids()
