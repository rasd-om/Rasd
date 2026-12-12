"""Administration and operations: dashboard, users & roles, audit, policies, ingestion, data quality,
analysis runs, simulation lab, system health, jobs and notifications."""

from __future__ import annotations

import copy
import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from rasd.api.common import (
    ApiError,
    PageParams,
    Principal,
    audit,
    audit_denied,
    conflict,
    current_principal,
    forbidden,
    get_db,
    invalid,
    not_found,
    paginate,
    require,
    require_any,
    require_reason,
    utcnow,
)
from rasd.api.serialize import jsonable, to_dict
from rasd.config import get_settings
from rasd.db import system_session
from rasd.models import (
    Alert,
    AnalysisRun,
    AuditEvent,
    AuthSession,
    BenchmarkResult,
    Case,
    Customer,
    DataQualityIssue,
    IngestionBatch,
    IngestionError,
    Job,
    Notification,
    Policy,
    RiskAssessment,
    SimulationRun,
    Source,
    Tenant,
    User,
    UserRole,
    VerificationRequest,
)
from rasd.security.crypto import hash_password, new_token
from rasd.security.rbac import P, Role, role_allowed_in_tenant
from rasd.services import ingestion as ing
from rasd.services import storage
from rasd.services.jobs import enqueue
from rasd.services.policy import AGENT_VERSIONS, ENGINE_VERSION, active_policy, default_policy, merged_config

router = APIRouter(tags=["admin"])


# --------------------------------------------------------------------------- dashboard


@router.get("/dashboard")
def dashboard(p: Principal = Depends(require(P.DASHBOARD_READ)), db: Session = Depends(get_db)) -> dict:
    now = utcnow()
    routes = dict(db.execute(select(RiskAssessment.route, func.count()).where(RiskAssessment.is_current.is_(True))
                             .group_by(RiskAssessment.route)).all())
    priorities = dict(db.execute(select(Customer.latest_priority, func.count()).group_by(Customer.latest_priority)).all())
    case_status = dict(db.execute(select(Case.status, func.count()).group_by(Case.status)).all())
    overdue = db.scalar(select(func.count()).select_from(Case).where(Case.status != "closed", Case.sla_due_at < now))
    alerts_open = dict(db.execute(select(Alert.priority, func.count()).where(Alert.status == "open").group_by(Alert.priority)).all())
    alert_categories = dict(db.execute(select(Alert.category, func.count()).where(Alert.status.in_(["open", "in_case"]))
                                       .group_by(Alert.category)).all())
    vr_open = db.scalar(select(func.count()).select_from(VerificationRequest).where(VerificationRequest.status == "open"))
    vr_overdue = db.scalar(select(func.count()).select_from(VerificationRequest).where(
        VerificationRequest.status == "open", VerificationRequest.due_at < now))
    dq_open = dict(db.execute(select(DataQualityIssue.severity, func.count()).where(
        DataQualityIssue.status.notin_(["resolved", "waived"])).group_by(DataQualityIssue.severity)).all())
    last_run = db.scalar(select(func.max(AnalysisRun.finished_at)))
    customers = db.scalar(select(func.count()).select_from(Customer))
    my_cases = db.scalar(select(func.count()).select_from(Case).where(Case.owner_id == p.user_id, Case.status != "closed"))
    closed_30 = db.execute(text(
        "SELECT outcome, count(*) FROM cases WHERE status='closed' AND closed_at > now() - interval '30 days' GROUP BY outcome")).all()
    tenant = db.get(Tenant, p.tenant_id)
    return {
        "as_of": now.isoformat(), "analysis_as_of": (tenant.settings or {}).get("analysis_as_of"),
        "customers": customers, "routes": routes, "priorities": {k or "unscored": v for k, v in priorities.items()},
        "cases_by_status": case_status, "cases_overdue": overdue, "my_open_cases": my_cases,
        "alerts_open_by_priority": alerts_open, "alerts_by_category": alert_categories,
        "verification_open": vr_open, "verification_overdue": vr_overdue, "quality_open_by_severity": dq_open,
        "last_analysis_at": last_run.isoformat() if last_run else None,
        "closed_last_30_days": {k or "none": v for k, v in closed_30},
        "dataset": (tenant.settings or {}).get("dataset"), "is_synthetic": tenant.is_synthetic,
    }


# --------------------------------------------------------------------------- notifications


@router.get("/notifications")
def notifications(unread_only: bool = False, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    stmt = select(Notification).where(Notification.user_id == p.user_id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    items = [to_dict(n) for n in db.scalars(stmt.order_by(Notification.created_at.desc()).limit(100))]
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == p.user_id,
                                                                             Notification.read_at.is_(None)))
    return {"items": items, "unread": unread}


@router.post("/notifications/read")
def mark_read(ids: list[uuid.UUID] | None = None, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    stmt = update(Notification).where(Notification.user_id == p.user_id, Notification.read_at.is_(None))
    if ids:
        stmt = stmt.where(Notification.id.in_(ids[:500]))
    n = db.execute(stmt.values(read_at=utcnow())).rowcount
    return {"updated": n}


# --------------------------------------------------------------------------- users & roles


def _user_out(db: Session, u: User) -> dict:
    d = to_dict(u, exclude={"failed_attempts"})
    d["roles"] = list(db.scalars(select(UserRole.role).where(UserRole.user_id == u.id, UserRole.active.is_(True))))
    d["locked"] = bool(u.locked_until and u.locked_until > utcnow())
    return d


@router.get("/users")
def list_users(p: Principal = Depends(require(P.USERS_MANAGE)), db: Session = Depends(get_db)) -> list[dict]:
    return [_user_out(db, u) for u in db.scalars(select(User).order_by(User.username))]


@router.get("/roles")
def roles(p: Principal = Depends(require(P.USERS_MANAGE))) -> list[dict]:
    from rasd.security.rbac import ROLE_PERMISSIONS

    return [{"role": r.value, "permissions": sorted(x.value for x in perms),
             "allowed": role_allowed_in_tenant(r, is_platform=p.tenant_is_platform, is_synthetic=p.tenant_is_synthetic)}
            for r, perms in ROLE_PERMISSIONS.items()]


class UserCreate(BaseModel):
    username: str = Field(pattern=r"^[a-z0-9][a-z0-9._\-]{2,79}$")
    display_name: str = Field(min_length=2, max_length=160)
    display_name_ar: str | None = Field(None, max_length=160)
    email: str | None = Field(None, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    roles: list[str] = Field(min_length=1, max_length=5)
    branch_code: str | None = Field(None, max_length=20)
    locale: str = Field("ar", pattern="^(ar|en)$")
    reason: str = Field(min_length=5, max_length=1000)


def _check_roles(p: Principal, roles: list[str], target_user: uuid.UUID | None) -> list[Role]:
    out = []
    for r in roles:
        try:
            role = Role(r)
        except ValueError:
            raise invalid("invalid_role", f"Unknown role {r}")
        if not role_allowed_in_tenant(role, is_platform=p.tenant_is_platform, is_synthetic=p.tenant_is_synthetic):
            raise invalid("role_not_allowed", f"Role {r} is not allowed in this tenant")
        out.append(role)
    if target_user == p.user_id:
        audit_denied(p, "users.roles", "user", target_user, "self role change")
        raise forbidden("self_grant", "You cannot change your own roles")
    return out


@router.post("/users", status_code=201)
def create_user(body: UserCreate, p: Principal = Depends(require(P.USERS_MANAGE)), db: Session = Depends(get_db)) -> dict:
    roles_ = _check_roles(p, body.roles, None)
    if Role.BRANCH_OFFICER in roles_ and not body.branch_code:
        raise invalid("branch_required", "Branch officers need a branch code")
    if db.execute(text("SELECT 1 FROM rasd_auth_user(:u)"), {"u": body.username}).first():
        raise conflict("username_taken", "Username already exists")
    temp = new_token(12) + "aA1!"
    u = User(tenant_id=p.tenant_id, username=body.username, display_name=body.display_name, display_name_ar=body.display_name_ar,
             email=body.email, password_hash=hash_password(temp), must_change_password=True, branch_code=body.branch_code,
             locale=body.locale)
    db.add(u)
    db.flush()
    for r in roles_:
        db.add(UserRole(tenant_id=p.tenant_id, user_id=u.id, role=r.value, granted_by=p.user_id))
    db.flush()
    audit(db, p, "users.create", "user", u.id, reason=body.reason, changes={"username": u.username, "roles": body.roles})
    out = _user_out(db, u)
    out["temporary_password"] = temp  # shown once; the user must change it at first login
    return out


class UserUpdate(BaseModel):
    roles: list[str] | None = Field(None, max_length=5)
    active: bool | None = None
    branch_code: str | None = Field(None, max_length=20)
    unlock: bool = False
    reset_password: bool = False
    reason: str = Field(min_length=5, max_length=1000)


@router.patch("/users/{uid}")
def update_user(uid: uuid.UUID, body: UserUpdate, p: Principal = Depends(require(P.USERS_MANAGE)), db: Session = Depends(get_db)) -> dict:
    u = db.get(User, uid)
    if u is None:
        raise not_found("user")
    changes: dict = {}
    out_extra: dict = {}
    if body.roles is not None:
        roles_ = _check_roles(p, body.roles, uid)
        current = set(db.scalars(select(UserRole.role).where(UserRole.user_id == uid, UserRole.active.is_(True))))
        wanted = {r.value for r in roles_}
        for r in current - wanted:
            db.execute(update(UserRole).where(UserRole.user_id == uid, UserRole.role == r).values(active=False))
        for r in wanted - current:
            existing = db.scalar(select(UserRole).where(UserRole.user_id == uid, UserRole.role == r))
            if existing:
                existing.active = True
                existing.granted_by = p.user_id
            else:
                db.add(UserRole(tenant_id=p.tenant_id, user_id=uid, role=r, granted_by=p.user_id))
        changes["roles"] = {"from": sorted(current), "to": sorted(wanted)}
    if body.active is not None:
        if uid == p.user_id:
            raise forbidden("self_deactivate", "You cannot deactivate yourself")
        u.active = body.active
        changes["active"] = body.active
        if not body.active:
            db.execute(update(AuthSession).where(AuthSession.user_id == uid, AuthSession.revoked_at.is_(None)).values(revoked_at=utcnow()))
    if body.branch_code is not None:
        u.branch_code = body.branch_code or None
        changes["branch_code"] = u.branch_code
    if body.unlock:
        u.locked_until = None
        u.failed_attempts = 0
        changes["unlocked"] = True
    if body.reset_password:
        if uid == p.user_id:
            raise forbidden("self_reset", "Use the password change screen for your own account")
        temp = new_token(12) + "aA1!"
        u.password_hash = hash_password(temp)
        u.must_change_password = True
        db.execute(update(AuthSession).where(AuthSession.user_id == uid, AuthSession.revoked_at.is_(None)).values(revoked_at=utcnow()))
        out_extra["temporary_password"] = temp
        changes["password_reset"] = True
    db.flush()
    audit(db, p, "users.update", "user", uid, reason=body.reason, changes=changes)
    return {**_user_out(db, u), **out_extra}


# --------------------------------------------------------------------------- audit


@router.get("/audit")
def audit_log(page: PageParams = Depends(), action: str | None = Query(None, max_length=80),
              actor: str | None = Query(None, max_length=80), resource_type: str | None = Query(None, max_length=60),
              resource_id: str | None = Query(None, max_length=80), outcome: str | None = Query(None, max_length=20),
              since: datetime | None = None, until: datetime | None = None,
              p: Principal = Depends(require(P.AUDIT_READ)), db: Session = Depends(get_db)) -> dict:
    stmt = select(AuditEvent).where(AuditEvent.tenant_id == p.tenant_id)
    if action:
        stmt = stmt.where(AuditEvent.action.startswith(action))
    if actor:
        stmt = stmt.where(AuditEvent.actor_name == actor.lower())
    if resource_type:
        stmt = stmt.where(AuditEvent.resource_type == resource_type)
    if resource_id:
        stmt = stmt.where(AuditEvent.resource_id == resource_id)
    if outcome:
        stmt = stmt.where(AuditEvent.outcome == outcome)
    if since:
        stmt = stmt.where(AuditEvent.occurred_at >= since)
    if until:
        stmt = stmt.where(AuditEvent.occurred_at <= until)
    return paginate(db, stmt, page, {"id": AuditEvent.id, "occurred": AuditEvent.occurred_at}, "-id", lambda r: to_dict(r[0]))


@router.post("/audit/verify-chain")
def verify_chain(p: Principal = Depends(require(P.AUDIT_READ)), db: Session = Depends(get_db)) -> dict:
    row = db.execute(text("SELECT * FROM rasd_verify_audit_chain()")).mappings().first()
    ok = row["first_broken_id"] is None
    audit(db, p, "audit.verify_chain", "audit_log", None, changes={"checked": row["checked"], "intact": ok})
    return {"checked": row["checked"], "intact": ok, "first_broken_id": row["first_broken_id"]}


# --------------------------------------------------------------------------- policies


@router.get("/policies")
def list_policies(p: Principal = Depends(require(P.POLICIES_READ)), db: Session = Depends(get_db)) -> dict:
    active_policy(db, p.tenant_id)
    rows = db.scalars(select(Policy).order_by(Policy.version.desc())).all()
    return {"items": [to_dict(x) for x in rows], "engine_version": ENGINE_VERSION, "agent_versions": AGENT_VERSIONS,
            "defaults": default_policy()}


def _validate_config(cfg: dict) -> dict:
    base = default_policy()

    def walk(c: dict, b: dict, path: str) -> None:
        for k, v in c.items():
            if k not in b:
                raise invalid("unknown_policy_key", f"Unknown policy key {path}{k}")
            bv = b[k]
            if isinstance(bv, dict):
                if not isinstance(v, dict):
                    raise invalid("invalid_policy_value", f"{path}{k} must be an object")
                walk(v, bv, f"{path}{k}.")
            elif isinstance(bv, bool) or isinstance(bv, list):
                if type(v) is not type(bv):
                    raise invalid("invalid_policy_value", f"{path}{k} has the wrong type")
            elif isinstance(bv, int | float):
                if not isinstance(v, int | float) or isinstance(v, bool) or v < 0 or v > 100_000_000:
                    raise invalid("invalid_policy_value", f"{path}{k} must be a non-negative number")
                if path.startswith("fusion.weights.") and v > 1:
                    raise invalid("invalid_policy_value", "Weights must be between 0 and 1")
                if k.endswith("threshold") and v > 100:
                    raise invalid("invalid_policy_value", "Thresholds are on a 0-100 scale")

    walk(cfg, base, "")
    merged = merged_config(cfg)
    f = merged["fusion"]
    if not f["verification_threshold"] < f["review_threshold"] < f["urgent_threshold"]:
        raise invalid("invalid_thresholds", "Thresholds must satisfy verification < review < urgent")
    return merged


class PolicyDraft(BaseModel):
    config: dict
    change_reason: str = Field(min_length=10, max_length=4000)


@router.post("/policies", status_code=201)
def propose_policy(body: PolicyDraft, p: Principal = Depends(require(P.POLICIES_PROPOSE)), db: Session = Depends(get_db)) -> dict:
    cur = active_policy(db, p.tenant_id)
    cfg = _validate_config(body.config)
    version = (db.scalar(select(func.max(Policy.version)).where(Policy.name == "fusion")) or 0) + 1
    pol = Policy(tenant_id=p.tenant_id, name="fusion", version=version, status="draft", config=cfg,
                 change_reason=body.change_reason, proposed_by=p.user_id, based_on_version=cur.version)
    db.add(pol)
    db.flush()
    job = enqueue(db, p.tenant_id, "policy.replay", {"policy_id": str(pol.id), "sample": 5000}, created_by=p.user_id,
                  idempotency_key=f"replay:{pol.id}")
    audit(db, p, "policy.propose", "policy", pol.id, reason=body.change_reason, changes={"version": version, "diff": _diff(cur.config, cfg)})
    return {**to_dict(pol), "replay_job_id": str(job)}


def _diff(a: dict, b: dict, prefix: str = "") -> dict:
    out = {}
    for k in sorted(set(a) | set(b)):
        x, y = a.get(k), b.get(k)
        if isinstance(x, dict) and isinstance(y, dict):
            out.update(_diff(x, y, f"{prefix}{k}."))
        elif x != y:
            out[f"{prefix}{k}"] = {"from": x, "to": y}
    return out


@router.get("/policies/{pid}")
def policy_detail(pid: uuid.UUID, p: Principal = Depends(require(P.POLICIES_READ)), db: Session = Depends(get_db)) -> dict:
    pol = db.get(Policy, pid)
    if pol is None:
        raise not_found("policy")
    cur = active_policy(db, p.tenant_id)
    return {"policy": to_dict(pol), "diff_vs_active": _diff(merged_config(cur.config), merged_config(pol.config)),
            "active_version": cur.version}


class PolicyAction(BaseModel):
    action: str = Field(pattern="^(submit|approve|reject|activate|rollback)$")
    reason: str = Field(min_length=5, max_length=4000)


@router.post("/policies/{pid}/actions")
def policy_action(pid: uuid.UUID, body: PolicyAction, p: Principal = Depends(require_any(P.POLICIES_PROPOSE, P.POLICIES_APPROVE)),
                  db: Session = Depends(get_db)) -> dict:
    pol = db.get(Policy, pid)
    if pol is None:
        raise not_found("policy")
    r = require_reason(body.reason)
    now = utcnow()
    if body.action == "submit":
        if not p.has(P.POLICIES_PROPOSE) or pol.status != "draft":
            raise conflict("invalid_state", "Only drafts can be submitted")
        if not pol.replay_result:
            raise conflict("replay_pending", "Wait for the replay comparison before submitting")
        pol.status = "pending_approval"
    elif body.action in ("approve", "reject"):
        if not p.has(P.POLICIES_APPROVE):
            raise forbidden()
        if pol.status != "pending_approval":
            raise conflict("invalid_state", "Policy is not awaiting approval")
        if pol.proposed_by == p.user_id:
            audit_denied(p, f"policy.{body.action}", "policy", pid, "self-approval")
            raise forbidden("self_approval", "The proposer cannot approve their own policy change")
        pol.status = "approved" if body.action == "approve" else "rejected"
        pol.approved_by = p.user_id
        pol.approved_at = now
    elif body.action in ("activate", "rollback"):
        if not p.has(P.POLICIES_APPROVE):
            raise forbidden()
        if body.action == "activate" and pol.status != "approved":
            raise conflict("invalid_state", "Only approved policies can be activated")
        if body.action == "rollback" and pol.status != "retired":
            raise conflict("invalid_state", "Rollback re-activates a retired version")
        db.execute(update(Policy).where(Policy.name == "fusion", Policy.status == "active").values(status="retired"))
        pol.status = "active"
        pol.activated_at = now
        pol.effective_from = now
        t = db.get(Tenant, p.tenant_id)
        t.policy_version = str(pol.version)
        enqueue(db, p.tenant_id, "analysis.run", {"customer_ids": None, "trigger": "policy_change"}, created_by=p.user_id,
                idempotency_key=f"policy-activate:{pol.id}:{now.timestamp()}")
    audit(db, p, f"policy.{body.action}", "policy", pid, reason=r, changes={"version": pol.version, "status": pol.status})
    return to_dict(pol)


# --------------------------------------------------------------------------- sources, ingestion, quality


@router.get("/sources")
def sources(p: Principal = Depends(require_any(P.INGESTION_MANAGE, P.QUALITY_READ)), db: Session = Depends(get_db)) -> list[dict]:
    return [to_dict(s) for s in db.scalars(select(Source).order_by(Source.code))]


@router.get("/ingestion/schemas")
def ingestion_schemas(p: Principal = Depends(require(P.INGESTION_MANAGE))) -> dict:
    return {kind: [{"name": f.name, "kind": f.kind, "required": f.required, "choices": sorted(f.choices) if f.choices else None}
                   for f in fields] for kind, fields in ing.SCHEMAS.items()}


@router.post("/ingestion/batches", status_code=202)
async def upload_batch(file: UploadFile = File(...), source_id: uuid.UUID = Form(...), kind: str = Form(..., max_length=40),
                       mapping: str = Form("{}", max_length=10000), p: Principal = Depends(require(P.INGESTION_MANAGE)),
                       db: Session = Depends(get_db)) -> dict:
    import json

    if kind not in ing.SCHEMAS:
        raise invalid("invalid_kind", "Unknown batch kind", {"allowed": sorted(ing.SCHEMAS)})
    src = db.get(Source, source_id)
    if src is None:
        raise not_found("source")
    if not src.authorized:
        raise forbidden("source_not_authorized", "This source is not authorised for ingestion")
    try:
        mp = json.loads(mapping)
        if not isinstance(mp, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in mp.items()):
            raise ValueError
    except ValueError:
        raise invalid("invalid_mapping", "Mapping must be a JSON object of source column -> field")
    data = await file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    try:
        batch, duplicate = ing.stage(db, p.tenant_id, p.user_id, source=src, kind=kind, filename=file.filename or "batch.csv",
                                     data=data, mapping=mp)
    except storage.UploadRejected as exc:
        raise ApiError(422, exc.code, str(exc))
    audit(db, p, "ingestion.upload", "ingestion_batch", batch.id, changes={"kind": kind, "duplicate": duplicate,
                                                                           "checksum": batch.checksum})
    return {"batch_id": str(batch.id), "status": batch.status, "duplicate_of_existing": duplicate}


@router.get("/ingestion/batches")
def list_batches(page: PageParams = Depends(), p: Principal = Depends(require(P.INGESTION_MANAGE)), db: Session = Depends(get_db)) -> dict:
    stmt = select(IngestionBatch, Source.code).join(Source, Source.id == IngestionBatch.source_id)

    def m(r):
        d = to_dict(r[0])
        d["source_code"] = r[1]
        return d

    return paginate(db, stmt, page, {"received": IngestionBatch.received_at}, "-received", m)


@router.get("/ingestion/batches/{bid}")
def batch_detail(bid: uuid.UUID, p: Principal = Depends(require(P.INGESTION_MANAGE)), db: Session = Depends(get_db)) -> dict:
    b = db.get(IngestionBatch, bid)
    if b is None:
        raise not_found("batch")
    errors = [to_dict(e) for e in db.scalars(select(IngestionError).where(IngestionError.batch_id == bid)
                                             .order_by(IngestionError.row_number).limit(500))]
    return {"batch": to_dict(b), "errors": errors}


@router.post("/ingestion/batches/{bid}/commit", status_code=202)
def commit_batch(bid: uuid.UUID, p: Principal = Depends(require(P.INGESTION_MANAGE)), db: Session = Depends(get_db)) -> dict:
    b = db.get(IngestionBatch, bid)
    if b is None:
        raise not_found("batch")
    if b.status != "validated":
        raise conflict("invalid_state", f"Batch is {b.status}; only validated batches can be committed")
    if b.rows_valid == 0:
        raise conflict("nothing_to_commit", "No valid rows to commit")
    b.status = "committing"
    job = enqueue(db, p.tenant_id, "ingestion.commit", {"batch_id": str(b.id)}, idempotency_key=f"commit:{b.id}", created_by=p.user_id)
    audit(db, p, "ingestion.commit", "ingestion_batch", b.id, changes={"rows_valid": b.rows_valid})
    return {"job_id": str(job), "status": "queued"}


@router.get("/quality/issues")
def quality_issues(page: PageParams = Depends(), status: str | None = Query("open", max_length=30),
                   issue_type: str | None = Query(None, max_length=60), severity: str | None = Query(None, max_length=20),
                   p: Principal = Depends(require(P.QUALITY_READ)), db: Session = Depends(get_db)) -> dict:
    stmt = select(DataQualityIssue, Customer.display_name, Customer.display_name_ar, Customer.external_id)\
        .outerjoin(Customer, Customer.id == DataQualityIssue.customer_id)
    if status == "open":
        stmt = stmt.where(DataQualityIssue.status.notin_(["resolved", "waived"]))
    elif status and status != "all":
        stmt = stmt.where(DataQualityIssue.status == status)
    if issue_type:
        stmt = stmt.where(DataQualityIssue.issue_type == issue_type)
    if severity:
        stmt = stmt.where(DataQualityIssue.severity == severity)

    def m(r):
        d = to_dict(r[0])
        d.update(customer_name=r[1], customer_name_ar=r[2], customer_external_id=r[3])
        return d

    return paginate(db, stmt, page, {"created": DataQualityIssue.created_at, "due": DataQualityIssue.due_at}, "-created", m)


@router.get("/quality/summary")
def quality_summary(p: Principal = Depends(require(P.QUALITY_READ)), db: Session = Depends(get_db)) -> dict:
    by_type = db.execute(select(DataQualityIssue.issue_type, DataQualityIssue.severity, func.count())
                         .where(DataQualityIssue.status.notin_(["resolved", "waived"]))
                         .group_by(DataQualityIssue.issue_type, DataQualityIssue.severity)).all()
    by_field = db.execute(select(DataQualityIssue.field, func.count()).where(DataQualityIssue.status.notin_(["resolved", "waived"]))
                          .group_by(DataQualityIssue.field).order_by(func.count().desc()).limit(20)).all()
    score = db.execute(text("SELECT width_bucket(quality_score, 0, 1.0001, 10) AS b, count(*) FROM customers "
                            "WHERE quality_score IS NOT NULL GROUP BY 1 ORDER BY 1")).all()
    with system_session() as sdb:
        staleness = [dict(r) for r in sdb.execute(text("SELECT * FROM rasd_system_stats() WHERE metric='source_staleness_hours'")).mappings()]
    return {"by_type": [{"issue_type": t, "severity": s, "count": c} for t, s, c in by_type],
            "by_field": [{"field": f, "count": c} for f, c in by_field],
            "score_histogram": [{"bucket": b, "count": c} for b, c in score],
            "source_staleness": jsonable(staleness)}


class IssueAction(BaseModel):
    action: str = Field(pattern="^(assign|waive|resolve)$")
    owner_id: uuid.UUID | None = None
    reason: str = Field(min_length=5, max_length=4000)


@router.post("/quality/issues/{qid}/actions")
def issue_action(qid: uuid.UUID, body: IssueAction, p: Principal = Depends(require(P.QUALITY_MANAGE)), db: Session = Depends(get_db)) -> dict:
    q = db.get(DataQualityIssue, qid)
    if q is None:
        raise not_found("issue")
    if q.status in ("resolved", "waived"):
        raise conflict("invalid_state", "Issue is closed")
    if body.action == "assign":
        q.owner_id = body.owner_id or p.user_id
        q.status = "assigned"
        q.due_at = q.due_at or utcnow() + timedelta(days=7)
    elif body.action == "waive":
        if q.severity == "high" and not p.has(P.CASES_APPROVE):
            raise forbidden("approval_required", "High-severity issues can only be waived by a compliance manager")
        q.status = "waived"
        q.resolution = body.reason
        q.resolved_by = p.user_id
        q.resolved_at = utcnow()
    else:
        # Manual resolution is only for issues not tied to profile facts; profile gaps resolve via verified updates.
        if q.record_type == "customer_profile" and q.issue_type in ("missing", "stale", "expired", "contradictory"):
            raise conflict("verification_required", "Resolve this issue through a branch verification request")
        q.status = "resolved"
        q.resolution = body.reason
        q.resolved_by = p.user_id
        q.resolved_at = utcnow()
    audit(db, p, f"quality.{body.action}", "data_quality_issue", qid, reason=body.reason)
    return to_dict(q)


# --------------------------------------------------------------------------- analysis runs & jobs


class AnalysisRequest(BaseModel):
    scope: str = Field(pattern="^(all|customers)$")
    customer_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000)
    resolve_identities: bool = False


@router.post("/analysis/runs", status_code=202)
def request_analysis(body: AnalysisRequest, p: Principal = Depends(require(P.ANALYSIS_RUN)), db: Session = Depends(get_db)) -> dict:
    if body.scope == "customers" and not body.customer_ids:
        raise invalid("customers_required", "Select customers")
    if body.scope == "all" and not p.has(P.CASES_READ_ALL):
        raise forbidden("permission_denied", "Full re-analysis requires a senior role")
    ids = [str(c) for c in body.customer_ids] if body.scope == "customers" else None
    job = enqueue(db, p.tenant_id, "analysis.run", {"customer_ids": ids, "trigger": "manual", "resolve_identities": body.resolve_identities},
                  created_by=p.user_id, priority=60)
    audit(db, p, "analysis.requested", "tenant", p.tenant_id, changes={"scope": body.scope, "count": len(body.customer_ids)})
    return {"job_id": str(job), "status": "queued"}


@router.get("/analysis/runs")
def analysis_runs(page: PageParams = Depends(), p: Principal = Depends(require(P.ANALYSIS_RUN)), db: Session = Depends(get_db)) -> dict:
    stmt = select(AnalysisRun.batch_ref, AnalysisRun.trigger, AnalysisRun.policy_version, func.count().label("customers"),
                  func.min(AnalysisRun.started_at).label("started_at"), func.max(AnalysisRun.finished_at).label("finished_at"),
                  func.percentile_cont(0.95).within_group(AnalysisRun.duration_ms).label("p95_ms"))\
        .group_by(AnalysisRun.batch_ref, AnalysisRun.trigger, AnalysisRun.policy_version)
    return paginate(db, stmt, page, {"started": func.min(AnalysisRun.started_at)}, "-started",
                    lambda r: {"batch_ref": r[0], "trigger": r[1], "policy_version": r[2], "customers": r[3],
                               "started_at": jsonable(r[4]), "finished_at": jsonable(r[5]),
                               "p95_ms": round(float(r[6]), 2) if r[6] is not None else None})


@router.get("/jobs")
def list_jobs(page: PageParams = Depends(), status: str | None = Query(None, max_length=20),
              p: Principal = Depends(require_any(P.SYSTEM_HEALTH, P.ANALYSIS_RUN, P.INGESTION_MANAGE, P.SIMULATION_RUN)),
              db: Session = Depends(get_db)) -> dict:
    stmt = select(Job)
    if not p.has(P.SYSTEM_HEALTH):
        stmt = stmt.where(Job.created_by == p.user_id)
    if status:
        stmt = stmt.where(Job.status == status)
    return paginate(db, stmt, page, {"created": Job.created_at}, "-created", lambda r: to_dict(r[0], exclude={"payload"}))


@router.get("/jobs/{jid}")
def job_detail(jid: uuid.UUID, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    j = db.get(Job, jid)
    if j is None or (j.created_by != p.user_id and not p.has(P.SYSTEM_HEALTH)):
        raise not_found("job")
    return to_dict(j, exclude={"payload"})


@router.post("/jobs/{jid}/retry", status_code=202)
def retry_job(jid: uuid.UUID, p: Principal = Depends(require(P.JOBS_RETRY)), db: Session = Depends(get_db)) -> dict:
    j = db.get(Job, jid)
    if j is None:
        raise not_found("job")
    if j.status not in ("dead", "failed"):
        raise conflict("invalid_state", "Only failed or dead-lettered jobs can be retried")
    j.status = "queued"
    j.attempts = 0
    j.run_after = utcnow()
    j.last_error = None
    audit(db, p, "jobs.retry", "job", jid, changes={"kind": j.kind})
    return {"status": "queued"}


# --------------------------------------------------------------------------- system health


@router.get("/system/health")
def system_health(p: Principal = Depends(require(P.SYSTEM_HEALTH)), db: Session = Depends(get_db)) -> dict:
    with system_session() as sdb:
        stats = [dict(r) for r in sdb.execute(text("SELECT * FROM rasd_system_stats()")).mappings()]
    if not p.tenant_is_platform:
        # Tenant admins see only their own tenant's job metrics.
        stats = [s for s in stats if s["metric"] not in ("tenants",)]
        own = db.execute(select(Job.status, Job.kind, func.count()).group_by(Job.status, Job.kind)).all()
        stats = [s for s in stats if s["metric"] != "jobs"] + [
            {"metric": "jobs", "label": f"{st}:{k}", "value": n} for st, k, n in own]
    from rasd.api.ratelimit import limiter

    lat = db.execute(text("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms), "
                          "percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms), count(*) FROM analysis_runs "
                          "WHERE finished_at > now() - interval '7 days'")).first()
    dead = db.scalar(select(func.count()).select_from(Job).where(Job.status == "dead"))
    return {"stats": jsonable(stats), "rate_limiter": limiter().backend,
            "analysis_latency_ms_7d": {"p50": lat[0], "p95": lat[1], "runs": lat[2]}, "dead_letter_jobs": dead,
            "engine_version": ENGINE_VERSION, "agent_versions": AGENT_VERSIONS, "environment": get_settings().environment,
            "external_llm_enabled": get_settings().external_llm_enabled, "antivirus": bool(get_settings().clamav_host)}


# --------------------------------------------------------------------------- simulation lab


def _synthetic_only(p: Principal) -> None:
    if not p.tenant_is_synthetic:
        raise forbidden("synthetic_only", "The simulation lab is only available in synthetic tenants")


@router.get("/simulation/runs")
def simulation_runs(p: Principal = Depends(require(P.SIMULATION_READ)), db: Session = Depends(get_db)) -> list[dict]:
    _synthetic_only(p)
    return [to_dict(s) for s in db.scalars(select(SimulationRun).order_by(SimulationRun.created_at.desc()).limit(50))]


class SimulationRequest(BaseModel):
    split: str = Field("test", pattern="^(train|validation|test|all)$")
    reason: str = Field(min_length=5, max_length=1000)


@router.post("/simulation/runs", status_code=202)
def start_simulation(body: SimulationRequest, p: Principal = Depends(require(P.SIMULATION_RUN)), db: Session = Depends(get_db)) -> dict:
    _synthetic_only(p)
    running = db.scalar(select(func.count()).select_from(SimulationRun).where(SimulationRun.status.in_(["queued", "running"])))
    if running:
        raise conflict("simulation_running", "A simulation is already running")
    t = db.get(Tenant, p.tenant_id)
    ds = (t.settings or {}).get("dataset") or {}
    if not ds:
        raise conflict("no_dataset", "Generate the synthetic dataset first (rasd.cli generate)")
    pol = active_policy(db, p.tenant_id)
    sim = SimulationRun(tenant_id=p.tenant_id, dataset_version=ds.get("version", "unknown"), seed=ds.get("seed", 0),
                        engine_version=ENGINE_VERSION, policy_version=pol.version, split=body.split, status="queued",
                        params={"reason": body.reason}, created_by=p.user_id)
    db.add(sim)
    db.flush()
    job = enqueue(db, p.tenant_id, "simulation.run", {"simulation_run_id": str(sim.id)}, created_by=p.user_id,
                  idempotency_key=f"sim:{sim.id}", max_attempts=1)
    sim.job_id = job
    audit(db, p, "simulation.start", "simulation_run", sim.id, reason=body.reason, changes={"split": body.split})
    return {"simulation_run_id": str(sim.id), "job_id": str(job), "status": "queued"}


@router.get("/simulation/runs/{sid}")
def simulation_detail(sid: uuid.UUID, p: Principal = Depends(require(P.SIMULATION_READ)), db: Session = Depends(get_db)) -> dict:
    _synthetic_only(p)
    sim = db.get(SimulationRun, sid)
    if sim is None:
        raise not_found("simulation run")
    results = db.scalars(select(BenchmarkResult).where(BenchmarkResult.simulation_run_id == sid)).all()
    return {"run": to_dict(sim), "results": [to_dict(r) for r in results],
            "disclaimer": ("Synthetic benchmark. The generator and the detection rules were built by the same team, "
                           "so results measure consistency with the designed scenarios, not real-world performance.")}


# --------------------------------------------------------------------------- tenant settings


@router.get("/tenant")
def tenant_info(p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    t = db.get(Tenant, p.tenant_id)
    d = to_dict(t, exclude={"settings"})
    s = copy.deepcopy(t.settings or {})
    d["settings"] = {k: s[k] for k in ("analysis_as_of", "dataset") if k in s}
    return d


