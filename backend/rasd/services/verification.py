"""Verification requests to branches, responses, reviewer verification, and versioned profile
updates (spec sections 5, 8, 15). Verified data never overwrites history: a new profile version
is created and the previous one is closed with effective_to."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from rasd.api.common import ApiError, Principal, audit, audit_denied, conflict, forbidden, invalid, require_reason
from rasd.models import (
    ContextEvent,
    Customer,
    CustomerProfile,
    DataQualityIssue,
    Document,
    Notification,
    UserRole,
    VerificationRequest,
    VerificationResponse,
)
from rasd.security.crypto import encrypt_field, keyed_hash
from rasd.security.rbac import P, Role
from rasd.services import cases as case_svc
from rasd.services.jobs import enqueue
from rasd.services.refs import next_ref

PROFILE_FIELDS = {
    "name_en": str, "name_ar": str, "occupation": str, "industry": str, "expected_monthly_volume": Decimal,
    "income_range": str, "source_of_funds": str, "residency": str, "registration_number": str,
    "id_document_expiry": date, "expected_activity": str,
}
DOCUMENT_TYPES = {"id_document", "proof_of_income", "sale_contract", "trade_invoice", "shipment_document",
                  "ownership_register", "asset_provider_statement", "employment_letter", "other"}
REASON_CODES = {"kyc_incomplete", "kyc_refresh", "document_expired", "context_verification", "identity_verification",
                "trade_documents", "asset_provenance", "ownership_information", "other"}


def _coerce(field: str, value):
    typ = PROFILE_FIELDS[field]
    if value is None or value == "":
        return None
    try:
        if typ is Decimal:
            d = Decimal(str(value))
            if d < 0 or d > Decimal("1e12"):
                raise ValueError
            return d
        if typ is date:
            return date.fromisoformat(str(value))
    except (InvalidOperation, ValueError):
        raise invalid("invalid_field_value", f"Invalid value for {field}", {"field": field})
    s = str(value).strip()
    if len(s) > 300:
        raise invalid("invalid_field_value", f"Value too long for {field}", {"field": field})
    return s


def _branch_officer_for(db: Session, tenant_id: uuid.UUID, branch_code: str | None) -> uuid.UUID | None:
    from rasd.models import User

    q = select(User.id).join(UserRole, UserRole.user_id == User.id).where(
        User.tenant_id == tenant_id, User.active.is_(True), UserRole.role == Role.BRANCH_OFFICER.value, UserRole.active.is_(True))
    if branch_code:
        own = db.scalar(q.where(User.branch_code == branch_code).limit(1))
        if own:
            return own
    return db.scalar(q.order_by(User.created_at).limit(1))


def create_request(db: Session, p: Principal, *, customer_id: uuid.UUID, case_id: uuid.UUID | None, fields: list[str],
                   documents: list[str], reason_code: str, instructions: str | None, due_days: int | None,
                   quality_issue_ids: list[uuid.UUID], recipient_id: uuid.UUID | None = None,
                   context_event_ids: list[uuid.UUID] | None = None) -> VerificationRequest:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise ApiError(404, "not_found", "customer not found")
    bad = [f for f in fields if f not in PROFILE_FIELDS]
    if bad:
        raise invalid("invalid_fields", "Unknown fields requested", {"fields": bad, "allowed": sorted(PROFILE_FIELDS)})
    bad_docs = [d for d in documents if d not in DOCUMENT_TYPES]
    if bad_docs:
        raise invalid("invalid_documents", "Unknown document types", {"documents": bad_docs})
    if not fields and not documents and not context_event_ids:
        raise invalid("nothing_requested", "Request at least one field, document or context verification")
    if reason_code not in REASON_CODES:
        raise invalid("invalid_reason_code", "Unknown reason code", {"allowed": sorted(REASON_CODES)})
    case = None
    if case_id:
        case = case_svc.get_case_for(db, p, case_id)
        if case.customer_id != customer_id:
            raise invalid("case_customer_mismatch", "Case belongs to another customer")
        if case.owner_id != p.user_id and not p.has(P.CASES_ASSIGN):
            audit_denied(p, "verification.request", "case", case.id, "not case owner")
            raise forbidden("not_case_owner", "Only the case owner can request verification")
    recipient = recipient_id or _branch_officer_for(db, p.tenant_id, customer.branch_code)
    if recipient is None:
        raise conflict("no_branch_officer", "No active branch officer is available to receive this request")
    roles = set(db.scalars(select(UserRole.role).where(UserRole.user_id == recipient, UserRole.active.is_(True))))
    if Role.BRANCH_OFFICER.value not in roles:
        raise invalid("invalid_recipient", "Recipient must be a branch officer")
    due = datetime.now(UTC) + timedelta(days=due_days or 5)
    vr = VerificationRequest(
        tenant_id=p.tenant_id, reference=next_ref(db, "VR"), customer_id=customer_id, case_id=case.id if case else None,
        quality_issue_ids=[str(q) for q in quality_issue_ids], requested_fields=fields,
        requested_documents=documents + [f"context_event:{c}" for c in (context_event_ids or [])],
        instructions=(instructions or "").strip()[:1000] or None, reason_code=reason_code, recipient_id=recipient,
        branch_code=customer.branch_code, due_at=due, status="open", requested_by=p.user_id,
    )
    db.add(vr)
    db.flush()
    for qid in quality_issue_ids:
        issue = db.get(DataQualityIssue, qid)
        if issue and issue.customer_id == customer_id and issue.status in ("open", "assigned"):
            issue.status = "awaiting_verification"
            issue.verification_request_id = vr.id
    if case is not None:
        case_svc.system_transition(db, case, "await_verification", {"verification_request": vr.reference})
    db.add(Notification(tenant_id=p.tenant_id, user_id=recipient, kind="verification_request",
                        title_key="notif.verification_request", params={"reference": vr.reference}, link="/branch"))
    audit(db, p, "verification.request", "verification_request", vr.id,
          changes={"customer_id": str(customer_id), "fields": fields, "documents": documents, "case_id": str(case_id) if case_id else None})
    return vr


def branch_view(vr: VerificationRequest, customer: Customer) -> dict:
    """Minimal necessary information for the branch: no risk data, notes, scores or STR details."""
    return {
        "id": str(vr.id), "reference": vr.reference, "status": vr.status, "due_at": vr.due_at.isoformat(),
        "customer": {"external_id": customer.external_id, "display_name": customer.display_name,
                     "display_name_ar": customer.display_name_ar, "branch_code": customer.branch_code},
        "requested_fields": vr.requested_fields, "requested_documents": vr.requested_documents,
        "instructions": vr.instructions, "reason_code": vr.reason_code, "overdue": vr.due_at < datetime.now(UTC),
    }


def submit_response(db: Session, p: Principal, vr: VerificationRequest, *, field_values: dict, unavailable: dict,
                    explanation: str | None, document_ids: list[uuid.UUID]) -> VerificationResponse:
    if vr.recipient_id != p.user_id:
        audit_denied(p, "verification.respond", "verification_request", vr.id, "not the assigned recipient")
        raise ApiError(404, "not_found", "verification request not found")
    if vr.status != "open":
        raise conflict("invalid_state", f"Request is {vr.status}")
    extra = [f for f in list(field_values) + list(unavailable) if f not in vr.requested_fields]
    if extra:
        raise invalid("fields_not_requested", "Only requested fields can be provided", {"fields": extra})
    coerced = {f: _coerce(f, v) for f, v in field_values.items()}
    for f, why in unavailable.items():
        if not str(why).strip():
            raise invalid("explanation_required", f"Explain why {f} is unavailable")
    docs = []
    for did in document_ids:
        d = db.get(Document, did)
        if d is None or d.uploaded_by != p.user_id or d.scan_status == "rejected":
            raise invalid("invalid_document", "Document not found or not uploaded by you")
        d.access_scope = {**(d.access_scope or {}), "verification_request_id": str(vr.id), "customer_id": str(vr.customer_id)}
        docs.append(str(did))
    resp = VerificationResponse(
        tenant_id=p.tenant_id, request_id=vr.id, responder_id=p.user_id,
        field_values={k: (str(v) if v is not None else None) for k, v in coerced.items()},
        unavailable_fields={k: str(v)[:500] for k, v in unavailable.items()}, explanation=(explanation or "")[:2000] or None,
        document_ids=docs, review_status="pending",
    )
    db.add(resp)
    vr.status = "submitted"
    db.add(Notification(tenant_id=p.tenant_id, user_id=vr.requested_by, kind="verification_submitted",
                        title_key="notif.verification_submitted", params={"reference": vr.reference},
                        link=f"/verification/{vr.id}"))
    db.flush()
    audit(db, p, "verification.respond", "verification_request", vr.id,
          changes={"fields": sorted(field_values), "unavailable": sorted(unavailable), "documents": len(docs)})
    return resp


def new_profile_version(db: Session, p: Principal, customer: Customer, updates: dict, *, reason: str,
                        verified: bool, source: str) -> CustomerProfile:
    current = db.scalar(select(CustomerProfile).where(CustomerProfile.customer_id == customer.id,
                                                      CustomerProfile.version == customer.current_profile_version))
    now = datetime.now(UTC)
    data = {c.name: getattr(current, c.name) for c in CustomerProfile.__table__.columns
            if c.name not in ("id", "created_at", "updated_at")} if current else {
        "tenant_id": customer.tenant_id, "customer_id": customer.id, "field_provenance": {}}
    prov = dict(data.get("field_provenance") or {})
    for field, value in updates.items():
        if field == "registration_number":
            data["registration_number_enc"] = encrypt_field(value)
            data["registration_number_hash"] = keyed_hash(value) if value else None
        else:
            data[field] = value
        prov[field] = {"state": "present" if value is not None else "missing", "source": source,
                       "verified_at": now.isoformat() if verified else None, "verified_by": str(p.user_id) if verified else None}
    data.update(version=(current.version + 1) if current else 1, effective_from=now, effective_to=None,
                verification_status="verified" if verified else "unverified",
                last_verified_at=now if verified else data.get("last_verified_at"),
                verified_by=p.user_id if verified else data.get("verified_by"), change_reason=reason, field_provenance=prov)
    if current:
        current.effective_to = now
    prof = CustomerProfile(**data)
    db.add(prof)
    customer.current_profile_version = prof.version
    if "name_en" in updates and updates["name_en"]:
        customer.display_name = updates["name_en"]
    if "name_ar" in updates and updates["name_ar"]:
        customer.display_name_ar = updates["name_ar"]
    db.flush()
    return prof


def review_response(db: Session, p: Principal, resp: VerificationResponse, *, decision: str, reason: str) -> dict:
    vr = db.get(VerificationRequest, resp.request_id)
    if resp.review_status != "pending":
        raise conflict("already_reviewed", "This response was already reviewed")
    if resp.responder_id == p.user_id:
        audit_denied(p, "verification.review", "verification_request", vr.id, "self-review")
        raise forbidden("self_approval", "You cannot verify your own submission")
    if vr.case_id:
        case = case_svc.get_case_for(db, p, vr.case_id)
    else:
        case = None
    r = require_reason(reason)
    resp.reviewer_id = p.user_id
    resp.reviewed_at = datetime.now(UTC)
    resp.review_reason = r
    result: dict = {"decision": decision}
    if decision == "reject":
        resp.review_status = "rejected"
        vr.status = "open"  # evidence rejected: request is reopened for the branch
        vr.due_at = max(vr.due_at, datetime.now(UTC) + timedelta(days=2))
        db.add(Notification(tenant_id=p.tenant_id, user_id=vr.recipient_id, kind="verification_rejected",
                            title_key="notif.verification_rejected", params={"reference": vr.reference}, link="/branch"))
        audit(db, p, "verification.reject", "verification_request", vr.id, reason=r)
        return result
    if decision != "accept":
        raise invalid("invalid_decision", "Decision must be accept or reject")
    resp.review_status = "accepted"
    vr.status = "accepted"
    vr.resolved_at = datetime.now(UTC)
    customer = db.get(Customer, vr.customer_id)
    updates = {f: _coerce(f, v) for f, v in (resp.field_values or {}).items()}
    if updates or "id_document" in vr.requested_documents or vr.reason_code in ("kyc_refresh", "document_expired"):
        prof = new_profile_version(db, p, customer, updates, reason=f"Verified branch response {vr.reference}: {r}",
                                   verified=True, source=f"verification:{vr.reference}")
        resp.resulting_profile_version = prof.version
        result["profile_version"] = prof.version
    for item in vr.requested_documents:
        if item.startswith("context_event:"):
            ce = db.get(ContextEvent, uuid.UUID(item.split(":", 1)[1]))
            if ce and ce.customer_id == customer.id:
                ce.verification_status = "verified"
                ce.verified_by = p.user_id
                ce.verified_at = datetime.now(UTC)
                result.setdefault("context_verified", []).append(str(ce.id))
    for qid in vr.quality_issue_ids:
        issue = db.get(DataQualityIssue, uuid.UUID(qid))
        if issue and issue.status not in ("resolved", "waived"):
            issue.status = "resolved"
            issue.resolution = f"Resolved by verified response {vr.reference}"
            issue.resolved_by = p.user_id
            issue.resolved_at = datetime.now(UTC)
    if case is not None:
        case_svc.system_transition(db, case, "verification_resolved", {"verification_request": vr.reference})
        enqueue(db, p.tenant_id, "case.reanalyze", {"case_id": str(case.id)}, created_by=p.user_id, priority=20)
    else:
        enqueue(db, p.tenant_id, "analysis.run", {"customer_ids": [str(customer.id)], "trigger": "profile_update"},
                created_by=p.user_id, priority=30)
    audit(db, p, "verification.accept", "verification_request", vr.id, reason=r, changes=result)
    return result


def assert_can_review(db: Session, p: Principal, vr: VerificationRequest) -> None:
    if not p.has(P.VERIFICATION_REVIEW):
        raise forbidden()
    if vr.case_id:
        case_svc.get_case_for(db, p, vr.case_id)
