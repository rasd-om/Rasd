"""Tenancy, identity & access, audit, jobs, notifications, policies."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Index, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from rasd.models.base import Base, TenantScoped, utcnow


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    name_ar: Mapped[str | None] = mapped_column(String(200))
    institution_type: Mapped[str] = mapped_column(String(40), default="bank")  # bank, exchange_house, finance_company, platform
    jurisdiction: Mapped[str] = mapped_column(String(8), default="OM")
    base_currency: Mapped[str] = mapped_column(String(3), default="OMR")
    policy_version: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="active")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    is_platform: Mapped[bool] = mapped_column(Boolean, default=False)
    settings: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), default=utcnow, onupdate=utcnow)


class User(TenantScoped, Base):
    __tablename__ = "users"
    __extra_args__ = (UniqueConstraint("username", name="uq_users_username"),)
    username: Mapped[str] = mapped_column(String(80))
    display_name: Mapped[str] = mapped_column(String(160))
    display_name_ar: Mapped[str | None] = mapped_column(String(160))
    email: Mapped[str | None] = mapped_column(String(200))
    idp_subject: Mapped[str | None] = mapped_column(String(200))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    password_changed_at: Mapped[datetime | None]
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    mfa_secret_enc: Mapped[str | None] = mapped_column(Text)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None]
    last_login_at: Mapped[datetime | None]
    branch_code: Mapped[str | None] = mapped_column(String(20))
    locale: Mapped[str] = mapped_column(String(5), default="ar")


class UserRole(TenantScoped, Base):
    __tablename__ = "user_roles"
    __tenant_fks__ = (("user_id", "users", "CASCADE"),)
    __extra_args__ = (UniqueConstraint("tenant_id", "user_id", "role", name="uq_user_roles_user_role"),)
    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    role: Mapped[str] = mapped_column(String(40))
    scope: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    granted_by: Mapped[uuid.UUID | None]
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class AuthSession(TenantScoped, Base):
    __tablename__ = "sessions"
    __tenant_fks__ = (("user_id", "users", "CASCADE"),)
    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_hash: Mapped[str] = mapped_column(String(64))
    mfa_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime]
    last_seen_at: Mapped[datetime] = mapped_column(default=utcnow)
    revoked_at: Mapped[datetime | None]
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))


class AuditEvent(Base):
    """Append-only (enforced by trigger + grants), hash-chained per tenant."""

    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_tenant_time", "tenant_id", "occurred_at"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(index=True)
    occurred_at: Mapped[datetime] = mapped_column(server_default=func.now(), default=utcnow)
    actor_id: Mapped[uuid.UUID | None]
    actor_name: Mapped[str | None] = mapped_column(String(80))
    actor_roles: Mapped[list] = mapped_column(default=list, server_default=text("'[]'"))
    action: Mapped[str] = mapped_column(String(80), index=True)
    resource_type: Mapped[str] = mapped_column(String(60))
    resource_id: Mapped[str | None] = mapped_column(String(80))
    outcome: Mapped[str] = mapped_column(String(20), default="success")
    reason: Mapped[str | None] = mapped_column(Text)
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(String(64))
    change_summary: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    prev_hash: Mapped[str | None] = mapped_column(String(64))
    hash: Mapped[str | None] = mapped_column(String(64))


class Job(TenantScoped, Base):
    """Durable job record. Rows are written in the same transaction as the business change that
    causes them (transactional outbox); the worker claims them with SKIP LOCKED."""

    __tablename__ = "jobs"
    __extra_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_jobs_idempotency"),
        Index("ix_jobs_status_run_after", "status", "run_after"),
    )
    kind: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued, running, succeeded, failed, dead, cancelled
    priority: Mapped[int] = mapped_column(Integer, default=100)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    run_after: Mapped[datetime] = mapped_column(default=utcnow)
    idempotency_key: Mapped[str | None] = mapped_column(String(200))
    locked_by: Mapped[str | None] = mapped_column(String(80))
    locked_at: Mapped[datetime | None]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    progress: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    result: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None]


class Notification(TenantScoped, Base):
    __tablename__ = "notifications"
    __tenant_fks__ = (("user_id", "users", "CASCADE"),)
    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(60))
    title_key: Mapped[str] = mapped_column(String(120))
    params: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    link: Mapped[str | None] = mapped_column(String(300))
    read_at: Mapped[datetime | None]


class IdempotencyRecord(TenantScoped, Base):
    __tablename__ = "idempotency_records"
    __extra_args__ = (UniqueConstraint("tenant_id", "user_id", "key", name="uq_idem_key"),)
    user_id: Mapped[uuid.UUID]
    key: Mapped[str] = mapped_column(String(120))
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(300))
    request_hash: Mapped[str] = mapped_column(String(64))
    status_code: Mapped[int] = mapped_column(Integer)
    response: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))


class Policy(TenantScoped, Base):
    __tablename__ = "policies"
    __extra_args__ = (UniqueConstraint("tenant_id", "name", "version", name="uq_policies_version"),)
    name: Mapped[str] = mapped_column(String(80), default="fusion")
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default="draft")  # draft, pending_approval, approved, active, retired, rejected
    config: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    change_reason: Mapped[str | None] = mapped_column(Text)
    proposed_by: Mapped[uuid.UUID | None]
    approved_by: Mapped[uuid.UUID | None]
    approved_at: Mapped[datetime | None]
    activated_at: Mapped[datetime | None]
    effective_from: Mapped[datetime | None]
    replay_result: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    based_on_version: Mapped[int | None] = mapped_column(Integer)


class ModelVersion(TenantScoped, Base):
    __tablename__ = "model_versions"
    __extra_args__ = (UniqueConstraint("tenant_id", "name", "version", name="uq_model_versions"),)
    name: Mapped[str] = mapped_column(String(80))
    version: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(40), default="deterministic_rules")
    description: Mapped[str | None] = mapped_column(Text)
    owner: Mapped[str | None] = mapped_column(String(120))
    approved_by: Mapped[uuid.UUID | None]
    status: Mapped[str] = mapped_column(String(20), default="active")
