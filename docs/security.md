# Security model

Defence in depth, with the most important controls enforced by PostgreSQL rather than by
application code, so a bug in a service cannot quietly bypass them.

## Tenant isolation (three independent layers)

1. **Row-level security.** Every tenant-scoped table has `FORCE ROW LEVEL SECURITY` and a policy
   `tenant_id = rasd_current_tenant()`. The runtime role is `NOBYPASSRLS`, so it cannot be turned
   off at runtime. The tenant is set per transaction with `set_config('app.tenant_id', …, true)`,
   re-applied automatically at the start of **every** transaction on a session (SQLAlchemy
   `after_begin`), so a commit inside a request can never drop the context.
2. **Composite foreign keys.** Child rows reference `(tenant_id, id)`, not `id`, so a row cannot
   point at a parent in another tenant even if application code tries.
3. **Service-layer filters.** Queries filter by tenant anyway. Verified by tests that bind a
   session to tenant B and ask explicitly for tenant A's rows: zero returned.

A request for another tenant's record returns **404, not 403**, so the existence of a record is
never disclosed.

## Database roles (least privilege)

| Role | What it may do |
| --- | --- |
| `rasd_owner` | Owns the schema. Used only for migrations, seeding and dataset generation. The API process never connects as this role. |
| `rasd_app` | The runtime role. `NOBYPASSRLS`. `SELECT`/`INSERT`/`UPDATE` on business tables, **no `DELETE`** on history tables, `SELECT`+`INSERT` only on `audit_events`, and no access at all to the `evaluation` schema. |
| `rasd_eval` | `SELECT` on the `evaluation` schema only. Used solely by the benchmark scorer so that labels cannot leak into analysis. |

Privileged operations the runtime role needs but must not be given broadly (authentication lookup,
job claiming, system statistics, audit-chain verification) are `SECURITY DEFINER` functions with
`search_path` pinned and `EXECUTE` granted only to `rasd_app`.

## Audit log

Append-only and tamper-evident:

- A statement-level trigger raises on `UPDATE`, `DELETE` and `TRUNCATE`.
- Grants give `rasd_app` only `SELECT` and `INSERT`.
- A `BEFORE INSERT` trigger hash-chains each row: `hash = sha256(prev_hash ‖ row)`, serialised per
  tenant with an advisory lock. `rasd_verify_audit_chain()` walks the chain and reports the first
  broken row; the auditor can run it from the interface.
- Denied actions are written in a **separate transaction**, so a rollback cannot erase the record of
  an attempt.
- Change summaries are redacted before storage (passwords, tokens, identifiers, MFA secrets).

This detects tampering through the application and through the runtime role. It does not stop a
database superuser or someone with filesystem access from rewriting history — for that you need
off-box log shipping, which this build does not include.

## Authentication and sessions

- **Argon2id** password hashing (`argon2-cffi` defaults), with a dummy verification on unknown
  usernames so timing does not reveal whether an account exists.
- Unknown username and wrong password return an identical message and status.
- Account lockout after 5 failures for 15 minutes; both lock and unlock are audited.
- Password policy: at least 12 characters, upper and lower case, a digit, a symbol, not a common
  password, not the username.
- **Opaque session tokens** (32 random bytes), stored only as a SHA-256 hash. Set in an
  `httpOnly`, `SameSite=Strict`, `Secure` (in production) cookie. No JWT, so revocation is
  immediate and server-side.
- Idle timeout (30 minutes) and absolute timeout (8 hours), both checked server-side.
- **TOTP second factor**, required for privileged roles in production (enforced at startup: the
  application refuses to boot in production without it). The session is **rotated** after the second
  factor, so a pre-MFA token can never become fully authenticated.
- Changing a password revokes every other session of that user.

## CSRF

Double-submit: a random value is set in a readable cookie and must be echoed in the `X-CSRF-Token`
header on every unsafe method. Compared in constant time against a stored hash. With
`SameSite=Strict` cookies this is belt and braces.

## Authorization

Deny by default. Nine roles, around forty fine-grained permissions, declared per route and
re-checked in the service layer. Beyond permissions, the services enforce:

- **Assignment**: an analyst sees only cases they own or are assigned to.
- **Separation of duties**: nobody approves their own closure, report or policy change; committee
  decisions need an assigned member and a quorum.
- **Minimum necessary**: the branch officer's payload contains exactly the fields being verified,
  the customer's name, identifier and branch — no score, no alert, no case, no report.
- **Tenant-kind restrictions**: platform roles only in the platform tenant, simulation roles only in
  synthetic tenants.

## Data protection

- Registration numbers are encrypted at rest with Fernet (AES-128-CBC + HMAC) and additionally
  stored as a keyed HMAC so records can be matched without decrypting.
- Identifiers are masked by default in the interface; revealing one needs the `pii.reveal`
  permission **and** a written reason, and is audited.
- Uploads are checked for size, extension, magic bytes and UTF-8 validity, scanned by ClamAV when
  configured, stored content-addressed with mode `0600` under a per-tenant prefix, and verified by
  checksum on read. Download re-checks the tenant prefix and the caller's scope.
- Exports record who, what, why and a checksum of the exported bytes.

## Transport and HTTP

Security headers on every response: `Content-Security-Policy` (`default-src 'none'`),
`X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
`Permissions-Policy`, `Cross-Origin-Opener-Policy`, `Cache-Control: no-store`, and HSTS when
cookies are secure. Trusted-host checking and an explicit CORS allow-list. Rate limiting per client
address, with a much stricter bucket for authentication endpoints. Request bodies are capped.

Every response carries a request id, which also appears in the structured JSON logs and in the audit
record, so a user-reported error can be traced without searching by content.

## Integrity of the analysis itself

- Deterministic rules. No machine-learned model, no external language model: customer data never
  leaves the deployment, and `external_llm_enabled` must be false for the application to start in
  production.
- Every run snapshots its inputs and the policy version, and hashes the snapshot, so a past decision
  can be explained with the policy that produced it.
- Policy changes are versioned, replayed against stored data to show what would change, and approved
  by a second person before activation.
- Evidence identifiers are deterministic (`uuid5` of tenant and a dedup key), so the same underlying
  fact is one evidence record, and fusion can count correlated evidence once.

## Read next

[security-limitations.md](security-limitations.md) — what this model does **not** cover.
