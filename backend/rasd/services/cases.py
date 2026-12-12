"""Case lifecycle (spec section 8): enforced transitions, permissions, assignment checks,
separation of duties (no self-approval), required reasons, time accounting that separates
human, external-waiting and machine time, and optimistic concurrency."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rasd.api.common import ApiError, Principal, audit, audit_denied, conflict, forbidden, invalid, require_reason
from rasd.models import (
    Alert,
    Case,
    CaseAssignment,
    CaseEvent,
    CommitteeDecision,
    Notification,
    User,
    UserRole,
)
from rasd.security.rbac import P, Role

OUTCOMES = {"no_further_action", "insufficient_information", "escalated", "referred_for_reporting"}
OPEN_STATUSES = {"new", "triaged", "assigned", "under_review", "awaiting_verification", "reanalysis", "manager_review",
                 "committee_review", "reopened"}


@dataclass(frozen=True)
class Transition:
    name: str
    sources: frozenset[str]
    target: str
    permission: P
    owner_only: bool = False
    reason_required: bool = True


TRANSITIONS = {
    t.name: t
    for t in [
        Transition("triage", frozenset({"new", "reopened"}), "triaged", P.CASES_ASSIGN, reason_required=False),
        Transition("assign", frozenset({"new", "triaged", "reopened", "assigned", "under_review"}), "assigned", P.CASES_ASSIGN),
        Transition("start_review", frozenset({"assigned"}), "under_review", P.CASES_WORK, owner_only=True, reason_required=False),
        Transition("request_reanalysis", frozenset({"under_review"}), "reanalysis", P.CASES_WORK, owner_only=True),
        Transition("propose_closure", frozenset({"under_review"}), "manager_review", P.CASES_WORK, owner_only=True),
        Transition("return_to_analyst", frozenset({"manager_review", "committee_review"}), "under_review", P.CASES_APPROVE),
        Transition("approve_closure", frozenset({"manager_review"}), "closed", P.CASES_APPROVE),
        Transition("escalate_to_committee", frozenset({"manager_review"}), "committee_review", P.CASES_APPROVE),
        Transition("finalize_committee", frozenset({"committee_review"}), "closed", P.CASES_APPROVE),
        Transition("reopen", frozenset({"closed"}), "reopened", P.CASES_APPROVE),
    ]
}
# System-driven transitions (verification workflow / worker), never callable from the API directly.
SYSTEM_TRANSITIONS = {
    "await_verification": (frozenset({"under_review", "assigned"}), "awaiting_verification"),
    "verification_resolved": (frozenset({"awaiting_verification"}), "reanalysis"),
    "reanalysis_complete": (frozenset({"reanalysis"}), "under_review"),
}


def utcnow() -> datetime:
    return datetime.now(UTC)


def is_assigned(db: Session, case: Case, user_id: uuid.UUID, roles: tuple[str, ...] = ("owner", "reviewer", "committee")) -> bool:
    return bool(db.scalar(select(func.count()).select_from(CaseAssignment).where(
        CaseAssignment.case_id == case.id, CaseAssignment.user_id == user_id, CaseAssignment.active.is_(True),
        CaseAssignment.assignment_role.in_(roles))))


def can_view(db: Session, p: Principal, case: Case) -> bool:
    if p.has(P.CASES_READ_ALL):
        return True
    if p.has(P.CASES_READ_ASSIGNED) and (case.owner_id == p.user_id or is_assigned(db, case, p.user_id)):
        return True
    return False


def get_case_for(db: Session, p: Principal, case_id: uuid.UUID) -> Case:
    case = db.get(Case, case_id)
    if case is None:
        raise ApiError(404, "not_found", "case not found")
    if not can_view(db, p, case):
        audit_denied(p, "case.view", "case", case_id, "not assigned")
        raise ApiError(404, "not_found", "case not found")  # do not reveal existence
    return case


def _account_time(case: Case, now: datetime) -> None:
    elapsed = max(0.0, (now - case.status_changed_at).total_seconds())
    if case.status == "awaiting_verification":
        case.external_wait_seconds += elapsed
    elif case.status == "reanalysis":
        case.machine_seconds += elapsed
    elif case.status not in ("new", "closed"):
        case.human_seconds += elapsed


def _move(db: Session, case: Case, target: str, actor_id: uuid.UUID | None, event: str, reason: str | None, data: dict) -> None:
    now = utcnow()
    _account_time(case, now)
    src = case.status
    case.status = target
    case.status_changed_at = now
    if target == "closed":
        case.closed_at = now
    db.add(CaseEvent(tenant_id=case.tenant_id, case_id=case.id, event_type=event, from_status=src, to_status=target,
                     actor_id=actor_id, reason=reason, data=data))


def _notify(db: Session, tenant_id: uuid.UUID, user_ids: list[uuid.UUID], kind: str, title_key: str, params: dict, link: str) -> None:
    for uid in set(user_ids):
        db.add(Notification(tenant_id=tenant_id, user_id=uid, kind=kind, title_key=title_key, params=params, link=link))


def users_with_role(db: Session, tenant_id: uuid.UUID, role: Role) -> list[uuid.UUID]:
    return list(db.scalars(select(UserRole.user_id).join(User, User.id == UserRole.user_id).where(
        UserRole.tenant_id == tenant_id, UserRole.role == role.value, UserRole.active.is_(True), User.active.is_(True))))


def system_transition(db: Session, case: Case, name: str, data: dict | None = None) -> bool:
    sources, target = SYSTEM_TRANSITIONS[name]
    if case.status not in sources:
        return False
    _move(db, case, target, None, name, None, data or {})
    return True


def transition(db: Session, p: Principal, case: Case, name: str, *, expected_version: int | None, reason: str | None,
               payload: dict) -> Case:
    t = TRANSITIONS.get(name)
    if t is None:
        raise invalid("unknown_transition", f"Unknown transition {name}", {"allowed": sorted(TRANSITIONS)})
    if expected_version is not None and expected_version != case.lock_version:
        raise conflict("version_conflict", "The case was changed by someone else; reload and retry",
                       {"current_version": case.lock_version})
    if not p.has(t.permission):
        audit_denied(p, f"case.{name}", "case", case.id, "missing permission")
        raise forbidden("permission_denied", "You do not have permission for this case action")
    if case.status not in t.sources:
        raise conflict("invalid_transition", f"Cannot {name} a case in status {case.status}",
                       {"status": case.status, "allowed_from": sorted(t.sources)})
    if t.owner_only and case.owner_id != p.user_id:
        audit_denied(p, f"case.{name}", "case", case.id, "not case owner")
        raise forbidden("not_case_owner", "Only the assigned analyst can do this")
    r = require_reason(reason) if t.reason_required else (reason or None)
    data: dict = {}

    if name == "assign":
        assignee_id = uuid.UUID(str(payload.get("assignee_id")))
        if assignee_id == p.user_id and not p.has(P.CASES_APPROVE):
            pass  # a senior analyst may take a case themselves; approval rights remain separate
        roles = set(db.scalars(select(UserRole.role).where(UserRole.user_id == assignee_id, UserRole.active.is_(True))))
        if not roles & {Role.ANALYST.value, Role.SENIOR_ANALYST.value}:
            raise invalid("invalid_assignee", "Cases can only be assigned to analysts")
        db.query(CaseAssignment).filter(CaseAssignment.case_id == case.id, CaseAssignment.assignment_role == "owner",
                                        CaseAssignment.active.is_(True)).update({"active": False})
        db.add(CaseAssignment(tenant_id=case.tenant_id, case_id=case.id, user_id=assignee_id, assignment_role="owner",
                              assigned_by=p.user_id))
        case.owner_id = assignee_id
        data["assignee_id"] = str(assignee_id)
        _notify(db, case.tenant_id, [assignee_id], "case_assigned", "notif.case_assigned", {"reference": case.reference},
                f"/cases/{case.id}")
    elif name == "triage":
        prio = payload.get("priority")
        if prio:
            if prio not in ("verification_needed", "routine_review", "priority_review", "urgent"):
                raise invalid("invalid_priority", "Unknown priority")
            data["priority"] = {"from": case.priority, "to": prio}
            case.priority = prio
    elif name == "propose_closure":
        outcome = payload.get("outcome")
        if outcome not in OUTCOMES:
            raise invalid("invalid_outcome", "Choose a closure outcome", {"allowed": sorted(OUTCOMES)})
        case.proposed_outcome = outcome
        case.proposed_by = p.user_id
        data["proposed_outcome"] = outcome
        _notify(db, case.tenant_id, users_with_role(db, case.tenant_id, Role.COMPLIANCE_MANAGER), "case_for_approval",
                "notif.case_for_approval", {"reference": case.reference}, f"/cases/{case.id}")
    elif name in ("approve_closure", "finalize_committee"):
        if case.proposed_by == p.user_id or case.owner_id == p.user_id:
            audit_denied(p, f"case.{name}", "case", case.id, "self-approval")
            raise forbidden("self_approval", "You cannot approve a decision you proposed")
        outcome = payload.get("outcome") or case.proposed_outcome
        if outcome not in OUTCOMES:
            raise invalid("invalid_outcome", "Choose a closure outcome", {"allowed": sorted(OUTCOMES)})
        if name == "finalize_committee":
            votes = list(db.scalars(select(CommitteeDecision).where(CommitteeDecision.case_id == case.id)))
            quorum = int(payload.get("quorum") or 2)
            if len(votes) < quorum:
                raise conflict("quorum_not_met", f"{len(votes)} of {quorum} committee decisions recorded")
            data["votes"] = {v.decision: sum(1 for x in votes if x.decision == v.decision) for v in votes}
        if outcome != case.proposed_outcome:
            data["override"] = {"proposed": case.proposed_outcome, "final": outcome}
        case.outcome = outcome
        case.decision_reason = r
        data["outcome"] = outcome
        db.query(Alert).filter(Alert.case_id == case.id, Alert.source == "rasd").update({"status": "closed"})
    elif name == "escalate_to_committee":
        members = [uuid.UUID(str(m)) for m in payload.get("committee_member_ids") or []]
        allowed = set(users_with_role(db, case.tenant_id, Role.COMMITTEE_MEMBER))
        if len(members) < 2 or not set(members) <= allowed:
            raise invalid("invalid_committee", "Select at least two committee members")
        for m in members:
            db.add(CaseAssignment(tenant_id=case.tenant_id, case_id=case.id, user_id=m, assignment_role="committee",
                                  assigned_by=p.user_id))
        case.committee_required = True
        data["committee"] = [str(m) for m in members]
        _notify(db, case.tenant_id, members, "committee_review", "notif.committee_review", {"reference": case.reference},
                f"/committee/{case.id}")
    elif name == "reopen":
        case.outcome = None
        case.proposed_outcome = None
        case.proposed_by = None
        case.closed_at = None
        case.sla_due_at = utcnow() + (case.sla_due_at - case.opened_at)
        case.overdue_escalated = False
    elif name == "return_to_analyst" and case.owner_id:
        _notify(db, case.tenant_id, [case.owner_id], "case_returned", "notif.case_returned", {"reference": case.reference},
                f"/cases/{case.id}")

    before = case.status
    _move(db, case, t.target, p.user_id, name, r, data)
    if name == "request_reanalysis":
        from rasd.services.jobs import enqueue

        enqueue(db, case.tenant_id, "case.reanalyze", {"case_id": str(case.id)}, created_by=p.user_id, priority=20)
    db.flush()
    audit(db, p, f"case.{name}", "case", case.id, reason=r, changes={"from": before, "to": t.target, **data})
    return case


def record_committee_decision(db: Session, p: Principal, case: Case, decision: str, reason: str) -> CommitteeDecision:
    if case.status != "committee_review":
        raise conflict("invalid_state", "Case is not awaiting a committee decision")
    if not is_assigned(db, case, p.user_id, ("committee",)):
        audit_denied(p, "committee.decide", "case", case.id, "not an assigned committee member")
        raise forbidden("not_committee_member", "You are not assigned to this committee review")
    if decision not in OUTCOMES:
        raise invalid("invalid_outcome", "Unknown decision", {"allowed": sorted(OUTCOMES)})
    r = require_reason(reason)
    existing = db.scalar(select(CommitteeDecision).where(CommitteeDecision.case_id == case.id,
                                                         CommitteeDecision.member_id == p.user_id))
    if existing:
        raise conflict("already_decided", "You already recorded a decision for this case")
    d = CommitteeDecision(tenant_id=case.tenant_id, case_id=case.id, member_id=p.user_id, decision=decision, reason=r)
    db.add(d)
    db.add(CaseEvent(tenant_id=case.tenant_id, case_id=case.id, event_type="committee_decision", actor_id=p.user_id,
                     reason=r, data={"decision": decision}))
    db.flush()
    audit(db, p, "committee.decide", "case", case.id, reason=r, changes={"decision": decision})
    return d


def allowed_actions(db: Session, p: Principal, case: Case) -> list[str]:
    acts = []
    for name, t in TRANSITIONS.items():
        if case.status not in t.sources or not p.has(t.permission):
            continue
        if t.owner_only and case.owner_id != p.user_id:
            continue
        if name in ("approve_closure", "finalize_committee") and p.user_id in (case.proposed_by, case.owner_id):
            continue
        acts.append(name)
    if case.status == "under_review" and case.owner_id == p.user_id and p.has(P.VERIFICATION_REQUEST):
        acts.append("request_verification")
    if case.status == "committee_review" and p.has(P.COMMITTEE_DECIDE) and is_assigned(db, case, p.user_id, ("committee",)):
        acts.append("committee_decide")
    return acts


def sla_check(db: Session, tenant_id: uuid.UUID) -> dict:
    """Escalate overdue cases and late branch responses to managers (runs every few minutes)."""
    from rasd.models import VerificationRequest

    now = utcnow()
    managers = users_with_role(db, tenant_id, Role.COMPLIANCE_MANAGER)
    overdue_cases = list(db.scalars(select(Case).where(Case.tenant_id == tenant_id, Case.status.in_(OPEN_STATUSES),
                                                       Case.sla_due_at < now, Case.overdue_escalated.is_(False)).limit(500)))
    for c in overdue_cases:
        c.overdue_escalated = True
        db.add(CaseEvent(tenant_id=tenant_id, case_id=c.id, event_type="sla_overdue_escalated", data={"due": c.sla_due_at.isoformat()}))
        _notify(db, tenant_id, managers, "case_overdue", "notif.case_overdue", {"reference": c.reference}, f"/cases/{c.id}")
        audit(db, None, "case.sla_escalated", "case", c.id, tenant_id=tenant_id, actor_name="system")
    late = list(db.scalars(select(VerificationRequest).where(
        VerificationRequest.tenant_id == tenant_id, VerificationRequest.status == "open",
        VerificationRequest.due_at < now, VerificationRequest.overdue_escalated.is_(False)).limit(500)))
    for v in late:
        v.overdue_escalated = True
        _notify(db, tenant_id, managers + [v.requested_by], "verification_overdue", "notif.verification_overdue",
                {"reference": v.reference}, "/verification")
        audit(db, None, "verification.sla_escalated", "verification_request", v.id, tenant_id=tenant_id, actor_name="system")
    return {"overdue_cases": len(overdue_cases), "late_verifications": len(late)}
