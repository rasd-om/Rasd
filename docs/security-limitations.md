# Security limitations

What this build does **not** protect against. Read it before putting anything real near this system.

## Not assessed at all

- **No penetration test, no independent security review, no threat-modelling workshop.** The
  controls in [security.md](security.md) were designed and tested by the same people who wrote them.
- **No regulatory assessment.** Nothing here has been reviewed against the AML/CFT rules of Oman or
  any other jurisdiction, nor against any standard (ISO 27001, SOC 2, PCI DSS, NIST). Any mention of
  a regulator in this repository is describing a workflow, not claiming compliance.
- **No formal verification of the analysis logic** against real typologies by a financial-crime
  specialist.

## Known gaps in the implementation

1. **Secrets live in environment variables.** There is no integration with a secrets manager
   (Vault, AWS Secrets Manager, Azure Key Vault). Anyone who can read the container environment or
   the `.env` file has the database passwords and the field-encryption key.
2. **One encryption key, no rotation.** `RASD_FIELD_ENCRYPTION_KEY` encrypts every protected field.
   There is no key versioning and no re-encryption path, so rotating it would make existing
   ciphertext unreadable.
3. **Encryption is application-level only.** Database files, backups and WAL are not encrypted by
   this project; use encrypted volumes and encrypted backups.
4. **A database superuser can rewrite the audit log.** The append-only triggers and grants stop the
   application and its runtime role. They do not stop someone with superuser rights or filesystem
   access. Real tamper-evidence needs the log shipped off-box to append-only storage within seconds.
   That is not implemented.
5. **No transport encryption inside the deployment.** The Compose file terminates nothing: nginx
   serves plain HTTP on port 8080, and nginx-to-API traffic is plain HTTP. Put a TLS-terminating
   proxy in front, and use TLS to PostgreSQL, before this touches a network you do not control.
6. **Rate limiting falls back to per-process memory** when Redis is unavailable, which means the
   effective limit multiplies by the number of API replicas. The readiness endpoint reports which
   backend is in use.
7. **No account-recovery flow.** A locked-out administrator needs another administrator, or direct
   database access. There is no email verification, no self-service reset, and no break-glass
   procedure.
8. **No identity-provider integration.** There is no SAML/OIDC single sign-on, so accounts are
   local to RASD and are not disabled automatically when someone leaves the institution. The
   `idp_subject` column exists but nothing uses it.
9. **Antivirus is optional.** Without a ClamAV host configured, uploads get format, size and
   magic-byte checks only. A malicious PDF that is a structurally valid PDF will be stored.
10. **Documents are served from the API process**, not through signed URLs, so a large download
    occupies a worker thread.
11. **No per-record field-level access control.** Permissions are per route and per role; two
    analysts with the same role see the same fields.
12. **The audit log has no retention or archival policy implemented.** It grows without bound.
13. **Session tokens are not bound to a device or address.** A stolen cookie works from anywhere
    until it expires or is revoked.
14. **No automated dependency pinning or SBOM.** `pip-audit` and `npm audit` run in CI in advisory
    mode only — they report, they do not block.

## Limits of the analysis engine

1. **It only sees what it is given.** Cash outside the banking system, informal value transfer and
   activity at other institutions are invisible. The agents cannot flag what was never ingested.
2. **Deterministic rules can be learned and evaded.** Someone who knows the thresholds (ratio ≥ 3,
   z ≥ 4, absolute increase ≥ 4,000; trade tolerance 4%; unit-price ratio 2.5) can stay under them.
   Thresholds are policy-versioned precisely so they can be changed, but a static rule set is a
   static target.
3. **Scores rank evidence; they do not establish wrongdoing.** The interface says so on every screen
   that shows one, and the report template repeats it. A high score means "a person should look at
   this with these facts in hand".
4. **Screening is a synthetic list.** The demo screening entries are generated names. There is no
   integration with a real sanctions or PEP provider, and no fuzzy-matching tuning against one.
5. **Peer comparison needs volume.** Seasonal indices need at least 20 customers with 10 months of
   history in an industry; unit-price medians need at least 20 trade records for a goods category.
   Below that, the engine abstains rather than guessing — which means thin segments get less
   coverage.
6. **New customers get no behavioural baseline** until four months of history exist. They are
   monitored, not analysed, and the interface says so.
7. **Identity resolution never merges records automatically.** A human decision is recorded and
   re-analysis is queued. Duplicate customers therefore persist until someone acts.
8. **Correlated-evidence handling is a heuristic.** Signals sharing an evidence record are unioned
   and combined by noisy-OR. That is more defensible than adding weights, but it is not a
   calibrated probability, and the output is not a likelihood.

## Operational gaps

- No backup or restore procedure, and no tested disaster recovery.
- No monitoring, alerting or on-call integration; the health endpoints exist but nothing scrapes
  them.
- No horizontal-scaling guidance; the worker is a single process in the Compose file.
- Migrations have `downgrade` paths written but they are untested against a populated database.
- No multi-region, no read replicas, no connection-pool tuning for load.

## If you want to take this further

In rough priority order: put TLS everywhere; move secrets into a managed vault; ship the audit log
off-box; commission a penetration test; integrate a real screening provider; add single sign-on;
build backup, restore and monitoring; then have a financial-crime specialist review the typologies
against the institution's own risk assessment.
