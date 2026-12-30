import uuid

from backend.app import database
from backend.app.models import Delivery


APPROVED_URL = "http://demo-receiver:9000/success"


def create_endpoint(client):
    response = client.post(
        "/api/v1/endpoints", json={"name": "local receiver", "url": APPROVED_URL}
    )
    assert response.status_code == 201
    return response.json()


def test_database_connectivity_and_endpoint_creation(client):
    response = client.get("/api/v1/endpoints")
    assert response.status_code == 200
    assert response.json() == []

    endpoint = create_endpoint(client)
    assert endpoint["name"] == "local receiver"
    assert endpoint["url"] == APPROVED_URL


def test_destination_validation_rejects_unapproved_hosts(client):
    response = client.post(
        "/api/v1/endpoints",
        json={"name": "external", "url": "http://127.0.0.1:8000/"},
    )
    assert response.status_code == 422


def test_publish_event_and_retrieve_delivery_history(client):
    endpoint = create_endpoint(client)
    response = client.post(
        "/api/v1/events",
        json={
            "event_type": "order.created",
            "payload": {"order_id": "order-1"},
            "endpoint_ids": [endpoint["id"]],
        },
    )
    assert response.status_code == 202
    event = response.json()
    assert event["event_type"] == "order.created"

    assert client.get(f"/api/v1/events/{event['id']}").status_code == 200
    deliveries = client.get(f"/api/v1/events/{event['id']}/deliveries").json()
    assert len(deliveries) == 1
    assert deliveries[0]["status"] == "queued"
    assert client.get(f"/api/v1/deliveries/{deliveries[0]['id']}").status_code == 200


def test_missing_endpoint_and_invalid_event_inputs_are_rejected(client):
    response = client.post(
        "/api/v1/events",
        json={
            "event_type": "order.created",
            "payload": {},
            "endpoint_ids": [str(uuid.uuid4())],
        },
    )
    assert response.status_code == 422
    assert client.post(
        "/api/v1/events",
        json={"event_type": "   ", "payload": {}, "endpoint_ids": [str(uuid.uuid4())]},
    ).status_code == 422


def test_enqueue_failure_keeps_persisted_event_for_recovery(client, monkeypatch):
    endpoint = create_endpoint(client)

    def broker_failure(_delivery_id):
        from kombu.exceptions import OperationalError

        raise OperationalError("broker unavailable")

    monkeypatch.setattr("backend.app.routers.events.deliver_webhook.delay", broker_failure)
    response = client.post(
        "/api/v1/events",
        json={"event_type": "order.created", "payload": {}, "endpoint_ids": [endpoint["id"]]},
    )
    assert response.status_code == 202
    deliveries = client.get(f"/api/v1/events/{response.json()['id']}/deliveries").json()
    assert deliveries[0]["status"] == "queued"


def test_manual_replay_keeps_attempt_history_and_blocks_concurrent_replays(client):
    endpoint = create_endpoint(client)
    published = client.post(
        "/api/v1/events",
        json={"event_type": "replay.test", "payload": {}, "endpoint_ids": [endpoint["id"]]},
    )
    delivery = client.get(
        f"/api/v1/events/{published.json()['id']}/deliveries"
    ).json()[0]
    with database.SessionLocal() as session:
        stored_delivery = session.get(Delivery, uuid.UUID(delivery["id"]))
        stored_delivery.status = "failed"
        stored_delivery.attempt_count = 3
        stored_delivery.retry_count = 3
        stored_delivery.last_error = "http_503"
        session.commit()

    replay = client.post(f"/api/v1/deliveries/{delivery['id']}/replay")
    assert replay.status_code == 202
    replayed = replay.json()
    assert replayed["status"] == "queued"
    assert replayed["attempt_count"] == 3
    assert replayed["retry_count"] == 0
    assert replayed["last_error"] is None
    assert client.post(f"/api/v1/deliveries/{delivery['id']}/replay").status_code == 409


def test_dashboard_and_delivery_filters_use_stored_records(client):
    endpoint = create_endpoint(client)
    client.post(
        "/api/v1/events",
        json={"event_type": "invoice.created", "payload": {}, "endpoint_ids": [endpoint["id"]]},
    )
    stats = client.get("/api/v1/dashboard/stats").json()
    assert stats == {
        "total_deliveries": 1,
        "successful_deliveries": 0,
        "failed_deliveries": 0,
        "pending_deliveries": 1,
        "success_rate": 0,
    }
    assert len(client.get("/api/v1/dashboard/trend?days=7").json()) == 7
    filtered = client.get("/api/v1/deliveries?status=queued&search=invoice")
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1


def test_idempotent_publication(client, monkeypatch):
    queued = []
    monkeypatch.setattr("backend.app.routers.events.deliver_webhook.delay", queued.append)
    body = {"id": str(uuid.uuid4()), "event_type": "booking.confirmed",
            "payload": {"event_id": 10}, "endpoint_ids": [create_endpoint(client)["id"]]}
    path = "/api/v1/events"
    original = client.post(path, json=body)
    assert original.status_code == 202
    assert original.json()["id"] == body["id"]
    assert client.post(path, json=body).json() == original.json()
    assert len(client.get(path, params={"search": "booking.confirmed"}).json()) == 1
    assert len(client.get(f"{path}/{body['id']}/deliveries").json()) == 1
    for change in ({"payload": {}}, {"event_type": "other"},
                   {"endpoint_ids": [create_endpoint(client)["id"]]}):
        assert client.post(path, json=body | change).status_code == 409
    assert len(queued) == 1
