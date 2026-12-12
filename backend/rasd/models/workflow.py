"""Ingestion, data quality, documents & evidence, analysis, alerts, cases, verification, reports, simulation."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Float, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from rasd.models.base import Base, TenantScoped

# ---------------------------------------------------------------- ingestion & quality


class IngestionBatch(TenantScoped, Base):
    __tablename__ = "ingestion_batches"
    __tenant_fks__ = (("source_id", "sources", None),)
    __extra_args__ = (UniqueConstraint("tenant_id", "source_id", "checksum", "kind", name="uq_batch_checksum"),)
    source_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(30))  # customers, accounts, transactions, trade_records, digital_asset_events, upstream_alerts
    filename: Mapped[str | None] = mapped_column(String(255))
    content_format: Mapped[str] = mapped_column(String(10))  # csv, json
    checksum: Mapped[str] = mapped_column(String(64))
    schema_version: Mapped[str] = mapped_column(String(20), default="1")
    status: Mapped[str] = mapped_column(String(20), default="staged")  # staged, validated, committing, committed, failed, rejected
    mapping: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    rows_total: Mapped[int] = mapped_column(Integer, default=0)
    rows_valid: Mapped[int] = mapped_column(Integer, default=0)
    rows_rejected: Mapped[int] = mapped_column(Integer, default=0)
    rows_duplicate: Mapped[int] = mapped_column(Integer, default=0)
    rows_committed: Mapped[int] = mapped_column(Integer, default=0)
    received_at: Mapped[datetime]
    validated_at: Mapped[datetime | None]
    committed_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None]
    object_key: Mapped[str | None] = mapped_column(String(300))
    error: Mapped[str | None] = mapped_column(Text)


class IngestionError(TenantScoped, Base):
    __tablename__ = "ingestion_errors"
    __tenant_fks__ = (("batch_id", "ingestion_batches", "CASCADE"),)
    batch_id: Mapped[uuid.UUID] = mapped_column(index=True)
    row_number: Mapped[int] = mapped_column(Integer)
    error_code: Mapped[str] = mapped_column(String(40))
    field: Mapped[str | None] = mapped_column(String(80))
    message: Mapped[str] = mapped_column(Text)
    raw: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))


class DataQualityIssue(TenantScoped, Base):
    __tablename__ = "data_quality_issues"
    __tenant_fks__ = (("customer_id", "customers", "CASCADE"),)
    __extra_args__ = (Index("ix_dq_tenant_status", "tenant_id", "status", "severity"),)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    record_type: Mapped[str] = mapped_column(String(40), default="customer_profile")
    record_id: Mapped[uuid.UUID | None]
    field: Mapped[str | None] = mapped_column(String(80))
    issue_type: Mapped[str] = mapped_column(String(30))  # missing, stale, contradictory, expired, invalid
    severity: Mapped[str] = mapped_column(String(10), default="medium")
    status: Mapped[str] = mapped_column(String(20), default="open")  # open, assigned, awaiting_verification, resolved, waived
    owner_id: Mapped[uuid.UUID | None]
    due_at: Mapped[datetime | None]
    reason: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[uuid.UUID | None]
    last_verified_at: Mapped[datetime | None]
    dedup_key: Mapped[str] = mapped_column(String(200))
    verification_request_id: Mapped[uuid.UUID | None]
    resolution: Mapped[str | None] = mapped_column(Text)
    resolved_by: Mapped[uuid.UUID | None]
    resolved_at: Mapped[datetime | None]


# ---------------------------------------------------------------- documents & evidence


class Document(TenantScoped, Base):
    __tablename__ = "documents"
    object_key: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    checksum: Mapped[str] = mapped_column(String(64), index=True)
    source: Mapped[str] = mapped_column(String(60))
    classification: Mapped[str] = mapped_column(String(30), default="confidential")
    access_scope: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))  # {"case_id":..., "verification_request_id":...}
    retention_until: Mapped[datetime | None]
    uploaded_by: Mapped[uuid.UUID | None]
    scan_status: Mapped[str] = mapped_column(String(30), default="pending")  # pending, clean, basic_checks_passed, rejected
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)


class Evidence(TenantScoped, Base):
    __tablename__ = "evidence"
    __extra_args__ = (
        Index("ix_evidence_subject", "tenant_id", "subject_type", "subject_id"),
        UniqueConstraint("tenant_id", "dedup_key", name="uq_evidence_dedup"),
    )
    subject_type: Mapped[str] = mapped_column(String(40))
    subject_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(60))
    source_table: Mapped[str] = mapped_column(String(60))
    source_record_id: Mapped[str] = mapped_column(String(80))
    source_version: Mapped[int | None] = mapped_column(Integer)
    document_id: Mapped[uuid.UUID | None]
    observed_at: Mapped[datetime]
    summary: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))  # {"key": i18n key, "params": {...}}
    data: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")
    verified_by: Mapped[uuid.UUID | None]
    verified_at: Mapped[datetime | None]
    classification: Mapped[str] = mapped_column(String(30), default="confidential")
    dedup_key: Mapped[str] = mapped_column(String(200))


# ---------------------------------------------------------------- behaviour baselines


class BehaviorSnapshot(TenantScoped, Base):
    __tablename__ = "behavior_snapshots"
    __tenant_fks__ = (("customer_id", "customers", "CASCADE"),)
    __extra_args__ = (UniqueConstraint("tenant_id", "customer_id", "baseline_version", name="uq_behavior_version"),)
    customer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    baseline_version: Mapped[int] = mapped_column(Integer)
    feature_version: Mapped[str] = mapped_column(String(20))
    window_start: Mapped[datetime]
    window_end: Mapped[datetime]
    baseline: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    uncertainty: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(20), default="active")  # active, proposed, superseded, rejected
    basis: Mapped[str] = mapped_column(String(40), default="historical")  # historical, approved_context_change
    last_verified_context: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    proposed_by: Mapped[uuid.UUID | None]
    approved_by: Mapped[uuid.UUID | None]
    approved_at: Mapped[datetime | None]
    reason: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------- identity resolution


class IdentityCandidate(TenantScoped, Base):
    __tablename__ = "identity_candidates"
    __extra_args__ = (UniqueConstraint("tenant_id", "entity_a_id", "entity_b_id", name="uq_identity_pair"),)
    entity_a_id: Mapped[uuid.UUID] = mapped_column(index=True)
    entity_b_id: Mapped[uuid.UUID] = mapped_column(index=True)
    customer_a_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    customer_b_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    match_kind: Mapped[str] = mapped_column(String(30))  # exact_identifier, name_similarity, identifier_conflict, screening
    score: Mapped[float] = mapped_column(Float)
    confidence: Mapped[str] = mapped_column(String(12))
    matched_fields: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    conflicts: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    status: Mapped[str] = mapped_column(String(30), default="pending")  # pending, confirmed, rejected, verification_requested
    decided_by: Mapped[uuid.UUID | None]
    decided_at: Mapped[datetime | None]
    reason: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------- analysis


class AnalysisRun(TenantScoped, Base):
    __tablename__ = "analysis_runs"
    __extra_args__ = (Index("ix_runs_subject", "tenant_id", "subject_id", "created_at"),)
    subject_type: Mapped[str] = mapped_column(String(30), default="customer")
    subject_id: Mapped[uuid.UUID]
    trigger: Mapped[str] = mapped_column(String(40))  # batch, incremental, profile_update, manual, case_reanalysis, simulation
    status: Mapped[str] = mapped_column(String(20), default="running")  # running, completed, partial, failed
    policy_version: Mapped[int] = mapped_column(Integer)
    engine_version: Mapped[str] = mapped_column(String(20))
    input_snapshot: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    job_id: Mapped[uuid.UUID | None]
    batch_ref: Mapped[str | None] = mapped_column(String(80), index=True)
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    duration_ms: Mapped[float | None] = mapped_column(Float)


class AgentResult(TenantScoped, Base):
    __tablename__ = "agent_results"
    __tenant_fks__ = (("run_id", "analysis_runs", "CASCADE"),)
    run_id: Mapped[uuid.UUID] = mapped_column(index=True)
    agent: Mapped[str] = mapped_column(String(30))  # identity, relationship, behavior
    agent_version: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))  # ok, abstained, degraded, failed
    signals: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    evidence_ids: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    counterevidence_ids: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    missing_fields: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    uncertainty: Mapped[str] = mapped_column(String(12))
    recommended_next_action: Mapped[str | None] = mapped_column(String(60))
    duration_ms: Mapped[float] = mapped_column(Float, default=0)
    error: Mapped[str | None] = mapped_column(Text)


class RiskAssessment(TenantScoped, Base):
    __tablename__ = "risk_assessments"
    __tenant_fks__ = (("run_id", "analysis_runs", "CASCADE"), ("customer_id", "customers", "CASCADE"))
    run_id: Mapped[uuid.UUID] = mapped_column(index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    policy_version: Mapped[int] = mapped_column(Integer)
    risk_indicator_score: Mapped[float] = mapped_column(Float)
    data_quality_score: Mapped[float] = mapped_column(Float)
    evidence_sufficiency: Mapped[str] = mapped_column(String(12))
    route: Mapped[str] = mapped_column(String(30))  # monitor, verification_needed, human_review
    priority: Mapped[str] = mapped_column(String(30))  # monitor, verification_needed, routine_review, priority_review, urgent
    recommended_next_action: Mapped[str] = mapped_column(String(60))
    categories: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    rationale: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    contradictions: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    degraded_agents: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)


class Alert(TenantScoped, Base):
    __tablename__ = "alerts"
    __tenant_fks__ = (("customer_id", "customers", "CASCADE"),)
    __extra_args__ = (Index("ix_alerts_tenant_status_priority", "tenant_id", "status", "priority"),)
    customer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    source: Mapped[str] = mapped_column(String(20))  # rasd, upstream
    upstream_alert_id: Mapped[str | None] = mapped_column(String(80))
    mandatory: Mapped[bool] = mapped_column(Boolean, default=False)
    category: Mapped[str] = mapped_column(String(30))  # aml, fraud, compliance, tbml, digital_asset, identity, data_quality
    priority: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="open")  # open, in_case, closed
    title_key: Mapped[str] = mapped_column(String(120))
    details: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    run_id: Mapped[uuid.UUID | None]
    assessment_id: Mapped[uuid.UUID | None]
    dedup_key: Mapped[str] = mapped_column(String(200), index=True)
    case_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    assigned_to: Mapped[uuid.UUID | None]
    occurrences: Mapped[int] = mapped_column(Integer, default=1)


# ---------------------------------------------------------------- cases


class Case(TenantScoped, Base):
    __tablename__ = "cases"
    __tenant_fks__ = (("customer_id", "customers", None),)
    __extra_args__ = (
        UniqueConstraint("tenant_id", "reference", name="uq_cases_reference"),
        Index("ix_cases_tenant_status_priority", "tenant_id", "status", "priority"),
    )
    reference: Mapped[str] = mapped_column(String(30))
    customer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(String(30), default="new")
    priority: Mapped[str] = mapped_column(String(30))
    categories: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    opened_at: Mapped[datetime]
    sla_due_at: Mapped[datetime]
    status_changed_at: Mapped[datetime]
    closed_at: Mapped[datetime | None]
    proposed_outcome: Mapped[str | None] = mapped_column(String(40))
    proposed_by: Mapped[uuid.UUID | None]
    outcome: Mapped[str | None] = mapped_column(String(40))
    decision_reason: Mapped[str | None] = mapped_column(Text)
    committee_required: Mapped[bool] = mapped_column(Boolean, default=False)
    overdue_escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    human_seconds: Mapped[float] = mapped_column(Float, default=0)
    external_wait_seconds: Mapped[float] = mapped_column(Float, default=0)
    machine_seconds: Mapped[float] = mapped_column(Float, default=0)
    latest_assessment_id: Mapped[uuid.UUID | None]
    lock_version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": lock_version}


class CaseAlert(TenantScoped, Base):
    __tablename__ = "case_alerts"
    __tenant_fks__ = (("case_id", "cases", "CASCADE"), ("alert_id", "alerts", "CASCADE"))
    __extra_args__ = (UniqueConstraint("tenant_id", "case_id", "alert_id", name="uq_case_alert"),)
    case_id: Mapped[uuid.UUID] = mapped_column(index=True)
    alert_id: Mapped[uuid.UUID] = mapped_column(index=True)


class CaseEvent(TenantScoped, Base):
    __tablename__ = "case_events"
    __tenant_fks__ = (("case_id", "cases", "CASCADE"),)
    case_id: Mapped[uuid.UUID] = mapped_column(index=True)
    event_type: Mapped[str] = mapped_column(String(40))
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str | None] = mapped_column(String(30))
    actor_id: Mapped[uuid.UUID | None]
    reason: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))


class CaseAssignment(TenantScoped, Base):
    __tablename__ = "case_assignments"
    __tenant_fks__ = (("case_id", "cases", "CASCADE"), ("user_id", "users", None))
    case_id: Mapped[uuid.UUID] = mapped_column(index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    assignment_role: Mapped[str] = mapped_column(String(30))  # owner, reviewer, committee
    assigned_by: Mapped[uuid.UUID | None]
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class CaseNote(TenantScoped, Base):
    __tablename__ = "case_notes"
    __tenant_fks__ = (("case_id", "cases", "CASCADE"),)
    case_id: Mapped[uuid.UUID] = mapped_column(index=True)
    author_id: Mapped[uuid.UUID]
    body: Mapped[str] = mapped_column(Text)
    confidential: Mapped[bool] = mapped_column(Boolean, default=True)


class CaseTask(TenantScoped, Base):
    __tablename__ = "case_tasks"
    __tenant_fks__ = (("case_id", "cases", "CASCADE"),)
    case_id: Mapped[uuid.UUID] = mapped_column(index=True)
    title: Mapped[str] = mapped_column(String(300))
    assignee_id: Mapped[uuid.UUID | None]
    due_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_by: Mapped[uuid.UUID]
    completed_at: Mapped[datetime | None]


class CommitteeDecision(TenantScoped, Base):
    __tablename__ = "committee_decisions"
    __tenant_fks__ = (("case_id", "cases", "CASCADE"),)
    __extra_args__ = (UniqueConstraint("tenant_id", "case_id", "member_id", "round", name="uq_committee_vote"),)
    case_id: Mapped[uuid.UUID] = mapped_column(index=True)
    member_id: Mapped[uuid.UUID]
    round: Mapped[int] = mapped_column(Integer, default=1)
    decision: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(Text)


# ---------------------------------------------------------------- verification


class VerificationRequest(TenantScoped, Base):
    __tablename__ = "verification_requests"
    __tenant_fks__ = (("customer_id", "customers", "CASCADE"),)
    __extra_args__ = (Index("ix_vr_tenant_recipient_status", "tenant_id", "recipient_id", "status"),)
    reference: Mapped[str] = mapped_column(String(30))
    customer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    case_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    quality_issue_ids: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    requested_fields: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    requested_documents: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    instructions: Mapped[str | None] = mapped_column(Text)  # minimal, non-confidential context for branch
    reason_code: Mapped[str] = mapped_column(String(60))
    recipient_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    branch_code: Mapped[str | None] = mapped_column(String(20))
    due_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(String(20), default="open")  # open, submitted, accepted, rejected, cancelled
    requested_by: Mapped[uuid.UUID]
    overdue_escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    resolved_at: Mapped[datetime | None]


class VerificationResponse(TenantScoped, Base):
    __tablename__ = "verification_responses"
    __tenant_fks__ = (("request_id", "verification_requests", "CASCADE"),)
    request_id: Mapped[uuid.UUID] = mapped_column(index=True)
    responder_id: Mapped[uuid.UUID]
    field_values: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    unavailable_fields: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))  # field -> explanation
    explanation: Mapped[str | None] = mapped_column(Text)
    document_ids: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    review_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending, accepted, rejected
    reviewer_id: Mapped[uuid.UUID | None]
    reviewed_at: Mapped[datetime | None]
    review_reason: Mapped[str | None] = mapped_column(Text)
    resulting_profile_version: Mapped[int | None] = mapped_column(Integer)


# ---------------------------------------------------------------- reports


class Report(TenantScoped, Base):
    __tablename__ = "reports"
    __tenant_fks__ = (("case_id", "cases", "CASCADE"),)
    case_id: Mapped[uuid.UUID] = mapped_column(index=True)
    reference: Mapped[str] = mapped_column(String(30))
    kind: Mapped[str] = mapped_column(String(30))  # str_draft, internal_summary
    status: Mapped[str] = mapped_column(String(30), default="draft")  # draft, pending_approval, approved, rejected
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    author_id: Mapped[uuid.UUID]
    approver_id: Mapped[uuid.UUID | None]
    approved_at: Mapped[datetime | None]
    submitted_externally: Mapped[bool] = mapped_column(Boolean, default=False)  # always false in this build


class ReportVersion(TenantScoped, Base):
    __tablename__ = "report_versions"
    __tenant_fks__ = (("report_id", "reports", "CASCADE"),)
    __extra_args__ = (UniqueConstraint("tenant_id", "report_id", "version", name="uq_report_version"),)
    report_id: Mapped[uuid.UUID] = mapped_column(index=True)
    version: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    evidence_refs: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    author_id: Mapped[uuid.UUID]
    change_note: Mapped[str | None] = mapped_column(Text)
    generated_by: Mapped[str] = mapped_column(String(30), default="template")  # template, analyst


class Approval(TenantScoped, Base):
    __tablename__ = "approvals"
    resource_type: Mapped[str] = mapped_column(String(40))
    resource_id: Mapped[uuid.UUID] = mapped_column(index=True)
    resource_version: Mapped[int | None] = mapped_column(Integer)
    approver_id: Mapped[uuid.UUID]
    decision: Mapped[str] = mapped_column(String(20))  # approved, rejected
    reason: Mapped[str] = mapped_column(Text)


class ExportRecord(TenantScoped, Base):
    __tablename__ = "exports"
    resource_type: Mapped[str] = mapped_column(String(40))
    resource_id: Mapped[str] = mapped_column(String(80))
    actor_id: Mapped[uuid.UUID]
    reason: Mapped[str] = mapped_column(Text)
    export_format: Mapped[str] = mapped_column(String(10))
    checksum: Mapped[str] = mapped_column(String(64))
    row_count: Mapped[int | None] = mapped_column(Integer)


# ---------------------------------------------------------------- simulation


class SimulationRun(TenantScoped, Base):
    __tablename__ = "simulation_runs"
    dataset_version: Mapped[str] = mapped_column(String(40))
    seed: Mapped[int] = mapped_column(BigInteger)
    engine_version: Mapped[str] = mapped_column(String(20))
    policy_version: Mapped[int] = mapped_column(Integer)
    split: Mapped[str] = mapped_column(String(20), default="test")
    status: Mapped[str] = mapped_column(String(20), default="queued")
    params: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    progress: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    hardware: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    job_id: Mapped[uuid.UUID | None]
    created_by: Mapped[uuid.UUID | None]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    error: Mapped[str | None] = mapped_column(Text)


class BenchmarkResult(TenantScoped, Base):
    __tablename__ = "benchmark_results"
    __tenant_fks__ = (("simulation_run_id", "simulation_runs", "CASCADE"),)
    simulation_run_id: Mapped[uuid.UUID] = mapped_column(index=True)
    system: Mapped[str] = mapped_column(String(20))  # baseline, rasd
    scope: Mapped[str] = mapped_column(String(80), default="overall")  # overall, family:<name>, scenario:<name>
    n: Mapped[int] = mapped_column(Integer)
    tp: Mapped[int] = mapped_column(Integer)
    fp: Mapped[int] = mapped_column(Integer)
    tn: Mapped[int] = mapped_column(Integer)
    fn: Mapped[int] = mapped_column(Integer)
    metrics: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
