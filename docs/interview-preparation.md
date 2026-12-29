# Relay interview preparation

These questions and answers describe the current Relay implementation rather
than a hypothetical production design.

## 1. What problem does Relay solve?

It accepts application events, records a delivery for each selected endpoint,
and processes outgoing webhooks asynchronously. It retains attempt history,
retries transient errors, and exposes delivery health and recovery through an
API and dashboard.

## 2. Why separate events, deliveries, and attempts?

An event is the published business message. A delivery is that event's work
for one endpoint and owns its current status. Each HTTP try is a separate
delivery-attempt record, so retries and manual replay do not erase prior
outcomes.

## 3. How does one event fan out?

`POST /api/v1/events` validates the endpoint IDs, creates one event, and
creates one queued delivery per selected endpoint. It commits those rows
before enqueueing a Celery task for each delivery.

## 4. What is Redis used for?

Redis is configured as Celery's broker and result backend. It transports task
messages; PostgreSQL remains the source of truth for event and delivery state.
The Compose Redis service enables append-only persistence, but the application
still relies on its database dispatcher to recover eligible work.

## 5. What does Celery Beat do?

The worker process runs with Beat enabled. On the configured interval, the
dispatcher queries PostgreSQL for due queued/retrying deliveries and stale
processing leases, then republishes those jobs to Celery.

## 6. Why persist a delivery before enqueueing it?

If Redis is temporarily unavailable, the event and queued delivery remain in
PostgreSQL. The dispatcher can enqueue the due work later instead of losing
the work when the API's enqueue call fails.

## 7. How do you prevent two workers from processing the same delivery?

`perform_delivery` uses a conditional database update to claim only eligible
queued or due deliveries, or deliveries with an expired processing lease. The
claim increments the attempt counter atomically. A second task that cannot
claim the row returns without sending another request.

## 8. Is delivery exactly once?

No. The system provides at-least-once behavior around failures. A receiver may
accept a request just before the worker crashes and before the result is
committed. Relay sends `X-Relay-Delivery-Id` so a receiver can deduplicate, but
Relay cannot guarantee exactly-once side effects across that boundary.

## 9. Which responses are retried?

Timeouts and connection errors are retryable, as are HTTP 408, 429, and 5xx.
Other non-2xx responses are terminal. Error history stores sanitized codes
such as `http_503`, not response bodies or exception details.

## 10. How is exponential backoff calculated?

The delay starts at `RETRY_BASE_DELAY_SECONDS` and doubles for each failed
attempt, capped at `RETRY_MAX_DELAY_SECONDS`. The default base is 2 seconds and
the cap is 300 seconds. A `next_attempt_at` timestamp persists the due time;
Beat dispatches only after it becomes due. `Retry-After` and jitter are not
implemented.

## 11. Does `MAX_DELIVERY_ATTEMPTS=3` mean three retries?

No. In this implementation it is the maximum number of attempts in a retry
cycle, including the initial request. With the default of 3, the cycle can make
three total attempts before becoming failed.

## 12. What is the difference between `attempt_count` and `retry_count`?

`attempt_count` is the lifetime attempt number and continues across manual
replay. `retry_count` tracks the current retry cycle and resets when a failed
delivery is replayed.

## 13. How does replay work?

`POST /api/v1/deliveries/{id}/replay` conditionally changes only a failed
delivery to queued, clears the current error and retry deadline, and enqueues
it. The original delivery ID and attempt rows remain. A concurrent replay loses
the conditional update and receives a conflict.

## 14. How does Relay recover from a worker crash?

Each processing claim stores a start time. If it is older than the configured
120-second lease, the dispatcher can redispatch that work. Celery also uses
late acknowledgements and rejects work when a worker is lost. A crash at the
receiver-accepted/database-commit boundary can still result in a duplicate
request, which is why receiver-side deduplication matters.

## 15. How is outbound traffic constrained?

Endpoint validation compares the URL's exact origin to
`ALLOWED_DESTINATION_ORIGINS`. The local default is
`http://demo-receiver:9000`; it requires HTTP and an explicit port, rejects
user-info, query strings, and fragments, and the worker disables redirects.
This project is intentionally not an arbitrary-destination webhook service.

## 16. How are timeouts and responses handled?

The worker uses a finite `DELIVERY_TIMEOUT_SECONDS` HTTPX timeout and does not
follow redirects. It records HTTP status, response duration, timestamps, and a
sanitized error code for each attempt.

## 17. What does the health API check?

`/health/live` confirms the process is responding. `/health/ready` checks
PostgreSQL with a simple query and pings Redis; it returns 503 when either
required service is unavailable.

## 18. Where do dashboard numbers come from?

The dashboard requests `/api/v1/dashboard/stats` and `/trend`, which aggregate
delivery rows in PostgreSQL. Delivery lists, details, and attempt history are
also returned by the API. The frontend refreshes those query results; metrics
are not hardcoded in the UI.

## 19. What do the demo recovery results show?

The local showcase batch sends 30 deliveries to the success receiver and five
to a per-delivery `/recover-once` route. Each recovery records HTTP 503 first
and HTTP 200 on retry. The checked local snapshot is 45 total deliveries, 39
succeeded, six failed, zero pending, or 86.7% success. Those are demo counts,
not production performance measurements.

## 20. What would need work before production?

Authentication, authorization, tenant isolation, signed webhook requests,
endpoint secrets and rotation, public destination policy, rate limiting,
`Retry-After`/jitter policies, dead-letter and alerting flows, operational
backups, and load testing are outside this portfolio scope. A production
deployment would also need a more explicit durability and observability plan
for PostgreSQL, Redis, and Celery.
