# 0002 — PostgreSQL row-level security for tenant isolation

**Status**: accepted · **Date**: 2026-12-12

## Context

Several institutions' data sits in one database. A leak across that boundary is the worst failure
this system could have. The usual approach — `WHERE tenant_id = ?` in every query — fails the first
time somebody writes a query and forgets.

## Decision

Isolation is enforced by the database, in three layers:

1. `FORCE ROW LEVEL SECURITY` on every tenant table, with a policy reading a transaction-local
   setting. The runtime role is `NOBYPASSRLS`.
2. Composite foreign keys on `(tenant_id, id)`, so a child row cannot point into another tenant.
3. Service-layer filters as well, because defence in depth.

The tenant is applied by a SQLAlchemy `after_begin` listener, so every transaction on a session
carries it — a commit mid-request cannot drop it.

## Consequences

**Good.** A forgotten filter returns nothing instead of leaking. Tested directly: a session bound
to tenant B asking explicitly for tenant A's rows gets zero. Cross-tenant reads return 404, so
existence is not disclosed either.

**Bad.** Alternatives were a database per tenant (strongest isolation, much heavier operationally)
or application-only filtering (fast, one bug away from a breach). RLS adds a small planner cost and
makes connection pooling subtler: a pooled connection must never carry a stale tenant, which is why
the setting is transaction-local (`set_config(..., true)`) rather than session-local.

**Also.** Migrations and the data generator need a role that bypasses RLS as the table owner, so
there are three database roles rather than one, and the API process never connects as the owner.
