# Relay backend architecture

FastAPI commits events and their queued deliveries to PostgreSQL before it
publishes Celery tasks to Redis. A periodic Celery Beat dispatcher republishes
queued or stale deliveries, so broker interruptions do not erase work.

Workers claim deliveries with a conditional database update, send one HTTP POST,
and record each attempt's start, completion, response, latency, and sanitized
error code. Transient failures persist a `next_attempt_at` timestamp using
exponential backoff, capped by configuration. Celery Beat only dispatches due
deliveries. Processing leases let the dispatcher recover work left behind by a
terminated worker. Delivery is at-least-once across a crash between a receiver
accepting a request and Relay committing the outcome; receivers should
deduplicate using `X-Relay-Delivery-Id`.

Manual replay atomically transitions only `failed` deliveries back to `queued`.
It resets the retry budget for the new cycle but keeps the delivery identifier,
total attempt counter, and prior attempt rows. A conditional database update
allows only one concurrent replay request to win.

`MAX_DELIVERY_ATTEMPTS`, `RETRY_BASE_DELAY_SECONDS`,
`RETRY_MAX_DELAY_SECONDS`, and `RETRY_DISPATCH_INTERVAL_SECONDS` control retry
limits, backoff, and recovery polling. Timeouts, HTTP 408, 429, and 5xx statuses
are retryable. Other non-2xx statuses are treated as permanent failures.

Outbound HTTP is restricted to the configured exact origin
`http://demo-receiver:9000`, does not follow redirects, uses a finite timeout,
and stores only sanitized error codes. This allow-list is intended for the
local Compose demonstration, not production destination management.
