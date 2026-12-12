# Architecture

```
                    ┌──────────────────────────────────────────┐
  Browser  ───────► │ nginx  :8080                             │
                    │  • serves the SPA (React, bilingual)     │
                    │  • proxies /api to the backend           │
                    └───────────────┬──────────────────────────┘
                                    │ same origin, httpOnly cookie
                    ┌───────────────▼──────────────────────────┐
                    │ FastAPI  :8000                           │
                    │  middleware: request id, security        │
                    │  headers, rate limit, CSRF, errors       │
                    │  routers: /api/v1/*                      │
                    │  services: cases, verification, reports, │
                    │            ingestion, policy, jobs       │
                    │  agents:   A1 · A2 · A3 → fusion         │
                    └───────┬──────────────────────┬───────────┘
                            │ rasd_app             │ enqueue (same transaction)
                            │ (row-level security) │
                    ┌───────▼──────────────────────▼───────────┐
                    │ PostgreSQL 16                            │
                    │  • RLS per tenant, composite FKs         │
                    │  • append-only hash-chained audit log    │
                    │  • jobs table = transactional outbox     │
                    │  • evaluation schema (labels, separate)  │
                    └───────▲──────────────────────────────────┘
                            │ claims jobs with SKIP LOCKED
                    ┌───────┴──────────────────────────────────┐
                    │ Worker  (same image, different command)  │
                    │  analysis · ingestion · re-analysis ·    │
                    │  SLA checks · simulation · policy replay │
                    └──────────────────────────────────────────┘
```

Redis is optional and is used only for shared rate limiting; without it each API process keeps its
own in-memory window.

## Request path

1. Middleware assigns a request id (echoed in the response, the logs and the audit record), applies
   the rate limit, and sets security headers.
2. `load_principal` reads the session cookie, looks the session up through a `SECURITY DEFINER`
   function, verifies CSRF for unsafe methods, and **binds the tenant to the database session** —
   which is what activates row-level security for everything that follows.
3. The route declares the permission it needs. Services re-check assignment, separation of duties
   and tenant kind.
4. Anything slow returns `202` with a job id instead of blocking: the job row is written in the
   same transaction as the business change, so a job can never reference a change that rolled back.

## The analysis pipeline

```
customers ─► load_batch (bulk SQL, 500 at a time)
               │  monthly aggregates (reversals excluded), context events,
               │  baselines, trades + payments + document checksums,
               │  asset events, ownership links, identity candidates,
               │  upstream alerts, source availability, peer statistics
               ▼
            A1 identity ──┐
            A2 relationship ├─► fusion ─► route, priority, rationale,
            A3 behaviour ──┘              contradictions, next action
               │                               │
               │ evidence (deterministic ids)  ▼
               └──────────────────────► assessment, alerts (deduplicated),
                                        cases (for human_review), quality issues
```

Each agent is a pure function of the batch context. An agent that raises is recorded as `failed`,
one that exceeds its 5-second budget as `degraded`, and fusion then refuses to route the customer to
`monitor` — a silent failure cannot look like a clean result.

### Why evidence identifiers are deterministic

An evidence id is `uuid5(namespace, "{tenant}:{kind}:{table}:{record}:{version}")`. The same
underlying fact is therefore always the same row, which lets fusion recognise that two signals rest
on the same observation and count it once (union the group, then noisy-OR across independent
groups). Adding weights would double-count one invoice seen three ways.

## Data model, in brief

- **Tenancy**: `tenants`, `users`, `user_roles`, `sessions`, `audit_events`, `jobs`,
  `notifications`, `policies`, `model_versions`.
- **Customer domain**: `entities` and `entity_aliases` (the real-world party), `customers` and
  versioned `customer_profiles` (the institution's record of them), `accounts`, `transactions`,
  `counterparties`, `trade_records` with `trade_payments`, `digital_asset_events`, `context_events`,
  `entity_links`, `screening_entries`.
- **Analysis**: `analysis_runs`, `agent_results`, `risk_assessments`, `evidence`,
  `behavior_snapshots`, `identity_candidates`, `alerts`, `data_quality_issues`.
- **Workflow**: `cases` and `case_events`/`case_notes`/`case_tasks`/`case_assignments`,
  `committee_decisions`, `verification_requests` and `verification_responses`, `reports` and
  `report_versions`, `approvals`, `exports`, `documents`.
- **Ingestion**: `sources`, `ingestion_batches`, `ingestion_errors`.
- **Evaluation** (separate schema, separate role): `scenario_labels`.

Profiles are **versioned, never overwritten**. An ingested value that contradicts a verified profile
raises a data-quality issue instead of replacing it — the institution's verified fact wins until a
human decides otherwise.

## The job queue

PostgreSQL is the queue. `rasd_claim_job` uses `FOR UPDATE SKIP LOCKED` and requeues jobs whose
worker died (stale lock older than 30 minutes). Retries back off exponentially; after
`max_attempts` the job moves to `dead` and appears on the system-health screen for an operator to
retry. Progress is written in its own transaction so a long job reports movement without holding
locks. Idempotency keys make an enqueue safe to repeat.

## Frontend

React 19 + TypeScript, React Router, TanStack Query. No component framework: the design system is
about 400 lines of CSS driven by the specification's tokens. Arabic is the default locale; switching
sets `dir="rtl"` on the document and every layout rule uses logical properties (`margin-inline-start`,
`inset-inline-end`), so there is one stylesheet, not two. Numbers use Western digits in both locales
so that figures read the same way for mixed teams.

All list screens page on the server (cursor + sort + filters in the query string). Every screen
handles loading, empty, error and permission-denied explicitly — a permission the user lacks renders
an explanation, never a dead button.
