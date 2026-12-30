import uuid

from fastapi.testclient import TestClient

from backend.demo_receiver import app


def test_recover_once_fails_first_attempt_then_succeeds_per_delivery():
    client = TestClient(app)
    delivery_id = str(uuid.uuid4())
    headers = {"X-Relay-Delivery-Id": delivery_id}

    first = client.post("/recover-once", headers=headers)
    second = client.post("/recover-once", headers=headers)
    another_delivery = client.post(
        "/recover-once",
        headers={"X-Relay-Delivery-Id": str(uuid.uuid4())},
    )

    assert first.status_code == 503
    assert second.status_code == 200
    assert another_delivery.status_code == 503


def test_booking_receipt_survives_lost_ack(tmp_path, monkeypatch):
    import sqlite3

    path = tmp_path / "receipts.db"
    monkeypatch.setenv("BOOKING_RECEIPTS_DB", str(path))
    identifier = str(uuid.uuid4())
    body = {"id": identifier, "type": "booking.confirmed"}
    for expected in [503, 200, 200]:
        with TestClient(app) as client:
            response = client.post("/bookings", json=body, headers={"X-Relay-Event-Id": identifier})
            assert response.status_code == expected
    db = sqlite3.connect(path)
    assert db.execute("SELECT * FROM receipts").fetchall() == [(identifier,)]
    db.close()
