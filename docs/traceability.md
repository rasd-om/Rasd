# Traceability matrix

Specification requirement → where it is implemented → how it was verified. "Verified" means an
automated test or a recorded measurement, not an opinion. Where something is partial or unverified,
it says so.

Legend: **✅ done and tested** · **◐ done, not automatically tested** · **✖ not implemented**

## 1. Analysis agents

| Requirement | Implementation | Verification |
| --- | --- | --- |
| A1: KYC completeness per entity type | `rasd/agents/identity.py` `field_state`, required-field matrix in policy | ✅ unit + full-population run |
| A1: KYC staleness | `identity.kyc_stale` (policy `kyc_stale_days`, default 730) | ✅ 500 stale profiles detected in the dataset |
| A1: expired identity documents | `identity.document_expired` | ✅ 400 detected |
| A1: Arabic ↔ English name matching | `rasd/agents/normalize.py` cross-script skeleton | ✅ `test_unit.py::test_cross_script_names_match` |
| A1: duplicate customer records | `identity.possible_duplicate_record` + `services/identity_resolution.py` | ✅ exact-identifier groups found; decision never merges |
| A1: conflicting identifiers | `identity.conflicting_identifier` | ✅ 100 contradictions raised as quality issues |
| A1: screening-list candidates | `identity.screening_candidate`; synthetic list | ◐ works on synthetic list; **no real provider** |
| A1: degraded when screening unavailable | `identity.screening_unavailable` → agent `degraded` | ✅ `test_fusion_degraded_agent_never_silently_monitors` |
| A2: beneficial-ownership conflicts | `rasd/agents/relationship.py` `ownership` | ✅ conflicts and unknown ownership raised |
| A2: ownership unknown ≠ ownership conflict | `ownership_pct IS NULL` means unknown; separate quality signal | ✅ distinct signals asserted in dataset run |
| A2: trade document completeness | `trade` block, `document_status` | ✅ 500 missing-document cases |
| A2: invoice ↔ shipment contradiction | `trade.document_contradiction` | ✅ 1,008 contradictions |
| A2: invoice ↔ payment amount mismatch | `trade.amount_mismatch` (tolerance 4%) | ✅ benchmark family recall 1.000 |
| A2: unit price vs peer median | `trade.price_anomaly` (ratio 2.5, needs ≥20 peers) | ✅ detected; abstains below peer threshold |
| A2: third-party payment | `trade.third_party_payment` | ✅ |
| A2: grace period before "missing document" | `payment_grace_days` (45) `mature` check | ✅ regression found and fixed during the dataset run |
| A2: digital-asset provenance | `assets` block; documented / partial / missing / conflicting / unavailable | ✅ benchmark family recall 1.000 |
| A2: licensed vs unlicensed provider | `provider_licensed` surfaced in UI and evidence | ◐ shown; not separately tested |
| A3: per-customer baseline, not fixed threshold | `rasd/agents/behavior.py` `baseline_stats` (median/MAD over 12 months) | ✅ 0.963 recall on the behaviour family |
| A3: seasonal deseasonalisation by industry | `compute_peer_stats` seasonal index (needs ≥20 customers, ≥10 months) | ✅ seasonal industries in the generator do not false-alert |
| A3: abstain without enough history | `min_history_months` = 4 → `behavior.sparse_history` | ✅ sparse-history customers route to monitor |
| A3: verified context explains a deviation | `deviation_explained_by_verified_context` (opposing signal) | ✅ end-to-end in `test_case_lifecycle_with_branch_verification` |
| A3: sustained verified change proposes a new baseline | `sustained_verified_change` → proposed `behavior_snapshot` | ✅ proposals appear; approval requires a second person |
| A3: unverified context requests verification | `behavior.context_unverified` → `verification_needed` | ✅ |
| A3: exceeds declared profile | `behavior.exceeds_declared_profile` | ✅ |
| Fusion: correlated evidence counted once | `rasd/agents/fusion.py` evidence grouping + noisy-OR | ✅ `test_fusion_counts_shared_evidence_once` |
| Fusion: routes monitor / verification / human review | `fuse()` thresholds 25 / 55, urgent at 85 | ✅ three-way routing accuracy 0.993 on the test split |
| Fusion: rationale and contradictions | `FusionResult.rationale`, `.contradictions` | ✅ shown per signal with evidence links |
| Fusion: a failed agent never routes to monitor | `degraded_agents` forces `verification_needed` | ✅ unit test |

## 2. Case lifecycle and workflow

| Requirement | Implementation | Verification |
| --- | --- | --- |
| Alert deduplication with occurrence counting | `services/analysis.py::_persist_alerts_cases`, `dedup_key` | ✅ re-runs increment, do not duplicate |
| Mandatory upstream alerts cannot be dismissed | `alerts/{id}/dismiss` refuses `mandatory` | ◐ enforced; not separately tested |
| Case states and transitions | `services/cases.py` `TRANSITIONS` | ✅ full lifecycle test |
| SLA with escalation to managers | `sla_check` job every 5 minutes | ◐ job runs; escalation not time-travel tested |
| Optimistic concurrency on case changes | `lock_version` + `expected_version` | ✅ stale version → 409 |
| Analyst sees only assigned cases | `can_view` + `get_case_for` → 404 | ✅ |
| No self-approval of closures | `approve_closure` / `finalize_committee` reject proposer and owner | ✅ |
| Committee quorum | `finalize_committee` counts decisions | ✅ 409 below quorum |
| Only assigned committee members may vote | `record_committee_decision` | ✅ 404 for an outsider |
| Time accounting (human / external / machine) | `_account_time` on each transition | ◐ accrued and displayed; approximate (see known issues) |
| Case notes, tasks, assignment history | `case_notes`, `case_tasks`, `case_assignments` | ◐ exercised manually, not asserted |
| Re-analysis from a case returns it to the analyst | `case.reanalyze` job + `reanalysis_complete` | ✅ asserted in the lifecycle test |

## 3. Branch verification

| Requirement | Implementation | Verification |
| --- | --- | --- |
| Verification request with reference, due date, SLA | `services/verification.py::create_request` | ✅ |
| Routed to the customer's branch officer automatically | `_branch_officer_for` | ✅ |
| **Branch sees only what it needs** | `branch_view` | ✅ exact key set asserted — no score, alert, case or report |
| Branch may answer only requested fields | `submit_response` | ✅ 422 on anything else |
| "Not available" needs an explanation | `unavailable` requires text | ✅ |
| Documents attached by the responder only | `submit_response` checks `uploaded_by` | ✅ |
| Reviewer ≠ responder | `review_response` | ✅ |
| Accepting creates a verified profile version | `new_profile_version(verified=True)` | ✅ lifecycle test |
| Accepting resolves the quality issues it covers | `review_response` | ✅ |
| Accepting triggers re-analysis | enqueues `case.reanalyze` / `analysis.run` | ✅ |
| Rejecting returns the request to the branch | `vr.status = "open"` + notification | ◐ implemented; not asserted |

## 4. Reports

| Requirement | Implementation | Verification |
| --- | --- | --- |
| Draft built from stored evidence only | `services/reports.py::build_content` | ✅ facts / indicators / counter-evidence / missing, each with evidence ids |
| Counter-evidence shown, not hidden | `counter_evidence` section | ✅ present in export |
| Missing evidence listed explicitly | `missing_evidence` | ✅ |
| Versioned with change notes | `report_versions` | ✅ optimistic check tested |
| Approved by someone other than the author | `decide()` | ✅ 403 on self-approval |
| Export records who, why and a checksum | `ExportRecord` + audit | ✅ |
| **Never auto-submitted to any authority** | `submitted_externally` always false; notice in every export | ✅ asserted in the export test |

## 5. Data ingestion and quality

| Requirement | Implementation | Verification |
| --- | --- | --- |
| CSV and JSON batches with column mapping | `services/ingestion.py` | ✅ mapping test |
| Validate before commit; nothing partial | staged → validated → committed | ✅ commit refused with 0 valid rows |
| Per-row errors with codes and row numbers | `ingestion_errors` | ✅ surfaced in the wizard |
| Count reconciliation (total = valid + rejected + duplicate) | `validate_batch` | ✅ mismatch marks the batch failed |
| Duplicate file detection by checksum | `stage()` | ✅ same file twice → same batch |
| Timestamps must carry a timezone | `_convert` | ✅ unit test |
| Ingestion never overwrites a verified profile | `_commit_customer` raises a contradiction issue | ◐ implemented; dataset-level, not unit tested |
| Data-quality issues with severity, owner, due date | `data_quality_issues` | ✅ 4,554 open issues in the demo tenant |
| Profile gaps resolve only through verification | `issue_action` refuses manual resolve for profile facts | ◐ enforced; not separately tested |
| Source freshness visible | `rasd_system_stats` staleness | ◐ displayed on two screens |

## 6. Security

Every row here is covered in [security.md](security.md) and tested in `tests/test_security.py`.

| Requirement | Implementation | Verification |
| --- | --- | --- |
| Multi-tenant isolation | RLS + composite FKs + service filters | ✅ cross-tenant read returns 0 rows / 404 |
| Least-privilege database roles | three roles; runtime cannot read labels or delete audit | ✅ all three refusals asserted |
| Append-only, hash-chained audit | triggers + grants + `rasd_verify_audit_chain()` | ✅ chain verified intact; UPDATE/DELETE refused |
| Denied attempts recorded | `audit_denied` in its own transaction | ✅ |
| Argon2id passwords, policy enforced | `security/crypto.py` | ✅ |
| Identical response for unknown user and bad password | `login` | ✅ |
| Lockout after repeated failures | 5 attempts / 15 minutes | ✅ 423 then administrator unlock |
| TOTP second factor; session rotated after it | `auth/mfa/*` | ✅ full enrolment test |
| MFA mandatory for privileged roles in production | startup guard | ✅ `test_production_refuses_insecure_settings` |
| httpOnly, SameSite=Strict, Secure cookies | `_set_cookies` | ◐ flags set; browser behaviour not tested |
| CSRF double-submit | `load_principal` | ✅ missing and forged both refused |
| RBAC, deny by default | `security/rbac.py`, per-route permissions | ✅ four roles asserted |
| No self-granted roles | `_check_roles` | ✅ 403 |
| PII masked; reveal needs permission + reason + audit | `mask_identifier`, `/customers/{id}/reveal` | ✅ |
| Field encryption at rest | Fernet + HMAC for matching | ✅ round-trip test |
| Upload validation and optional antivirus | `services/storage.py` | ✅ disguised executable rejected |
| Rate limiting | `api/ratelimit.py`, stricter on auth | ✅ 429 + `Retry-After` |
| Security headers and CSP | `main.py` | ◐ asserted on health; not per route |
| Request ids through logs and audit | `request_id_var` | ✅ present in every response |
| No external LLM; refuses to start if enabled in production | config guard | ✅ |

## 7. Interface

| Requirement | Implementation | Verification |
| --- | --- | --- |
| Arabic RTL and English LTR, complete | `src/i18n/`, logical CSS properties | ✅ parity test; both directions screenshotted |
| Dark tactile design tokens from the brief | `src/styles/global.css` | ◐ tokens match the specification; reviewed by eye |
| Press feedback 0.98 / 100–160 ms, reduced motion | `.btn:active`, `prefers-reduced-motion` | ◐ implemented |
| Risk never encoded by colour alone | every chip carries an icon and a label | ◐ implemented throughout |
| Loading, empty, error, permission-denied states | `Loading`, `Empty`, `ErrorState`, `Forbidden` | ◐ used on every screen |
| Server-side pagination everywhere | `DataTable` | ✅ exercised across screens |
| No fake buttons | navigation and actions are permission-filtered | ◐ absent features are absent, not disabled |
| Screens from the brief | login, command center, customers + 7 tabs, identity, graph, behaviour, trade, assets, alerts, case workspace, committee, branch inbox, verifications, import wizard, quality, reports, audit, users, policies, simulation lab, system health | ◐ all present; screenshotted across 5 roles |
| WCAG AA | contrast, focus rings, keyboard tabs, focus-trapped dialogs | ✖ **no automated audit** — see known issues |

## 8. Platform and operations

| Requirement | Implementation | Verification |
| --- | --- | --- |
| `/api/v1` with the documented error contract | `main.py` + routers | ✅ |
| `202` + job id for long operations | analysis, ingestion, simulation, policy replay | ✅ |
| Health live / ready | `/health/live`, `/health/ready` | ✅ |
| Idempotency keys | `Idempotency-Key` header | ✅ replay returns the first result |
| Durable job queue with retry and dead-letter | `services/jobs.py` | ✅ exercised by every integration test |
| Policy versioning with replay and two-person approval | `services/policy_replay.py`, `/policies/*` | ✅ |
| Simulation: exactly 50,000 customers, ~1M transactions, 12 months | `rasd/simulation/generator.py` | ✅ 50,000 / 1,080,387 / 13 months |
| Benchmark against a documented baseline | `rasd/simulation/benchmark.py` | ✅ [benchmark-report.md](benchmark-report.md) |
| Hardware recorded with results | `hardware()` stored on each run | ✅ |
| Demo workflow state seeded through the real services | `rasd.cli demo` | ✅ 40 cases, 10 verification requests, reports and closures seeded under the usual rules |
| Train/validation/test split, labels hidden from runtime | `evaluation` schema, `rasd_eval` role | ✅ runtime role refused access |
| Docker Compose | `docker-compose.yml` | ✅ stack built and run end to end: migrate, bootstrap, generate, analyse, sign in through nginx, worker processed a queued job |
| CI pipeline | `.github/workflows/ci.yml` | ✅ runs on push; it caught a test-ordering bug that passed locally (see known-issues.md) |
| README, ADRs, limitations, known issues, reports | `docs/` | ✅ this set |

## 9. Explicitly out of scope in this build

Named here so nobody assumes they exist: single sign-on, a real screening provider, email or push
notifications, PDF report export, scheduled reports, customer merge, backup and restore, mobile
applications, and any claim of regulatory compliance. See
[known-issues.md](known-issues.md).
