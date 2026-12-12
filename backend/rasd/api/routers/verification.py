"""Branch verification workflow and document upload/download."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from rasd.api.common import (
    ApiError,
    PageParams,
    Principal,
    audit,
    audit_denied,
    get_db,
    idem_lookup,
    idem_store,
    idempotency_key,
    invalid,
    not_found,
    paginate,
    require,
    require_any,
)
from rasd.api.serialize import to_dict
from rasd.config import get_settings
from rasd.models import Customer, Document, User, VerificationRequest, VerificationResponse
from rasd.security.rbac import P
from rasd.services import cases as case_svc
from rasd.services import storage
from rasd.services import verification as vsvc

router = APIRouter(tags=["verification"])


class VerificationCreate(BaseModel):
    customer_id: uuid.UUID
    case_id: uuid.UUID | None = None
    fields: list[str] = Field(default_factory=list, max_length=20)
    documents: list[str] = Field(default_factory=list, max_length=20)
    context_event_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    quality_issue_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    reason_code: str = Field(max_length=40)
    instructions: str | None = Field(None, max_length=1000)
    due_days: int | None = Field(None, ge=1, le=30)
    recipient_id: uuid.UUID | None = None


@router.get("/verification/options")
def options(p: Principal = Depends(require_any(P.VERIFICATION_REQUEST, P.VERIFICATION_RESPOND))) -> dict:
    return {"fields": sorted(vsvc.PROFILE_FIELDS), "documents": sorted(vsvc.DOCUMENT_TYPES), "reason_codes": sorted(vsvc.REASON_CODES)}


@router.post("/verification-requests", status_code=201)
def create(body: VerificationCreate, request: Request, key: str | None = Depends(idempotency_key),
           p: Principal = Depends(require(P.VERIFICATION_REQUEST)), db: Session = Depends(get_db)) -> dict:
    payload = body.model_dump(mode="json")
    prev = idem_lookup(db, p, request, key, payload)
    if prev:
        return prev.response
    vr = vsvc.create_request(db, p, customer_id=body.customer_id, case_id=body.case_id, fields=body.fields,
                             documents=body.documents, reason_code=body.reason_code, instructions=body.instructions,
                             due_days=body.due_days, quality_issue_ids=body.quality_issue_ids, recipient_id=body.recipient_id,
                             context_event_ids=body.context_event_ids)
    out = to_dict(vr)
    idem_store(db, p, request, key, payload, 201, out)
    return out


@router.get("/verification-requests")
def list_requests(page: PageParams = Depends(), status: str | None = Query(None, max_length=20),
                  p: Principal = Depends(require(P.VERIFICATION_REVIEW)), db: Session = Depends(get_db)) -> dict:
    stmt = select(VerificationRequest, Customer.display_name, Customer.display_name_ar, User.display_name)\
        .join(Customer, Customer.id == VerificationRequest.customer_id).outerjoin(User, User.id == VerificationRequest.recipient_id)
    if not p.has(P.CASES_READ_ALL):
        stmt = stmt.where(VerificationRequest.requested_by == p.user_id)
    if status:
        stmt = stmt.where(VerificationRequest.status == status)

    def m(r):
        d = to_dict(r[0])
        d.update(customer_name=r[1], customer_name_ar=r[2], recipient_name=r[3], overdue=r[0].status == "open" and r[0].due_at < datetime.now(UTC))
        return d

    return paginate(db, stmt, page, {"due": VerificationRequest.due_at, "created": VerificationRequest.created_at}, "due", m)


def _load_vr(db: Session, vrid: uuid.UUID) -> VerificationRequest:
    vr = db.get(VerificationRequest, vrid)
    if vr is None:
        raise not_found("verification request")
    return vr


@router.get("/verification-requests/{vrid}")
def request_detail(vrid: uuid.UUID, p: Principal = Depends(require(P.VERIFICATION_REVIEW)), db: Session = Depends(get_db)) -> dict:
    vr = _load_vr(db, vrid)
    vsvc.assert_can_review(db, p, vr)
    if vr.case_id is None and vr.requested_by != p.user_id and not p.has(P.CASES_READ_ALL):
        raise not_found("verification request")
    responses = []
    for r in db.scalars(select(VerificationResponse).where(VerificationResponse.request_id == vr.id)
                        .order_by(VerificationResponse.created_at)):
        d = to_dict(r)
        d["documents"] = [to_dict(x) for x in db.scalars(select(Document).where(Document.id.in_([uuid.UUID(i) for i in r.document_ids])))] if r.document_ids else []
        responses.append(d)
    cust = db.get(Customer, vr.customer_id)
    return {"request": to_dict(vr), "responses": responses,
            "customer": to_dict(cust, only={"id", "external_id", "display_name", "display_name_ar", "branch_code"})}


class ReviewBody(BaseModel):
    decision: str = Field(pattern="^(accept|reject)$")
    reason: str = Field(min_length=5, max_length=4000)


@router.post("/verification-responses/{rid}/review")
def review(rid: uuid.UUID, body: ReviewBody, p: Principal = Depends(require(P.VERIFICATION_REVIEW)), db: Session = Depends(get_db)) -> dict:
    resp = db.get(VerificationResponse, rid)
    if resp is None:
        raise not_found("verification response")
    vr = _load_vr(db, resp.request_id)
    vsvc.assert_can_review(db, p, vr)
    return vsvc.review_response(db, p, resp, decision=body.decision, reason=body.reason)


# --------------------------------------------------------------------------- branch inbox


@router.get("/branch/inbox")
def branch_inbox(status: str = Query("open", pattern="^(open|submitted|accepted|all)$"),
                 p: Principal = Depends(require(P.VERIFICATION_RESPOND)), db: Session = Depends(get_db)) -> list[dict]:
    stmt = select(VerificationRequest, Customer).join(Customer, Customer.id == VerificationRequest.customer_id)\
        .where(VerificationRequest.recipient_id == p.user_id)
    if status != "all":
        stmt = stmt.where(VerificationRequest.status == status)
    return [vsvc.branch_view(vr, c) for vr, c in db.execute(stmt.order_by(VerificationRequest.due_at).limit(200)).all()]


@router.get("/branch/requests/{vrid}")
def branch_request(vrid: uuid.UUID, p: Principal = Depends(require(P.VERIFICATION_RESPOND)), db: Session = Depends(get_db)) -> dict:
    vr = _load_vr(db, vrid)
    if vr.recipient_id != p.user_id:
        audit_denied(p, "verification.view", "verification_request", vrid, "not the assigned recipient")
        raise not_found("verification request")
    out = vsvc.branch_view(vr, db.get(Customer, vr.customer_id))
    out["previous_responses"] = [
        {"id": str(r.id), "review_status": r.review_status, "review_reason": r.review_reason, "created_at": r.created_at.isoformat()}
        for r in db.scalars(select(VerificationResponse).where(VerificationResponse.request_id == vr.id))]
    return out


class BranchResponse(BaseModel):
    field_values: dict[str, str | None] = Field(default_factory=dict)
    unavailable: dict[str, str] = Field(default_factory=dict)
    explanation: str | None = Field(None, max_length=2000)
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)


@router.post("/branch/requests/{vrid}/respond", status_code=201)
def branch_respond(vrid: uuid.UUID, body: BranchResponse, request: Request, key: str | None = Depends(idempotency_key),
                   p: Principal = Depends(require(P.VERIFICATION_RESPOND)), db: Session = Depends(get_db)) -> dict:
    payload = body.model_dump(mode="json")
    prev = idem_lookup(db, p, request, key, payload)
    if prev:
        return prev.response
    vr = _load_vr(db, vrid)
    resp = vsvc.submit_response(db, p, vr, field_values=body.field_values, unavailable=body.unavailable,
                                explanation=body.explanation, document_ids=body.document_ids)
    out = {"id": str(resp.id), "status": "submitted"}
    idem_store(db, p, request, key, payload, 201, out)
    return out


# --------------------------------------------------------------------------- documents


@router.post("/documents", status_code=201)
async def upload(file: UploadFile = File(...), purpose: str = Form("evidence", pattern="^(evidence|verification|case)$"),
                 case_id: uuid.UUID | None = Form(None), verification_request_id: uuid.UUID | None = Form(None),
                 p: Principal = Depends(require(P.DOCUMENTS_UPLOAD)), db: Session = Depends(get_db)) -> dict:
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    scope: dict = {}
    if case_id:
        case_svc.get_case_for(db, p, case_id)
        scope["case_id"] = str(case_id)
    if verification_request_id:
        vr = _load_vr(db, verification_request_id)
        if vr.recipient_id != p.user_id and vr.requested_by != p.user_id:
            raise not_found("verification request")
        scope["verification_request_id"] = str(verification_request_id)
    if not scope:
        raise invalid("scope_required", "Attach the document to a case or verification request")
    try:
        meta = storage.store(p.tenant_id, file.filename or "upload", data)
    except storage.UploadRejected as exc:
        audit(db, p, "document.upload", "document", None, outcome="denied", reason=exc.code,
              changes={"filename": storage.sanitize_filename(file.filename or "")})
        db.commit()
        raise ApiError(422, exc.code, str(exc))
    doc = Document(tenant_id=p.tenant_id, object_key=meta["object_key"], filename=meta["filename"],
                   content_type=meta["content_type"], size_bytes=meta["size_bytes"], checksum=meta["checksum"],
                   source=purpose, classification="confidential", access_scope=scope, uploaded_by=p.user_id,
                   scan_status=meta["scan_status"], is_synthetic=p.tenant_is_synthetic)
    db.add(doc)
    db.flush()
    audit(db, p, "document.upload", "document", doc.id, changes={"checksum": meta["checksum"], "size": meta["size_bytes"], **scope})
    return to_dict(doc)


def _can_access_document(db: Session, p: Principal, doc: Document) -> bool:
    if doc.uploaded_by == p.user_id:
        return True
    scope = doc.access_scope or {}
    if scope.get("case_id"):
        case = db.get(case_svc.Case, uuid.UUID(scope["case_id"]))
        if case and case_svc.can_view(db, p, case):
            return True
    if scope.get("verification_request_id"):
        vr = db.get(VerificationRequest, uuid.UUID(scope["verification_request_id"]))
        if vr and (vr.recipient_id == p.user_id or vr.requested_by == p.user_id):
            return True
        if vr and vr.case_id and p.has(P.VERIFICATION_REVIEW):
            case = db.get(case_svc.Case, vr.case_id)
            if case and case_svc.can_view(db, p, case):
                return True
        if vr and vr.case_id is None and p.has(P.VERIFICATION_REVIEW):
            return True
    # Source documents (trade, KYC) are evidence for investigators with customer access.
    if not scope and p.has(P.CUSTOMERS_READ):
        return True
    return False


@router.get("/documents/{did}")
def document_meta(did: uuid.UUID, p: Principal = Depends(require_any(P.CUSTOMERS_READ, P.VERIFICATION_RESPOND, P.VERIFICATION_REVIEW)),
                  db: Session = Depends(get_db)) -> dict:
    doc = db.get(Document, did)
    if doc is None or not _can_access_document(db, p, doc):
        raise not_found("document")
    return to_dict(doc)


@router.get("/documents/{did}/content")
def download(did: uuid.UUID, p: Principal = Depends(require_any(P.CUSTOMERS_READ, P.VERIFICATION_RESPOND, P.VERIFICATION_REVIEW)),
             db: Session = Depends(get_db)) -> Response:
    doc = db.get(Document, did)
    if doc is None or not _can_access_document(db, p, doc):
        if doc is not None:
            audit_denied(p, "document.download", "document", did, "out of scope")
        raise not_found("document")
    if doc.object_key.startswith("synthetic/"):
        raise ApiError(404, "no_content", "Synthetic document: metadata only, no file content exists")
    try:
        data = storage.read(p.tenant_id, doc.object_key)
    except (OSError, PermissionError):
        raise ApiError(410, "content_unavailable", "Stored content is missing or failed integrity verification")
    audit(db, p, "document.download", "document", did)
    return Response(content=data, media_type=doc.content_type, headers={
        "Content-Disposition": f"attachment; filename=\"document\"; filename*=UTF-8''{quote(doc.filename)}", "X-Content-Type-Options": "nosniff"})

