# 0003 — PostgreSQL as the job queue

**Status**: accepted · **Date**: 2026-12-12

## Context

Analysis of 50,000 customers, batch ingestion and benchmark runs cannot happen inside an HTTP
request. The obvious choices were Celery with Redis or RabbitMQ, or a queue in the database.

## Decision

A `jobs` table, claimed with `SELECT ... FOR UPDATE SKIP LOCKED` inside a `SECURITY DEFINER`
function, with exponential backoff, a dead-letter state, idempotency keys, and progress written in
a separate transaction.

## Consequences

**Good.** The job row is written **in the same transaction as the business change that causes it**
— a transactional outbox. A job can never reference a change that rolled back, and a change can
never commit without its follow-up work being queued. One fewer system to run, back up and secure.
`SKIP LOCKED` gives competing workers correct behaviour without extra coordination.

**Bad.** It does not scale like a dedicated broker: polling costs a query per worker per second,
and tens of thousands of jobs per second would need something else. There is no fan-out or routing.
Dead jobs need an operator to retry them from the system-health screen.

**Accepted because** the workload is dozens of jobs per minute, correctness matters far more than
throughput, and the operational simplicity is worth more than the headroom.
