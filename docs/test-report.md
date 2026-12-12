# Test report

Run on the hardware listed in [benchmark-report.md](benchmark-report.md), against a real
PostgreSQL 16 database. Every integration test creates its own tenants, users and a 1,200-customer
synthetic population, so runs never collide with each other or with the demo data.

| Suite | Tests | Result |
| --- | ---: | --- |
| Backend unit (`tests/test_unit.py`) | 15 | pass |
| Backend security & isolation (`tests/test_security.py`) | 15 | pass |
| Backend workflows (`tests/test_workflows.py`) | 8 | pass |
| Frontend dictionary (`src/i18n/dict.test.ts`) | 5 | pass |
| **Total** | **43** | **pass** |

Reproduce with `cd backend && pytest -q` and `cd frontend && npm test`. The backend suite was also
run against a freshly created, empty database to confirm it does not depend on leftover state from
an earlier run.

## What is actually verified

### Analysis engine
- Arabic ↔ English name matching: `محمد بن سالم البلوشي` ↔ `Mohammed bin Salim Al Balushi` scores
  1.00; two different people score below 0.5; a single differing given name inside an otherwise
  identical five-token name scores 0 (the per-token floor stops averaging a mismatch away).
- Diacritics and alef forms normalise to the same skeleton.
- Fusion: no signals → monitor and a score of 0; two signals sharing one evidence record score no
  higher than one alone, while two independent signals score higher; a failed agent never routes to
  monitor silently; one strong indicator alone reaches human review.
- Ingestion validation rejects a timestamp without a timezone, a non-numeric amount, and a duplicate
  identifier inside the same file; column mapping renames source columns.

### Security
- Unauthenticated requests get 401; no data leaks in the error.
- An unknown username and a wrong password return the **same** message and status.
- Five failed attempts lock the account (HTTP 423); an administrator can unlock it, and both the
  lock and the unlock are audited.
- A state-changing request without the CSRF header, or with a forged one, is refused.
- Logging out revokes the session server-side.
- **Row-level security**: a database session with no tenant context sees 0 customers and 0 cases.
  A session bound to tenant B sees 0 of tenant A's customers *even when it asks for them by
  tenant id*.
- The runtime database role cannot read the `evaluation` schema, cannot `DELETE` from
  `audit_events`, and cannot `UPDATE` them. All three raise permission errors from PostgreSQL, not
  from application code.
- Cross-tenant reads return **404**, not 403, so existence is not disclosed.
- Role separation: a branch officer gets 403 on customers and cases; an auditor can read the audit
  log but not customers; an analyst cannot read the audit log or manage users, and sees only cases
  assigned to them.
- An administrator cannot grant themselves a role, and cannot create a platform-operator account
  inside an institution tenant.
- Revealing a masked registration number requires the permission *and* a reason, and the reveal
  appears in the audit log.
- The audit hash chain verifies intact over every event written during the test run.
- Rate limiting returns 429 with a `Retry-After` header.
- TOTP enrolment works end to end: a wrong code is rejected, a correct one enables MFA, and a new
  sign-in then cannot read data until the second factor is supplied.
- The simulation lab is refused in a non-synthetic tenant.

### Workflows
- **Full case lifecycle**: assign → start review → request branch verification → branch responds →
  analyst accepts → automatic re-analysis → propose closure → manager approves. Each step asserts
  the resulting state, and the audit log is checked for the whole chain at the end.
- Optimistic concurrency: a transition sent with a stale version returns 409.
- An analyst who is not assigned gets 404 for the case.
- **The branch officer's view contains exactly ten fields** and nothing about risk, score, priority,
  alerts or reports — asserted by comparing the key set, not by searching text.
- A branch officer cannot answer a field that was not requested (422).
- Separation of duties: an analyst cannot approve their own proposed closure; a report author
  cannot approve their own report; a policy proposer cannot approve their own policy change.
- Committee: quorum is enforced (409 below it), and an unassigned committee member cannot vote
  (404).
- Reports: cannot be exported before approval; the draft notice and "not submitted" statement are
  present in the export.
- Policy governance: an invalid threshold ordering is rejected; submission is blocked until the
  replay comparison exists; approval by a second person works; a late second decision is refused.
- Ingestion: uploading the same file twice returns the same batch; invalid rows are counted and
  committing a batch with no valid rows is refused.
- Uploads: a Windows executable renamed `invoice.pdf` is rejected on its magic bytes; a legitimate
  UTF-8 Arabic text file is accepted; a branch officer from another branch cannot download it (404).
- An identity decision never merges records — it records the decision and queues re-analysis; a
  second decision on the same candidate is refused.

## Deployment verification

The full Compose stack was brought up and exercised once, by hand, on 2026-12-12:

- `docker compose up -d --build` → `db`, `redis`, `api`, `worker`, `web` all reach a healthy state.
- `rasd.cli migrate` applied all four migrations to an empty database.
- `rasd.cli bootstrap` created the three tenants and their users.
- `rasd.cli generate --customers 2000` and `rasd.cli analyze` completed through the container.
- `GET /api/v1/health/ready` reported `database: ok`, `schema_version: 0004` and
  `rate_limiter: redis` — confirming the Redis-backed limiter is active in the stack, not the
  in-process fallback.
- Signing in through nginx on port 8080 worked, the Arabic interface rendered, and a deep link to
  `/quality` resolved through the SPA fallback with no console errors.
- A re-analysis queued from the API was claimed and completed by the **worker container** within
  seconds, confirming the queue works across processes.

The images were built with the development container's TLS proxy certificate injected, because this
sandbox intercepts HTTPS. That changes how packages are fetched during the build, not what is
installed or how the application runs.

**ARM64 (Apple Silicon).** The backend image was also built for `linux/arm64` under QEMU emulation
and run: `uname -m` reports `aarch64`, the native extensions (psycopg, Argon2, cryptography,
SQLAlchemy, pydantic-core) all import, the app assembles its 97 routes, a session without tenant
context sees 0 customers while one with context sees 300, and `run_analysis` over those 300 produced
270 monitor / 20 verification / 10 human review. Agent latency measured 6.3 ms p50 there versus
0.06 ms on x86_64 — that gap is QEMU emulating ARM on an x86 host, not a property of ARM hardware.

## What is NOT tested

Be aware of these gaps before trusting the suite.

- **No browser automation suite.** The interface was driven manually through a headless browser and
  screenshotted across five roles and both languages, but there are no committed end-to-end UI
  tests. A regression in a React component would not fail CI.
- **No load or soak testing.** Throughput was measured once, single-process, on one machine.
  Concurrency limits, connection-pool exhaustion and worker contention are unmeasured.
- **No penetration test.** No fuzzing, no authenticated attack simulation, no dependency
  supply-chain review beyond `pip-audit` and `npm audit` running advisory-only in CI.
**Responsive layout.** Checked on emulated iPhone 15 Pro (393 px), iPhone SE (320 px), Pixel 7
(412 px), iPad portrait (810 px) and iPad landscape (1080 px): no horizontal overflow at any size,
no console errors, the navigation drawer hides by default and opens on every narrow viewport, and
the sidebar stays permanently visible at 1080 px and above. Emulated viewports, not physical
devices — touch ergonomics and real Safari/Chrome mobile behaviour are untested.

- **No accessibility audit tooling.** Contrast ratios and focus order were designed to meet WCAG AA
  and checked by eye; no automated axe/Lighthouse run is committed.
- **Docker images are not built in CI.** They were built and run by hand (see "Deployment
  verification" below), but a change that breaks the build would not fail CI.
- **Arabic translation quality** is asserted for *coverage* (every English key has an Arabic one,
  with matching placeholders) but not for correctness by a native-speaking reviewer.
- **The `mypy` type check runs advisory-only** in CI because annotations are incomplete — it
  currently reports about 25 findings, mostly SQLAlchemy typing stubs and missing annotations on
  local variables. None are known to be real defects, but none have been individually triaged
  either.
- Database failover, backup/restore, and migration rollback on a populated database are untested.
