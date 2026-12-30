# Relay

Relay is a portfolio-scale webhook delivery and monitoring platform. It accepts
application events, fans them out to configured endpoints, records every
delivery attempt, and recovers from temporary downstream failures using
asynchronous retries.

> **Local demonstration only:** the included allow-list permits only the
> controlled Compose receiver. The application has no authentication or
> tenant isolation and is not intended to receive public traffic.

## The problem and solution

Webhook senders often treat a slow or unavailable receiver as a failed event.
That makes transient outages hard to recover from and leaves operators without
a useful history of what was sent, when it was attempted, or how the receiver
responded.

Relay persists events and per-endpoint deliveries before queuing work. Celery
workers send bounded HTTP requests and write attempt outcomes to PostgreSQL.
Transient failures are retried after a configurable exponential delay; failed
deliveries can also be replayed manually without replacing their prior attempt
history. A React dashboard reads its metrics and delivery details from the API.

## Technology

| Area | Technologies |
| --- | --- |
| API and validation | Python, FastAPI, Pydantic |
| Persistence and schema changes | PostgreSQL, SQLAlchemy 2.x, Alembic |
| Background processing | Redis, Celery, Celery Beat |
| Dashboard | React, TypeScript, Vite, Tailwind CSS, TanStack Query, Recharts, Lucide |
| Verification | Pytest, HTTPX, real Compose services |
| Local environment | Docker Compose |

## Architecture

```mermaid
flowchart LR
    Browser["React dashboard<br/>Vite :5174"] -->|"HTTP / JSON"| API["FastAPI :8001"]
    API -->|"commit event and deliveries"| PG[("PostgreSQL :5434")]
    API -->|"enqueue delivery task"| Redis[("Redis :6380")]
    Redis -->|"queued tasks"| Worker["Celery worker"]
    Beat["Celery Beat dispatcher"] -->|"find due or stale work"| PG
    Beat -->|"redispatch due tasks"| Redis
    Worker -->|"bounded POST, approved origin only"| Receiver["Local demo receiver<br/>Compose network :9000"]
    Worker -->|"persist status and attempts"| PG
```

The API persists each event and its queued deliveries before trying to enqueue
Celery tasks. If Redis cannot accept a task, the database rows remain available
to the periodic dispatcher. Workers use a conditional database update to claim
one due delivery, so concurrent task messages cannot both process the same
completed delivery. A processing lease allows stale work to be recovered after
a worker interruption.

The dashboard refreshes API data periodically. Summary metrics, trends, event
lists, delivery filters, and attempt details are queried from the backend; the
UI does not contain seeded dashboard totals.

## Database relationships

```mermaid
erDiagram
    WEBHOOK_ENDPOINTS ||--o{ DELIVERIES : receives
    EVENTS ||--o{ DELIVERIES : creates
    DELIVERIES ||--o{ DELIVERY_ATTEMPTS : records

    WEBHOOK_ENDPOINTS {
        uuid id PK
        string name
        string url
        datetime created_at
    }
    EVENTS {
        uuid id PK
        string event_type
        json payload
        datetime created_at
    }
    DELIVERIES {
        uuid id PK
        uuid event_id FK
        uuid endpoint_id FK
        string status
        int attempt_count
        int retry_count
        int response_status
        int response_duration_ms
        string last_error
        datetime next_attempt_at
        datetime created_at
        datetime updated_at
    }
    DELIVERY_ATTEMPTS {
        uuid id PK
        uuid delivery_id FK
        int attempt_number
        int response_status
        int response_duration_ms
        string error_message
        datetime started_at
        datetime finished_at
        datetime created_at
    }
```

Events own their deliveries, and deliveries own their attempt rows. An endpoint
cannot be deleted while referenced by a delivery. Database checks constrain
delivery status and nonnegative counters; `(delivery_id, attempt_number)` is
unique. Status/creation and due-time indexes support dashboard filtering and
worker dispatch.

## Asynchronous delivery and retry behavior

`POST /api/v1/events` validates the request, persists the event and one queued
delivery per endpoint, then enqueues work and responds with **202 Accepted**.
The request does not wait for a receiver response. Workers POST the event
envelope and include `X-Relay-Event-Id` and `X-Relay-Delivery-Id` headers.

Redis is the Celery broker and result backend. The worker runs with Celery Beat;
Beat periodically checks PostgreSQL for queued work, due retries, and stale
processing leases, then republishes eligible task messages. PostgreSQL is the
durable record of delivery state, not the Redis queue.

The retry policy is configurable through `.env`:

| Setting | Default | Meaning |
| --- | ---: | --- |
| `MAX_DELIVERY_ATTEMPTS` | `3` | Maximum attempts in one delivery cycle, including the first attempt |
| `RETRY_BASE_DELAY_SECONDS` | `2` | First exponential retry delay |
| `RETRY_MAX_DELAY_SECONDS` | `300` | Upper bound for a retry delay |
| `RETRY_DISPATCH_INTERVAL_SECONDS` | `2` | Celery Beat polling interval for eligible work |
| `DELIVERY_TIMEOUT_SECONDS` | `5` | Per-request HTTP timeout |

Timeouts, connection errors, HTTP 408, HTTP 429, and HTTP 5xx are retryable.
Other non-2xx responses are terminal failures. Delay grows exponentially from
the configured base and is capped at the configured maximum. The current
implementation does not interpret `Retry-After`.

`attempt_count` is the lifetime number of attempts for a delivery.
`retry_count` tracks the current retry cycle. A manual replay is allowed only
for a failed delivery; an atomic conditional update makes competing replay
requests mutually exclusive. Replay resets the cycle retry counter but retains
the delivery ID, lifetime attempt number, and all prior attempt records.

## API endpoints

Interactive API documentation is available at
<http://localhost:8001/docs>.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health/live` | Process liveness |
| `GET` | `/health/ready` | PostgreSQL and Redis readiness |
| `GET` | `/api/v1/dashboard/stats` | Database-backed delivery totals and success rate |
| `GET` | `/api/v1/dashboard/trend?days=14` | Daily totals for 7–90 days |
| `POST` | `/api/v1/endpoints` | Create an allow-listed endpoint |
| `GET` | `/api/v1/endpoints?limit=50&offset=0` | List endpoints |
| `POST` | `/api/v1/events` | Persist and asynchronously publish an event |
| `GET` | `/api/v1/events?search=order.created` | List/filter events |
| `GET` | `/api/v1/events/{event_id}` | Retrieve an event |
| `GET` | `/api/v1/events/{event_id}/deliveries` | List deliveries for an event |
| `GET` | `/api/v1/deliveries?status=failed&search=order` | Filter delivery history |
| `GET` | `/api/v1/deliveries/{delivery_id}` | Retrieve a delivery |
| `GET` | `/api/v1/deliveries/{delivery_id}/details` | Delivery with endpoint details |
| `GET` | `/api/v1/deliveries/{delivery_id}/attempts` | Read its full attempt history |
| `POST` | `/api/v1/deliveries/{delivery_id}/replay` | Queue an eligible failed delivery again |
| `GET` | `/api/v1/attempts/{attempt_id}` | Retrieve one attempt |

List APIs accept bounded `limit` and `offset` parameters. Delivery status
filters accept `queued`, `processing`, `retrying`, `succeeded`, or `failed`.

## Local setup

### Prerequisites

- Docker Engine and Docker Compose
- Python 3.12 or newer for host-side tests and scripts
- Node.js and npm for the dashboard

The Compose stack uses FastAPI on `8001`, PostgreSQL on `5434`, Redis on `6380`,
and the Vite dashboard on `5174`. The demonstration receiver is available only
inside the Compose network on port `9000`.

### Configure and start services

```sh
cp .env.example .env
```

Replace the placeholder `POSTGRES_PASSWORD` with a unique local password and
use the same password in the host-side `DATABASE_URL`. Keep `.env` local; it is
ignored by Git. Compose supplies the internal service URLs to the API and
worker.

```sh
docker compose up --build -d
docker compose ps
```

The API service runs Alembic migrations during startup. Check
<http://localhost:8001/health/ready> before continuing. Open Swagger at
<http://localhost:8001/docs>.

### Start the dashboard

```sh
cd frontend
npm ci
npm run dev
```

Open <http://localhost:5174>. For a production bundle, run `npm run build`
from `frontend/`.

### Host Python environment

To run tests or the demo seeder from the host, create the isolated environment
and install the pinned backend requirements:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

The local `.env` must use host-mapped ports (`localhost:5434` and
`localhost:6380`) for host-side database access.

## Test and demo

Run the backend unit/API tests:

```sh
.venv/bin/python -m pytest -q backend/tests
```

The real-service integration tests are opt-in. Run them in the API container
while the Compose stack is up; they exercise the API, PostgreSQL, Redis,
Celery worker, and receiver:

```sh
docker compose exec -T -e RELAY_RUN_INTEGRATION_TESTS=1 api \
  python -m pytest -q backend/tests/test_integration.py
```

Run frontend checks from the repository root:

```sh
npm run lint --prefix frontend
npm run build --prefix frontend
```

Populate or verify the local showcase batch with:

```sh
.venv/bin/python -m scripts.seed_demo_data
```

The script uses the actual FastAPI publish route and worker workflow. It tags
its batch with a stable identifier, so rerunning it reuses existing events
instead of publishing duplicates. It creates 30 ordinary successful deliveries
and five deliveries to the controlled `/recover-once` receiver. That receiver
returns 503 once per delivery ID and then 200; Relay records both attempts.
Only the configured `http://demo-receiver:9000` origin is approved. Redirects
are disabled and outbound requests have a finite timeout.

### Recorded demonstration results

The current local database snapshot, after the showcase batch, contains:

| Metric | Value |
| --- | ---: |
| Total deliveries | 45 |
| Succeeded | 39 |
| Failed | 6 |
| Pending | 0 |
| Success rate | 86.7% |
| New first-attempt successes in the showcase batch | 30 |
| Successful automatic retry recoveries | 5 of 5 |

Each recovery has an attempt history of **HTTP 503 followed by HTTP 200**. The
original 10 delivery records (4 successful, 6 failed) were preserved. These
are local demonstration records, not production throughput, availability, or
latency measurements. Attempt durations reflect this local environment only.

To stop containers without deleting the database volume, run
`docker compose down`. Avoid `docker compose down -v` if you want to keep the
local demonstration history.

## Limitations and engineering trade-offs

- **At-least-once delivery:** a receiver can accept a request immediately before
  a worker crashes and before Relay commits the result. Consumers should
  deduplicate with `X-Relay-Delivery-Id`; this is not exactly-once delivery.
- **Local destination policy:** the exact-origin allow-list and controlled
  receiver are deliberate demonstration safeguards, not customer endpoint
  management. No public arbitrary destinations are supported.
- **No authentication or tenant isolation:** the local dashboard and API are
  unauthenticated. They must not be exposed as a multi-user service.
- **No signing or secret rotation:** webhook signing, endpoint secrets, and
  key rotation are not implemented.
- **Retry policy:** retry delay is exponential and capped, but there is no
  `Retry-After` support, jitter, per-endpoint policy, or dead-letter service.
- **Persistence and operations:** PostgreSQL stores delivery state while
  Redis carries Celery messages. The project does not include production
  backup, alerting, autoscaling, or disaster-recovery procedures.
- **Demo receiver state:** `/recover-once` keeps its per-delivery demonstration
  counter in receiver memory. Restarting that container clears the counters.

See [docs/architecture.md](docs/architecture.md) for additional processing and
delivery-guarantee notes, [docs/demo-guide.md](docs/demo-guide.md) for a
three-minute walkthrough, and [docs/interview-preparation.md](docs/interview-preparation.md)
for implementation-specific interview preparation.

## SeatFlow integration

Start the updated stack with `docker compose up --build -d --wait --wait-timeout 90`
and run `npm --prefix frontend run dev`. Follow the **Relay booking notifications**
section in SeatFlow's README to register `http://demo-receiver:9000/bookings`
and send a simulated paid booking. At http://localhost:5174 open **Events** or
search **Deliveries** for `booking.confirmed` and open its attempt history.

`POST /api/v1/events` accepts an optional producer UUID in `id`. Matching repeats
return the original event with HTTP 202 and no additional deliveries. Changing
the type, payload or endpoint set for that UUID returns 409. Omitting it keeps
server-generated IDs. SeatFlow sends only the booking UUID, show ID (`event_id`),
seats, amount in cents, currency and confirmation timestamp in the payload.

The local `/bookings` receiver stores one receipt per event UUID in the
`relay-receipts` volume and deliberately returns 503 after the first insert.
A retry returns 200 without another insert. For a replay demo, run
`MAX_DELIVERY_ATTEMPTS=1 docker compose up -d --no-deps worker` before repeating
the SeatFlow fixture. It invokes the dashboard's replay API on failure. Restore
normal retries with `docker compose up -d --no-deps worker`. Other receivers
should persist the event ID atomically with their own business changes.
