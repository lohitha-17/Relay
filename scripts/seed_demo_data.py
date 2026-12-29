"""Seed a repeatable local batch through Relay's API and asynchronous worker."""

import argparse
import sys
import time
from collections.abc import Iterator
from typing import Any

import httpx


BATCH_ID = "relay-showcase-v1"
EVENT_TYPES = (
    "payment.succeeded",
    "order.created",
    "booking.confirmed",
    "user.registered",
    "subscription.renewed",
)
SUCCESS_COUNT = 30
RECOVERY_COUNT = 5
PAGE_SIZE = 100
ENDPOINTS = {
    "success": (
        "Relay showcase · successful delivery",
        "http://demo-receiver:9000/success",
    ),
    "recovery": (
        "Relay showcase · retry recovery",
        "http://demo-receiver:9000/recover-once",
    ),
}


def _pages(
    client: httpx.Client, path: str, *, params: dict[str, Any] | None = None
) -> Iterator[list[dict[str, Any]]]:
    offset = 0
    while True:
        page_params = {"limit": PAGE_SIZE, "offset": offset, **(params or {})}
        response = client.get(path, params=page_params)
        response.raise_for_status()
        page = response.json()
        yield page
        if len(page) < PAGE_SIZE:
            return
        offset += PAGE_SIZE


def _get_or_create_endpoint(
    client: httpx.Client,
    endpoints: dict[str, dict[str, Any]],
    endpoint_key: str,
) -> dict[str, Any]:
    name, url = ENDPOINTS[endpoint_key]
    endpoint = endpoints.get(name)
    if endpoint is None:
        response = client.post("/api/v1/endpoints", json={"name": name, "url": url})
        response.raise_for_status()
        endpoint = response.json()
        endpoints[name] = endpoint
    if endpoint["url"] != url:
        raise RuntimeError(f"Existing endpoint {name!r} has an unexpected destination")
    return endpoint


def _find_batch_events(client: httpx.Client) -> dict[str, dict[str, Any]]:
    events: dict[str, dict[str, Any]] = {}
    for event_type in EVENT_TYPES:
        for page in _pages(
            client,
            "/api/v1/events",
            params={"search": event_type},
        ):
            for event in page:
                payload = event["payload"]
                if event["event_type"] != event_type or payload.get("demo_batch") != BATCH_ID:
                    continue
                demo_key = payload.get("demo_key")
                if not isinstance(demo_key, str):
                    raise RuntimeError("A showcase event has no valid idempotency key")
                if demo_key in events:
                    raise RuntimeError(f"Duplicate showcase event key: {demo_key}")
                events[demo_key] = event
    return events


def _event_specs() -> list[tuple[str, str, str]]:
    specs = [
        (
            f"success-{index + 1:02}",
            EVENT_TYPES[index % len(EVENT_TYPES)],
            "success",
        )
        for index in range(SUCCESS_COUNT)
    ]
    specs.extend(
        (
            f"recovery-{index + 1:02}",
            EVENT_TYPES[index % len(EVENT_TYPES)],
            "recovery",
        )
        for index in range(RECOVERY_COUNT)
    )
    return specs


def _publish_missing_events(
    client: httpx.Client,
    endpoints: dict[str, dict[str, Any]],
    events: dict[str, dict[str, Any]],
) -> int:
    created_count = 0
    for demo_key, event_type, endpoint_key in _event_specs():
        if demo_key in events:
            continue
        endpoint = _get_or_create_endpoint(client, endpoints, endpoint_key)
        response = client.post(
            "/api/v1/events",
            json={
                "event_type": event_type,
                "payload": {
                    "source": "relay-demo-seed",
                    "demo_batch": BATCH_ID,
                    "demo_key": demo_key,
                    "scenario": endpoint_key,
                },
                "endpoint_ids": [endpoint["id"]],
            },
        )
        response.raise_for_status()
        events[demo_key] = response.json()
        created_count += 1
    return created_count


def _wait_for_deliveries(
    client: httpx.Client,
    events: dict[str, dict[str, Any]],
    timeout_seconds: float,
) -> dict[str, dict[str, Any]]:
    deadline = time.monotonic() + timeout_seconds
    unfinished = set(events)
    deliveries: dict[str, dict[str, Any]] = {}
    while unfinished and time.monotonic() < deadline:
        for demo_key in tuple(unfinished):
            event = events[demo_key]
            response = client.get(f"/api/v1/events/{event['id']}/deliveries")
            response.raise_for_status()
            rows = response.json()
            if len(rows) != 1:
                raise RuntimeError(
                    f"Expected one delivery for {demo_key}, found {len(rows)}"
                )
            delivery = rows[0]
            if delivery["status"] in {"succeeded", "failed"}:
                deliveries[demo_key] = delivery
                unfinished.remove(demo_key)
        if unfinished:
            time.sleep(0.5)
    if unfinished:
        raise TimeoutError(
            f"Deliveries did not finish before timeout: {', '.join(sorted(unfinished))}"
        )
    return deliveries


def _verify_attempt_history(
    client: httpx.Client, deliveries: dict[str, dict[str, Any]]
) -> None:
    for demo_key, delivery in deliveries.items():
        response = client.get(f"/api/v1/deliveries/{delivery['id']}/attempts")
        response.raise_for_status()
        attempts = response.json()
        codes = [attempt["response_status"] for attempt in attempts]
        if delivery["status"] != "succeeded":
            raise RuntimeError(f"Showcase delivery {demo_key} ended as {delivery['status']}")
        if demo_key.startswith("recovery-"):
            if codes != [503, 200]:
                raise RuntimeError(
                    f"{demo_key} should recover through attempts [503, 200], got {codes}"
                )
        elif codes != [200]:
            raise RuntimeError(f"{demo_key} should succeed on its first attempt, got {codes}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://localhost:8001")
    parser.add_argument("--wait-timeout", type=float, default=180)
    args = parser.parse_args()

    with httpx.Client(base_url=args.api.rstrip("/"), timeout=5) as client:
        readiness = client.get("/health/ready")
        readiness.raise_for_status()

        endpoints = {
            endpoint["name"]: endpoint
            for page in _pages(client, "/api/v1/endpoints")
            for endpoint in page
        }
        events = _find_batch_events(client)
        created_count = _publish_missing_events(client, endpoints, events)
        deliveries = _wait_for_deliveries(client, events, args.wait_timeout)
        _verify_attempt_history(client, deliveries)

        stats_response = client.get("/api/v1/dashboard/stats")
        stats_response.raise_for_status()
        stats = stats_response.json()

    recovery_count = sum(key.startswith("recovery-") for key in deliveries)
    success_count = sum(key.startswith("success-") for key in deliveries)
    print(
        f"Showcase batch {BATCH_ID}: {created_count} new, "
        f"{len(events) - created_count} already present"
    )
    print(
        f"Verified: {success_count} first-attempt successes; "
        f"{recovery_count} automatic recoveries (503 then 200)"
    )
    print(
        "Database-backed dashboard totals: "
        f"{stats['total_deliveries']} deliveries, "
        f"{stats['successful_deliveries']} succeeded, "
        f"{stats['failed_deliveries']} failed, "
        f"{stats['success_rate']}% success rate"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
