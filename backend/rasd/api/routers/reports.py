"""Report drafts (internal summaries and STR drafts): create, edit, submit, approve, export.
Nothing is ever submitted to an authority by the system."""

from __future__ import annotations

import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from rasd.api.common import PageParams, Principal, get_db, not_found, paginate, require, require_any
from rasd.api.serialize import to_dict
from rasd.models import Case, Report, ReportVersion, User
from rasd.security.rbac import P
from rasd.services import cases as case_svc
from rasd.services import reports as rsvc

router = APIRouter(tags=["reports"])


def _report_for(db: Session, p: Principal, rid: uuid.UUID) -> Report:
    rep = db.get(Report, rid)
    if rep is None:
        raise not_found("report")
    case_svc.get_case_for(db, p, rep.case_id)  # visibility follows the case (404 when not visible)
    return rep


@router.get("/reports")
def list_reports(page: PageParams = Depends(), status: str | None = Query(None, max_length=30),
                 p: Principal = Depends(require_any(P.REPORTS_DRAFT, P.REPORTS_APPROVE)), db: Session = Depends(get_db)) -> dict:
    stmt = select(Report, Case.reference, User.display_name).join(Case, Case.id == Report.case_id)\
        .outerjoin(User, User.id == Report.author_id)
    if not p.has(P.CASES_READ_ALL):
        stmt = stmt.where(Case.owner_id == p.user_id)
    if status:
        stmt = stmt.where(Report.status == status)

    def m(r):
        d = to_dict(r[0])
        d.update(case_reference=r[1], author_name=r[2])
        return d

    return paginate(db, stmt, page, {"created": Report.created_at, "updated": Report.updated_at}, "-updated", m)


class ReportCreate(BaseModel):
    case_id: uuid.UUID
    kind: str = Field(pattern="^(str_draft|internal_summary)$")


@router.post("/reports", status_code=201)
def create_report(body: ReportCreate, p: Principal = Depends(require(P.REPORTS_DRAFT)), db: Session = Depends(get_db)) -> dict:
    case = case_svc.get_case_for(db, p, body.case_id)
    rep = rsvc.create_draft(db, p, case, body.kind)
    return to_dict(rep)


@router.get("/reports/{rid}")
def report_detail(rid: uuid.UUID, version: int | None = Query(None, ge=1),
                  p: Principal = Depends(require_any(P.REPORTS_DRAFT, P.REPORTS_APPROVE)), db: Session = Depends(get_db)) -> dict:
    rep = _report_for(db, p, rid)
    versions = db.scalars(select(ReportVersion).where(ReportVersion.report_id == rep.id).order_by(ReportVersion.version)).all()
    cur = next((v for v in versions if v.version == (version or rep.current_version)), None)
    if cur is None:
        raise not_found("report version")
    return {"report": to_dict(rep), "version": to_dict(cur),
            "versions": [to_dict(v, only={"id", "version", "author_id", "generated_by", "change_note", "created_at"}) for v in versions]}


class ReportEdit(BaseModel):
    narrative: str = Field(max_length=20000)
    note: str | None = Field(None, max_length=500)
    expected_version: int = Field(ge=1)


@router.put("/reports/{rid}/narrative")
def edit_report(rid: uuid.UUID, body: ReportEdit, p: Principal = Depends(require(P.REPORTS_DRAFT)), db: Session = Depends(get_db)) -> dict:
    rep = _report_for(db, p, rid)
    v = rsvc.edit(db, p, rep, body.narrative, body.note, body.expected_version)
    return {"version": v.version}


@router.post("/reports/{rid}/submit")
def submit_report(rid: uuid.UUID, p: Principal = Depends(require(P.REPORTS_DRAFT)), db: Session = Depends(get_db)) -> dict:
    rep = _report_for(db, p, rid)
    rsvc.submit(db, p, rep)
    return {"status": rep.status}


class ReportDecision(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    reason: str = Field(min_length=5, max_length=4000)


@router.post("/reports/{rid}/decision")
def decide_report(rid: uuid.UUID, body: ReportDecision, p: Principal = Depends(require(P.REPORTS_APPROVE)),
                  db: Session = Depends(get_db)) -> dict:
    rep = _report_for(db, p, rid)
    rsvc.decide(db, p, rep, body.decision, body.reason)
    return {"status": rep.status}


class ExportBody(BaseModel):
    format: str = Field(pattern="^(json|md)$")
    reason: str = Field(min_length=5, max_length=1000)


@router.post("/reports/{rid}/export")
def export_report(rid: uuid.UUID, body: ExportBody, p: Principal = Depends(require(P.REPORTS_EXPORT)),
                  db: Session = Depends(get_db)) -> Response:
    rep = _report_for(db, p, rid)
    data, ctype, filename = rsvc.export(db, p, rep, body.format, body.reason)
    return Response(content=data, media_type=ctype,
                    headers={"Content-Disposition": f"attachment; filename=\"report\"; filename*=UTF-8''{quote(filename)}"})
