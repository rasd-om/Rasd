# API contract

Base path `/api/v1`. All responses are JSON unless a download is requested. The interactive
OpenAPI documentation is served at `/api/v1/docs` outside production.

## Conventions

**Authentication.** A session cookie (`rasd_session`, httpOnly, SameSite=Strict). Obtain it from
`POST /auth/login`. There is no bearer-token or API-key flow in this build.

**CSRF.** Every unsafe method (`POST`, `PUT`, `PATCH`, `DELETE`) must send the value of the
`rasd_csrf` cookie in the `X-CSRF-Token` header. `POST /auth/login` returns the same value in its
body for convenience.

**Errors.** Always this shape:

```json
{ "error": { "code": "version_conflict", "message": "…", "request_id": "…", "details": { } } }
```

| Status | When |
| --- | --- |
| `400` | Malformed request |
| `401` | Not authenticated, session expired, or second factor required |
| `403` | Authenticated but not permitted, CSRF failure, or password change required |
| `404` | Not found — **also returned instead of 403 for another tenant's or another analyst's records**, so existence is not disclosed |
| `409` | Conflict: stale version, invalid state transition, quorum not met, duplicate |
| `413` | Body larger than the upload limit |
| `415` | Unsupported content type |
| `422` | Validation failed; `details` lists the fields |
| `423` | Account locked |
| `429` | Rate limited; `Retry-After` header gives the seconds to wait |
| `503` | Not ready (health endpoint only) |

**Request ids.** Every response carries `X-Request-ID`. Send your own in `X-Request-ID` to have it
echoed; it appears in the logs and in the audit record for the action.

**Pagination.** List endpoints take `limit` (1–200, default 50), `cursor` and `sort`
(`field` or `-field`). They return:

```json
{ "items": [ ], "total": 1234, "limit": 50, "next_cursor": "MTAw" }
```

`next_cursor` is `null` on the last page. An invalid `sort` returns 422 listing the allowed fields.

**Long operations** return `202` with `{"job_id": "…", "status": "queued"}`. Poll
`GET /jobs/{id}` for progress.

**Idempotency.** Send `Idempotency-Key` (8–120 safe characters) on `POST` requests that create
things. Replaying the same key with the same body returns the first response; replaying it with a
different body returns 422.

**Optimistic concurrency.** Case transitions require `expected_version` in the body (or an
`If-Match` header carrying the version). A mismatch returns 409 with the current version in
`details`.

**Reasons.** Actions with compliance significance require a `reason` of at least 5 characters,
which is stored in the audit log: closures, approvals, rejections, dismissals, PII reveals,
exports, policy actions, identity and quality decisions.

## Endpoints

```
GET    /alerts
POST   /alerts/group
POST   /alerts/{aid}/dismiss
GET    /analysis/runs
POST   /analysis/runs
GET    /assignable-users
GET    /audit
POST   /audit/verify-chain
POST   /auth/login
POST   /auth/logout
GET    /auth/me
POST   /auth/mfa/enable
POST   /auth/mfa/setup
POST   /auth/mfa/verify
POST   /auth/password
GET    /auth/sessions
POST   /auth/sessions/{session_id}/revoke
GET    /behavior-snapshots
POST   /behavior-snapshots/{sid}/decide
GET    /branch/inbox
GET    /branch/requests/{vrid}
POST   /branch/requests/{vrid}/respond
GET    /cases
GET    /cases/{case_id}
POST   /cases/{case_id}/committee-decisions
POST   /cases/{case_id}/notes
POST   /cases/{case_id}/tasks
PATCH  /cases/{case_id}/tasks/{task_id}
POST   /cases/{case_id}/transitions
GET    /committee/queue
POST   /context-events/{ceid}/verify
GET    /customers
GET    /customers/{cid}
POST   /customers/{cid}/analyze
GET    /customers/{cid}/assessments
GET    /customers/{cid}/assets
GET    /customers/{cid}/behavior
GET    /customers/{cid}/graph
GET    /customers/{cid}/profile-versions
POST   /customers/{cid}/reveal
GET    /customers/{cid}/trade
GET    /customers/{cid}/transactions
GET    /dashboard
GET    /digital-asset-events
GET    /docs
POST   /documents
GET    /documents/{did}
GET    /documents/{did}/content
POST   /evidence/batch
GET    /evidence/{eid}
GET    /health/live
GET    /health/ready
GET    /identity-candidates
POST   /identity-candidates/{icid}/decide
GET    /ingestion/batches
POST   /ingestion/batches
GET    /ingestion/batches/{bid}
POST   /ingestion/batches/{bid}/commit
GET    /ingestion/schemas
GET    /jobs
GET    /jobs/{jid}
POST   /jobs/{jid}/retry
GET    /notifications
POST   /notifications/read
GET    /policies
POST   /policies
GET    /policies/{pid}
POST   /policies/{pid}/actions
GET    /quality/issues
POST   /quality/issues/{qid}/actions
GET    /quality/summary
GET    /reports
POST   /reports
GET    /reports/{rid}
POST   /reports/{rid}/decision
POST   /reports/{rid}/export
PUT    /reports/{rid}/narrative
POST   /reports/{rid}/submit
GET    /roles
GET    /simulation/runs
POST   /simulation/runs
GET    /simulation/runs/{sid}
GET    /sources
GET    /system/health
GET    /tenant
GET    /trade-records
POST   /trade-records/{tid}/review
GET    /users
POST   /users
PATCH  /users/{uid}
GET    /verification-requests
POST   /verification-requests
GET    /verification-requests/{vrid}
POST   /verification-responses/{rid}/review
GET    /verification/options
GET    /docs/oauth2-redirect
```

## Health

`GET /health/live` returns `{"status":"ok"}` as soon as the process is up — use it for liveness.

`GET /health/ready` checks the database and reports the applied schema version and which rate-limit
backend is active. It returns `503` when the database is unreachable — use it for readiness and for
load-balancer membership.

## Example: moving a case forward

```bash
curl -s -X POST https://rasd.example/api/v1/cases/$CASE_ID/transitions \
  -H "Content-Type: application/json" \
  -H "X-CSRF-Token: $CSRF" \
  -H "Idempotency-Key: close-$CASE_ID-1" \
  -b cookies.txt \
  -d '{"action":"propose_closure","outcome":"no_further_action","reason":"Activity explained by verified sale of property","expected_version":4}'
```

A successful response returns the new status and the new `lock_version`. Send that value as
`expected_version` on the next transition.
