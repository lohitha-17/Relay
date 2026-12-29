# Relay three-minute demo walkthrough

This walkthrough uses the local Compose stack and its seeded demonstration
records. The metrics below are a local snapshot, not production performance
results.

## Before the demo

Start the services and dashboard if they are not already running:

```sh
docker compose up -d
cd frontend && npm run dev
```

Confirm the API is ready at <http://localhost:8001/health/ready>, then open
<http://localhost:5174>. If this workspace has not yet been seeded, run
`.venv/bin/python -m scripts.seed_demo_data` from the repository root. The
seed command is safe to repeat for the same showcase batch.

## Three-minute walkthrough

### 0:00–0:35 — Frame the problem

Introduce Relay as an asynchronous webhook sender and monitoring dashboard.
Explain the operational problem: receivers can be temporarily unavailable, and
senders need delivery history and a safe way to recover.

Point out the **Demo environment** label. This is a local portfolio system, not
a production service. Events and deliveries are stored in PostgreSQL; Redis
queues Celery work.

### 0:35–1:05 — Show live, database-backed status

On **Overview**, show the current snapshot:

- 45 total deliveries
- 39 successful, 6 failed, and 0 pending
- 86.7% success rate

Explain that dashboard values come from the API's database queries. This
snapshot includes earlier demo data and the showcase batch; it is not a
benchmark or a production success rate.

### 1:05–1:40 — Show representative business events

Open **Events** and point to event types such as `payment.succeeded`,
`order.created`, `booking.confirmed`, `user.registered`, and
`subscription.renewed`. Explain that one published event can produce one
delivery for each selected endpoint.

### 1:40–2:25 — Demonstrate automatic recovery

Open **Deliveries** and find a recent row named
`Relay showcase · retry recovery`. Open its details and show the two recorded
attempts:

1. The controlled receiver returned HTTP 503.
2. Celery retried the due delivery after the persisted backoff, and the
   receiver returned HTTP 200.

There are five such recovered deliveries in the current showcase batch. The
30 other new deliveries succeeded on their first attempt.

### 2:25–3:00 — Explain replay and safety

Show the failed-delivery replay control and explain that replay is a conditional
state transition: only one concurrent request can win, prior attempt rows stay
visible, and the lifetime attempt number continues. Avoid clicking it if you
want to keep the displayed snapshot unchanged; replay creates a real delivery
attempt and can change the dashboard totals.

Close by noting that outbound requests are restricted to the approved local
receiver, do not follow redirects, and use a request timeout. The system uses
at-least-once delivery semantics, so a production receiver would need to
deduplicate using the Relay delivery ID.

## Demo data at a glance

The showcase batch adds 35 actual API-published events and deliveries:

| Outcome | Count | Recorded attempts |
| --- | ---: | --- |
| First-attempt success | 30 | HTTP 200 |
| Automatic retry recovery | 5 | HTTP 503, then HTTP 200 |

The previous 10 delivery records, including six failures, remain in the
database. All counts above describe local demonstration data and must not be
presented as production performance measurements.
