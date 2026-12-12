"""Alerts, cases (lifecycle with optimistic concurrency), notes, tasks, committee decisions."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from rasd.api.common import (
    PageParams,
    Principal,
    audit,
    conflict,
    get_db,
    idem_lookup,
    idem_store,
    idempotency_key,
    invalid,
    not_found,
    paginate,
    require,
    require_any,
    utcnow,
)
from rasd.api.serialize import to_dict
from rasd.models import (
    AgentResult,
    Alert,
    CaseAlert,
    CaseAssignment,
    CaseEvent,
    CaseNote,
    CaseTask,
    CommitteeDecision,
    Customer,
    Evidence,
    Report,
    RiskAssessment,
    User,
    VerificationRequest,
)
from rasd.models import Case as CaseModel
from rasd.security.rbac import P, Role
from rasd.services import cases as case_svc
from rasd.services.refs import next_ref

router = APIRouter(tags=["cases"])


# --------------------------------------------------------------------------- alerts


@router.get("/alerts")
def list_alerts(page: PageParams = Depends(), status: str | None = Query("open", max_length=20),
                priority: str | None = Query(None, max_length=30), category: str | None = Query(None, max_length=40),
                source: str | None = Query(None, max_length=20), unassigned: bool = False,
                p: Principal = Depends(require(P.ALERTS_READ)), db: Session = Depends(get_db)) -> dict:
    stmt = select(Alert, Customer.display_name, Customer.display_name_ar, Customer.external_id)\
        .join(Customer, Customer.id == Alert.customer_id)
    if status and status != "all":  # "all" is explicit because browsers drop empty query values
        stmt = stmt.where(Alert.status == status)
    if priority:
        stmt = stmt.where(Alert.priority == priority)
    if category:
        stmt = stmt.where(Alert.category == category)
    if source:
        stmt = stmt.where(Alert.source == source)
    if unassigned:
        stmt = stmt.where(Alert.case_id.is_(None))
    prio_rank = func.array_position(["urgent", "priority_review", "routine_review", "verification_needed", "monitor"], Alert.priority)

    def m(r):
        d = to_dict(r[0])
        d.update(customer_name=r[1], customer_name_ar=r[2], customer_external_id=r[3])
        return d

    return paginate(db, stmt, page, {"created": Alert.created_at, "priority": prio_rank, "occurrences": Alert.occurrences},
                    "priority", m)


class AlertGroup(BaseModel):
    alert_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=5, max_length=4000)
    case_id: uuid.UUID | None = None


@router.post("/alerts/group", status_code=201)
def group_alerts(body: AlertGroup, request: Request, key: str | None = Depends(idempotency_key),
                 p: Principal = Depends(require(P.ALERTS_MANAGE)), db: Session = Depends(get_db)) -> dict:
    """Group alerts of one customer into a new or existing case."""
    payload = body.model_dump(mode="json")
    prev = idem_lookup(db, p, request, key, payload)
    if prev:
        return prev.response
    alerts = db.scalars(select(Alert).where(Alert.id.in_(body.alert_ids))).all()
    if len(alerts) != len(set(body.alert_ids)):
        raise not_found("alert")
    customers = {a.customer_id for a in alerts}
    if len(customers) != 1:
        raise invalid("mixed_customers", "Alerts must belong to one customer")
    cid = customers.pop()
    if body.case_id:
        case = case_svc.get_case_for(db, p, body.case_id)
        if case.customer_id != cid:
            raise invalid("case_customer_mismatch", "Case belongs to another customer")
        if case.status == "closed":
            raise conflict("case_closed", "Reopen the case first")
    else:
        now = utcnow()
        from datetime import timedelta

        from rasd.services.policy import active_policy, merged_config

        cfg = merged_config(active_policy(db, p.tenant_id).config)
        order = ["urgent", "priority_review", "routine_review", "verification_needed", "monitor"]
        prio = min((a.priority for a in alerts), key=lambda x: order.index(x) if x in order else 9)
        case = CaseModel(tenant_id=p.tenant_id, reference=next_ref(db, "CASE"), customer_id=cid, status="new",
                         priority=prio if prio != "monitor" else "routine_review",
                         categories=sorted({a.category for a in alerts}), opened_at=now, status_changed_at=now,
                         sla_due_at=now + timedelta(hours=int(cfg["cases"]["sla_hours"])),
                         latest_assessment_id=next((a.assessment_id for a in alerts if a.assessment_id), None))
        db.add(case)
        db.flush()
        db.add(CaseEvent(tenant_id=p.tenant_id, case_id=case.id, event_type="created", to_status="new",
                         actor_id=p.user_id, reason=body.reason, data={"alerts": [str(a.id) for a in alerts]}))
    for a in alerts:
        if a.case_id and a.case_id != case.id:
            raise conflict("alert_in_other_case", "An alert already belongs to another case", {"alert_id": str(a.id)})
        a.case_id = case.id
        a.status = "in_case"
        if not db.scalar(select(CaseAlert).where(CaseAlert.case_id == case.id, CaseAlert.alert_id == a.id)):
            db.add(CaseAlert(tenant_id=p.tenant_id, case_id=case.id, alert_id=a.id))
    db.flush()
    audit(db, p, "alerts.group", "case", case.id, reason=body.reason, changes={"alerts": [str(a.id) for a in alerts]})
    out = {"case_id": str(case.id), "reference": case.reference}
    idem_store(db, p, request, key, payload, 201, out)
    return out


class AlertDismiss(BaseModel):
    reason: str = Field(min_length=5, max_length=4000)


@router.post("/alerts/{aid}/dismiss")
def dismiss_alert(aid: uuid.UUID, body: AlertDismiss, p: Principal = Depends(require(P.ALERTS_MANAGE)),
                  db: Session = Depends(get_db)) -> dict:
    a = db.get(Alert, aid)
    if a is None:
        raise not_found("alert")
    if a.mandatory:
        raise conflict("mandatory_alert", "Mandatory upstream alerts cannot be dismissed; route them to a case")
    if a.status != "open":
        raise conflict("invalid_state", f"Alert is {a.status}")
    a.status = "dismissed"
    audit(db, p, "alert.dismiss", "alert", aid, reason=body.reason)
    return {"ok": True}


# --------------------------------------------------------------------------- cases


def _case_summary(c: CaseModel, cust_name: str | None, cust_name_ar: str | None, owner: str | None) -> dict:
    d = to_dict(c, only={"id", "reference", "status", "priority", "categories", "opened_at", "sla_due_at", "outcome",
                         "proposed_outcome", "owner_id", "customer_id", "closed_at", "lock_version"})
    d.update(customer_name=cust_name, customer_name_ar=cust_name_ar, owner_name=owner,
             overdue=bool(c.status != "closed" and c.sla_due_at and c.sla_due_at < datetime.now(UTC)))
    return d


@router.get("/cases")
def list_cases(page: PageParams = Depends(), status: str | None = Query(None, max_length=30),
               priority: str | None = Query(None, max_length=30), mine: bool = False, overdue: bool = False,
               open_only: bool = True, q: str | None = Query(None, max_length=60),
               p: Principal = Depends(require_any(P.CASES_READ_ALL, P.CASES_READ_ASSIGNED)), db: Session = Depends(get_db)) -> dict:
    stmt = select(CaseModel, Customer.display_name, Customer.display_name_ar, User.display_name)\
        .join(Customer, Customer.id == CaseModel.customer_id).outerjoin(User, User.id == CaseModel.owner_id)
    if not p.has(P.CASES_READ_ALL) or mine:
        assigned = select(CaseAssignment.case_id).where(CaseAssignment.user_id == p.user_id, CaseAssignment.active.is_(True))
        stmt = stmt.where(or_(CaseModel.owner_id == p.user_id, CaseModel.id.in_(assigned)))
    if status:
        stmt = stmt.where(CaseModel.status == status)
    elif open_only:
        stmt = stmt.where(CaseModel.status != "closed")
    if priority:
        stmt = stmt.where(CaseModel.priority == priority)
    if overdue:
        stmt = stmt.where(CaseModel.sla_due_at < func.now(), CaseModel.status != "closed")
    if q:
        stmt = stmt.where(or_(CaseModel.reference == q.strip().upper(), func.lower(Customer.display_name).contains(q.lower())))
    prio_rank = func.array_position(["urgent", "priority_review", "routine_review", "verification_needed", "monitor"], CaseModel.priority)
    return paginate(db, stmt, page, {"opened": CaseModel.opened_at, "sla": CaseModel.sla_due_at, "priority": prio_rank,
                                     "reference": CaseModel.reference}, "sla", lambda r: _case_summary(*r))


@router.get("/cases/{case_id}")
def case_detail(case_id: uuid.UUID, p: Principal = Depends(require_any(P.CASES_READ_ALL, P.CASES_READ_ASSIGNED)),
                db: Session = Depends(get_db)) -> dict:
    case = case_svc.get_case_for(db, p, case_id)
    cust = db.get(Customer, case.customer_id)
    ra = db.get(RiskAssessment, case.latest_assessment_id) if case.latest_assessment_id else None
    if ra is None:
        ra = db.scalar(select(RiskAssessment).where(RiskAssessment.customer_id == case.customer_id, RiskAssessment.is_current.is_(True)))
    agents = [to_dict(a) for a in db.scalars(select(AgentResult).where(AgentResult.run_id == ra.run_id))] if ra else []
    ev_ids: set[str] = set()
    for a in agents:
        ev_ids |= set(a.get("evidence_ids") or []) | set(a.get("counterevidence_ids") or [])
    evidence = [to_dict(e) for e in db.scalars(select(Evidence).where(Evidence.id.in_([uuid.UUID(x) for x in ev_ids])))] if ev_ids else []
    alerts = [to_dict(a) for a in db.scalars(select(Alert).join(CaseAlert, CaseAlert.alert_id == Alert.id)
                                             .where(CaseAlert.case_id == case.id))]
    users = {u.id: u for u in db.scalars(select(User).where(User.tenant_id == p.tenant_id))}

    def uname(uid):
        return users[uid].display_name if uid in users else None

    events = []
    for e in db.scalars(select(CaseEvent).where(CaseEvent.case_id == case.id).order_by(CaseEvent.created_at)):
        d = to_dict(e)
        d["actor_name"] = uname(e.actor_id) or ("system" if e.actor_id is None else None)
        events.append(d)
    notes = []
    for n in db.scalars(select(CaseNote).where(CaseNote.case_id == case.id).order_by(CaseNote.created_at)):
        d = to_dict(n)
        d["author_name"] = uname(n.author_id)
        notes.append(d)
    tasks = [dict(to_dict(t), assignee_name=uname(t.assignee_id)) for t in
             db.scalars(select(CaseTask).where(CaseTask.case_id == case.id).order_by(CaseTask.created_at))]
    assignments = [dict(to_dict(a), user_name=uname(a.user_id)) for a in
                   db.scalars(select(CaseAssignment).where(CaseAssignment.case_id == case.id, CaseAssignment.active.is_(True)))]
    votes = [dict(to_dict(v), member_name=uname(v.member_id)) for v in
             db.scalars(select(CommitteeDecision).where(CommitteeDecision.case_id == case.id))]
    vrs = [to_dict(v) for v in db.scalars(select(VerificationRequest).where(VerificationRequest.case_id == case.id)
                                          .order_by(VerificationRequest.created_at))]
    reports = [to_dict(r) for r in db.scalars(select(Report).where(Report.case_id == case.id))]
    d = to_dict(case)
    d["owner_name"] = uname(case.owner_id)
    d["overdue"] = bool(case.status != "closed" and case.sla_due_at < datetime.now(UTC))
    audit(db, p, "case.view", "case", case.id)
    return {
        "case": d, "customer": to_dict(cust, only={"id", "external_id", "display_name", "display_name_ar", "entity_type",
                                                   "branch_code", "segment", "quality_score", "review_status"}),
        "assessment": to_dict(ra), "agent_results": agents, "evidence": evidence, "alerts": alerts, "events": events,
        "notes": notes, "tasks": tasks, "assignments": assignments, "committee_decisions": votes,
        "verification_requests": vrs, "reports": reports, "allowed_actions": case_svc.allowed_actions(db, p, case),
        "outcomes": sorted(case_svc.OUTCOMES),
    }


class TransitionBody(BaseModel):
    action: str = Field(max_length=40)
    reason: str | None = Field(None, max_length=4000)
    expected_version: int | None = None
    assignee_id: uuid.UUID | None = None
    priority: str | None = Field(None, max_length=30)
    outcome: str | None = Field(None, max_length=40)
    committee_member_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)
    quorum: int | None = Field(None, ge=2, le=10)


@router.post("/cases/{case_id}/transitions")
def case_transition(case_id: uuid.UUID, body: TransitionBody, request: Request,
                    if_match: str | None = Header(None, alias="If-Match", max_length=20),
                    key: str | None = Depends(idempotency_key),
                    p: Principal = Depends(require_any(P.CASES_WORK, P.CASES_ASSIGN, P.CASES_APPROVE)),
                    db: Session = Depends(get_db)) -> dict:
    payload = body.model_dump(mode="json")
    prev = idem_lookup(db, p, request, key, payload)
    if prev:
        return prev.response
    case = case_svc.get_case_for(db, p, case_id)
    expected = body.expected_version
    if expected is None and if_match:
        try:
            expected = int(if_match.strip('"'))
        except ValueError:
            raise invalid("invalid_if_match", "If-Match must be the case version")
    if expected is None:
        raise invalid("version_required", "Send expected_version (or If-Match) to avoid overwriting concurrent changes")
    case_svc.transition(db, p, case, body.action, expected_version=expected, reason=body.reason,
                        payload={k: v for k, v in payload.items() if k not in ("action", "reason", "expected_version")})
    db.flush()
    db.refresh(case)
    out = {"id": str(case.id), "status": case.status, "lock_version": case.lock_version}
    idem_store(db, p, request, key, payload, 200, out)
    return out


class NoteBody(BaseModel):
    body: str = Field(min_length=1, max_length=8000)
    confidential: bool = False


@router.post("/cases/{case_id}/notes", status_code=201)
def add_note(case_id: uuid.UUID, body: NoteBody, p: Principal = Depends(require_any(P.CASES_WORK, P.CASES_APPROVE, P.COMMITTEE_DECIDE)),
             db: Session = Depends(get_db)) -> dict:
    case = case_svc.get_case_for(db, p, case_id)
    if case.status == "closed":
        raise conflict("case_closed", "Closed cases are read-only")
    n = CaseNote(tenant_id=p.tenant_id, case_id=case.id, author_id=p.user_id, body=body.body.strip(), confidential=body.confidential)
    db.add(n)
    db.flush()
    audit(db, p, "case.note", "case", case.id, changes={"note_id": str(n.id), "length": len(body.body)})
    return to_dict(n)


class TaskBody(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    assignee_id: uuid.UUID | None = None
    due_at: datetime | None = None


@router.post("/cases/{case_id}/tasks", status_code=201)
def add_task(case_id: uuid.UUID, body: TaskBody, p: Principal = Depends(require_any(P.CASES_WORK, P.CASES_ASSIGN)),
             db: Session = Depends(get_db)) -> dict:
    case = case_svc.get_case_for(db, p, case_id)
    if case.status == "closed":
        raise conflict("case_closed", "Closed cases are read-only")
    if body.assignee_id and db.get(User, body.assignee_id) is None:
        raise not_found("assignee")
    t = CaseTask(tenant_id=p.tenant_id, case_id=case.id, title=body.title.strip(), assignee_id=body.assignee_id or p.user_id,
                 due_at=body.due_at, status="open", created_by=p.user_id)
    db.add(t)
    db.flush()
    audit(db, p, "case.task_created", "case", case.id, changes={"task_id": str(t.id)})
    return to_dict(t)


class TaskUpdate(BaseModel):
    status: str = Field(pattern="^(open|done|cancelled)$")


@router.patch("/cases/{case_id}/tasks/{task_id}")
def update_task(case_id: uuid.UUID, task_id: uuid.UUID, body: TaskUpdate,
                p: Principal = Depends(require_any(P.CASES_WORK, P.CASES_ASSIGN)), db: Session = Depends(get_db)) -> dict:
    case = case_svc.get_case_for(db, p, case_id)
    t = db.get(CaseTask, task_id)
    if t is None or t.case_id != case.id:
        raise not_found("task")
    t.status = body.status
    t.completed_at = utcnow() if body.status == "done" else None
    audit(db, p, "case.task_updated", "case", case.id, changes={"task_id": str(t.id), "status": body.status})
    return to_dict(t)


class CommitteeBody(BaseModel):
    decision: str = Field(max_length=40)
    reason: str = Field(min_length=5, max_length=4000)


@router.post("/cases/{case_id}/committee-decisions", status_code=201)
def committee_decide(case_id: uuid.UUID, body: CommitteeBody, p: Principal = Depends(require(P.COMMITTEE_DECIDE)),
                     db: Session = Depends(get_db)) -> dict:
    case = case_svc.get_case_for(db, p, case_id)
    d = case_svc.record_committee_decision(db, p, case, body.decision, body.reason)
    return to_dict(d)


@router.get("/committee/queue")
def committee_queue(p: Principal = Depends(require(P.COMMITTEE_DECIDE)), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(select(CaseModel, Customer.display_name, Customer.display_name_ar)
                      .join(Customer, Customer.id == CaseModel.customer_id)
                      .join(CaseAssignment, CaseAssignment.case_id == CaseModel.id)
                      .where(CaseAssignment.user_id == p.user_id, CaseAssignment.assignment_role == "committee",
                             CaseAssignment.active.is_(True), CaseModel.status == "committee_review")
                      .order_by(CaseModel.sla_due_at)).all()
    out = []
    for c, n, na in rows:
        d = _case_summary(c, n, na, None)
        mine = db.scalar(select(CommitteeDecision).where(CommitteeDecision.case_id == c.id, CommitteeDecision.member_id == p.user_id))
        d["my_decision"] = mine.decision if mine else None
        d["votes"] = db.scalar(select(func.count()).select_from(CommitteeDecision).where(CommitteeDecision.case_id == c.id))
        out.append(d)
    return out


@router.get("/assignable-users")
def assignable_users(role: str = Query(..., pattern="^(analyst|committee_member|branch_officer)$"),
                     p: Principal = Depends(require_any(P.CASES_ASSIGN, P.CASES_APPROVE, P.VERIFICATION_REQUEST)),
                     db: Session = Depends(get_db)) -> list[dict]:
    roles = {"analyst": [Role.ANALYST.value, Role.SENIOR_ANALYST.value], "committee_member": [Role.COMMITTEE_MEMBER.value],
             "branch_officer": [Role.BRANCH_OFFICER.value]}[role]
    from rasd.models import UserRole

    rows = db.execute(select(User.id, User.display_name, User.display_name_ar, User.branch_code).join(UserRole, UserRole.user_id == User.id)
                      .where(UserRole.role.in_(roles), UserRole.active.is_(True), User.active.is_(True))
                      .distinct().order_by(User.display_name)).all()
    open_load = dict(db.execute(select(CaseModel.owner_id, func.count()).where(CaseModel.status != "closed")
                                .group_by(CaseModel.owner_id)).all())
    return [{"id": str(r[0]), "display_name": r[1], "display_name_ar": r[2], "branch_code": r[3],
             "open_cases": open_load.get(r[0], 0)} for r in rows]
