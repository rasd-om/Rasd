"""Shared API plumbing: structured errors, request context, authentication, authorization,
pagination, auditing and idempotency."""

from __future__ import annotations

import base64
import contextvars
import json
import re
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Depends, Header, Query, Request
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from rasd.config import get_settings
from rasd.db import bind_tenant, new_session
from rasd.models import AuditEvent, AuthSession, IdempotencyRecord, Tenant, User, UserRole
from rasd.security.crypto import constant_time_equals, sha256_hex
from rasd.security.rbac import PRIVILEGED_ROLES, P, Role, permissions_for

SESSION_COOKIE = "rasd_session"
CSRF_COOKIE = "rasd_csrf"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
client_ip_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("client_ip", default=None)

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9\-]{8,64}$")


def new_request_id(incoming: str | None) -> str:
    if incoming and _REQUEST_ID_RE.match(incoming):
        return incoming
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(UTC)


# --------------------------------------------------------------------------- errors


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str | None = None, details: Any = None):
        self.status = status
        self.code = code
        self.message = message or code
        self.details = details


def not_found(what: str = "resource") -> ApiError:
    return ApiError(404, "not_found", f"{what} not found")


def forbidden(code: str = "forbidden", message: str = "You are not allowed to perform this action") -> ApiError:
    return ApiError(403, code, message)


def conflict(code: str, message: str, details: Any = None) -> ApiError:
    return ApiError(409, code, message, details)


def invalid(code: str, message: str, details: Any = None) -> ApiError:
    return ApiError(422, code, message, details)


# --------------------------------------------------------------------------- principal


@dataclass
class Principal:
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    username: str
    display_name: str
    roles: list[str]
    permissions: frozenset[P]
    session_id: uuid.UUID
    tenant_is_synthetic: bool
    tenant_is_platform: bool
    tenant_name: str
    branch_code: str | None
    mfa_enabled: bool
    mfa_passed: bool
    must_change_password: bool
    locale: str = "ar"
    extra: dict = field(default_factory=dict)

    def has(self, perm: P) -> bool:
        return perm in self.permissions

    @property
    def mfa_setup_required(self) -> bool:
        s = get_settings()
        privileged = any(Role(r) in PRIVILEGED_ROLES for r in self.roles if r in Role._value2member_map_)
        return s.mfa_required_for_privileged and privileged and not self.mfa_enabled


def get_db() -> Iterator[Session]:
    session = new_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def load_principal(
    db: Session, request: Request, *, enforce_csrf: bool = True, allow_pending_mfa: bool = False
) -> Principal:
    s = get_settings()
    token = request.cookies.get(SESSION_COOKIE)
    if not token or len(token) > 200:
        raise ApiError(401, "unauthenticated", "Authentication required")
    token_hash = sha256_hex(token)
    row = db.execute(text("SELECT * FROM rasd_auth_session(:h)"), {"h": token_hash}).mappings().first()
    now = utcnow()
    if (
        row is None
        or row["revoked_at"] is not None
        or row["expires_at"] <= now
        or row["last_seen_at"] + timedelta(minutes=s.session_idle_minutes) <= now
    ):
        raise ApiError(401, "session_expired", "Session expired or invalid")
    if enforce_csrf and request.method not in SAFE_METHODS:
        header = request.headers.get(CSRF_HEADER, "")
        if not header or not constant_time_equals(sha256_hex(header), row["csrf_hash"]):
            raise ApiError(403, "csrf_failed", "Missing or invalid CSRF token")
    bind_tenant(db, row["tenant_id"], row["user_id"])
    user = db.get(User, row["user_id"])
    tenant = db.get(Tenant, row["tenant_id"])
    if user is None or tenant is None or not user.active or tenant.status != "active":
        raise ApiError(401, "unauthenticated", "Account inactive")
    roles = list(
        db.scalars(select(UserRole.role).where(UserRole.user_id == user.id, UserRole.active.is_(True))).all()
    )
    if row["last_seen_at"] < now - timedelta(seconds=60):
        db.execute(
            AuthSession.__table__.update().where(AuthSession.id == row["id"]).values(last_seen_at=now)
        )
    p = Principal(
        user_id=user.id, tenant_id=tenant.id, username=user.username, display_name=user.display_name,
        roles=roles, permissions=permissions_for(roles), session_id=row["id"],
        tenant_is_synthetic=tenant.is_synthetic, tenant_is_platform=tenant.is_platform, tenant_name=tenant.name,
        branch_code=user.branch_code, mfa_enabled=user.mfa_enabled, mfa_passed=row["mfa_passed"],
        must_change_password=user.must_change_password, locale=user.locale,
    )
    if user.mfa_enabled and not row["mfa_passed"] and not allow_pending_mfa:
        raise ApiError(401, "mfa_required", "Second factor required")
    request.state.principal = p
    return p


def current_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    p = load_principal(db, request)
    if p.mfa_setup_required:
        raise ApiError(403, "mfa_setup_required", "Multi-factor authentication must be enabled for this role")
    if p.must_change_password:
        raise ApiError(403, "password_change_required", "Password change required")
    return p


def require(*perms: P) -> Callable[..., Principal]:
    def _dep(request: Request, p: Principal = Depends(current_principal)) -> Principal:
        missing = [x for x in perms if x not in p.permissions]
        if missing:
            raise ApiError(403, "permission_denied", "Missing permission", {"required": [str(m) for m in missing]})
        return p

    return _dep


def require_any(*perms: P) -> Callable[..., Principal]:
    def _dep(p: Principal = Depends(current_principal)) -> Principal:
        if not any(x in p.permissions for x in perms):
            raise ApiError(403, "permission_denied", "Missing permission", {"required_any": [str(m) for m in perms]})
        return p

    return _dep


# --------------------------------------------------------------------------- audit

_REDACT_KEYS = re.compile(r"(password|secret|token|registration_number|national_id|mfa|otp|cookie)", re.I)


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if _REDACT_KEYS.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value[:50]]
    if isinstance(value, str) and len(value) > 500:
        return value[:500] + "…"
    return value


def audit(
    db: Session,
    p: Principal | None,
    action: str,
    resource_type: str,
    resource_id: Any = None,
    *,
    outcome: str = "success",
    reason: str | None = None,
    changes: dict | None = None,
    tenant_id: uuid.UUID | None = None,
    actor_name: str | None = None,
) -> None:
    tid = tenant_id or (p.tenant_id if p else None)
    if tid is None:
        return
    db.add(
        AuditEvent(
            tenant_id=tid,
            actor_id=p.user_id if p else None,
            actor_name=(p.username if p else actor_name),
            actor_roles=p.roles if p else [],
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            outcome=outcome,
            reason=reason,
            correlation_id=request_id_var.get(),
            ip=client_ip_var.get(),
            change_summary=json.loads(json.dumps(redact(changes or {}), default=str)),
        )
    )
    db.flush()


def audit_denied(p: Principal, action: str, resource_type: str, resource_id: Any, reason: str) -> None:
    """Denied attempts are written in their own transaction so a rollback cannot erase them."""
    session = new_session(p.tenant_id, p.user_id)
    try:
        audit(session, p, action, resource_type, resource_id, outcome="denied", reason=reason)
        session.commit()
    finally:
        session.close()


# --------------------------------------------------------------------------- pagination


class PageParams:
    def __init__(
        self,
        limit: int = Query(50, ge=1, le=200),
        cursor: str | None = Query(None, max_length=40),
        sort: str | None = Query(None, max_length=40, pattern=r"^-?[a-z_]+$"),
    ):
        self.limit = limit
        self.offset = 0
        self.sort = sort
        if cursor:
            try:
                self.offset = max(0, int(base64.urlsafe_b64decode(cursor.encode()).decode()))
            except (ValueError, UnicodeDecodeError):
                raise invalid("invalid_cursor", "Cursor is not valid")


def encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode()


def paginate(db: Session, stmt, page: PageParams, sortable: dict[str, Any], default_sort: str, mapper: Callable) -> dict:
    sort = page.sort or default_sort
    desc = sort.startswith("-")
    key = sort.lstrip("-")
    if key not in sortable:
        raise invalid("invalid_sort", f"Cannot sort by {key}", {"allowed": sorted(sortable)})
    col = sortable[key]
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    # A deterministic tie-breaker is essential: without it, rows with equal sort keys (e.g. every
    # unscored customer has score 0) can come back in a different order on each page, so paging
    # repeats some rows and silently skips others.
    first = stmt.column_descriptions[0].get("entity") if stmt.column_descriptions else None
    tiebreak = [first.id] if first is not None and hasattr(first, "id") else list(stmt.selected_columns)
    ordered = stmt.order_by(col.desc().nulls_last() if desc else col.asc().nulls_last(), *tiebreak)
    rows = db.execute(ordered.limit(page.limit).offset(page.offset)).all()
    items = [mapper(r) for r in rows]
    nxt = page.offset + page.limit
    return {
        "items": items,
        "total": total,
        "limit": page.limit,
        "next_cursor": encode_cursor(nxt) if nxt < (total or 0) else None,
    }


# --------------------------------------------------------------------------- idempotency


def idempotency_key(key: str | None = Header(None, alias="Idempotency-Key", max_length=120)) -> str | None:
    if key is not None and not re.match(r"^[A-Za-z0-9_\-:.]{8,120}$", key):
        raise invalid("invalid_idempotency_key", "Idempotency-Key must be 8-120 safe characters")
    return key


def idem_lookup(db: Session, p: Principal, request: Request, key: str | None, body: Any) -> IdempotencyRecord | None:
    if not key:
        return None
    req_hash = sha256_hex(json.dumps(body, sort_keys=True, default=str))
    rec = db.scalar(select(IdempotencyRecord).where(IdempotencyRecord.user_id == p.user_id, IdempotencyRecord.key == key))
    if rec is None:
        return None
    if rec.request_hash != req_hash or rec.path != request.url.path:
        raise ApiError(422, "idempotency_key_reused", "Idempotency-Key was already used for a different request")
    return rec


def idem_store(db: Session, p: Principal, request: Request, key: str | None, body: Any, status: int, response: Any) -> None:
    if not key:
        return
    db.add(
        IdempotencyRecord(
            tenant_id=p.tenant_id, user_id=p.user_id, key=key, method=request.method, path=request.url.path,
            request_hash=sha256_hex(json.dumps(body, sort_keys=True, default=str)), status_code=status,
            response=json.loads(json.dumps(response, default=str)),
        )
    )
    db.flush()


class ReasonBody(BaseModel):
    reason: str


def require_reason(reason: str | None, min_len: int = 5) -> str:
    r = (reason or "").strip()
    if len(r) < min_len:
        raise invalid("reason_required", "A reason of at least 5 characters is required")
    if len(r) > 4000:
        raise invalid("reason_too_long", "Reason is too long")
    return r
