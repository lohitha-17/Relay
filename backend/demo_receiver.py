import os
import sqlite3
import threading
import time
from contextlib import closing
from uuid import UUID

from fastapi import FastAPI, Header, Response

app = FastAPI(title="Relay Local Demo Receiver")
_recovery_attempts: dict[str, int] = {}
_recovery_lock = threading.Lock()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ready"}


@app.post("/success")
def success() -> dict[str, str]:
    return {"result": "delivered"}


@app.post("/temporary-failure")
def temporary_failure() -> Response:
    return Response(status_code=503, content="temporary failure")


@app.post("/recover-once")
def recover_once(delivery_id: str = Header(alias="X-Relay-Delivery-Id")) -> Response:
    # Keep recovery state per delivery so separate events each get one transient failure.
    with _recovery_lock:
        attempt = _recovery_attempts.get(delivery_id, 0) + 1
        _recovery_attempts[delivery_id] = attempt
    if attempt == 1:
        return Response(status_code=503, content="temporary failure; retry expected")
    return Response(status_code=200, content="recovered")


@app.post("/slow")
def slow() -> dict[str, str]:
    time.sleep(7)
    return {"result": "slow response"}


@app.post("/permanent-failure")
def permanent_failure() -> Response:
    return Response(status_code=400, content="permanent failure")


@app.post("/bookings")
def receive_booking(event: dict, event_id: UUID = Header(alias="X-Relay-Event-Id")) -> Response:
    """Persist one receipt, then simulate a lost acknowledgement on the first attempt."""
    if event.get("type") != "booking.confirmed" or event.get("id") != str(event_id):
        return Response(status_code=400)
    with closing(sqlite3.connect(os.environ["BOOKING_RECEIPTS_DB"], timeout=2)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS receipts (event_id TEXT PRIMARY KEY)")
        inserted = db.execute(
            "INSERT INTO receipts VALUES (?) ON CONFLICT DO NOTHING", (str(event_id),)
        ).rowcount
    if inserted:
        return Response(status_code=503, content="receipt saved; retry expected")
    return Response(status_code=200, content="already received")
