import threading
import time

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
