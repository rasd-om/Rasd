"""Internal reports and STR drafts (spec sections 8 and 16).

Drafts are generated from stored records with a deterministic template (no external LLM).
Every statement cites stored evidence ids, and content separates FACTS, INDICATORS (hypotheses
for human assessment), COUNTER-EVIDENCE and MISSING EVIDENCE. Reports are edited as new versions,
approved by a different person, and exported with a reason. Nothing is ever submitted externally.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from rasd.api.common import Principal, audit, audit_denied, conflict, forbidden, invalid, require_reason
from rasd.models import (
    AgentResult,
    Approval,
    Case,
    Customer,
    CustomerProfile,
    Evidence,
    ExportRecord,
    Report,
    ReportVersion,
    RiskAssessment,
)
from rasd.security.rbac import P
from rasd.services.refs import next_ref

KINDS = {"str_draft", "internal_summary"}


def build_content(db: Session, case: Case) -> tuple[dict, list[str]]:
    customer = db.get(Customer, case.customer_id)
    profile = db.scalar(select(CustomerProfile).where(CustomerProfile.customer_id == customer.id,
                                                      CustomerProfile.version == customer.current_profile_version))
    assessment = db.get(RiskAssessment, case.latest_assessment_id) if case.latest_assessment_id else None
    results = list(db.scalars(select(AgentResult).where(AgentResult.run_id == assessment.run_id))) if assessment else []
    facts, indicators, counter, missing = [], [], [], []
    refs: set[str] = set()
    facts.append({"key": "report.fact.customer", "params": {
        "external_id": customer.external_id, "type": customer.entity_type, "onboarded": customer.onboarding_at.date().isoformat(),
        "profile_version": customer.current_profile_version,
        "profile_verification": profile.verification_status if profile else "missing"}})
    if profile and profile.expected_monthly_volume is not None:
        facts.append({"key": "report.fact.declared_volume", "params": {"amount": str(profile.expected_monthly_volume)}})
    for r in results:
        for s in r.signals:
            entry = {"code": s["code"], "agent": r.agent, "params": s.get("params", {}), "evidence_ids": s.get("evidence_ids", []),
                     "verification_state": s.get("verification_state")}
            refs.update(entry["evidence_ids"])
            if s["direction"] == "opposing":
                counter.append(entry)
            elif s["kind"] == "risk":
                indicators.append(entry)
            elif s["kind"] in ("quality", "info"):
                missing.append(entry)
        for m in r.missing_fields:
            missing.append({"code": "missing_field", "agent": r.agent, "params": {"field": m}, "evidence_ids": []})
    for eid in list(refs):
        ev = db.get(Evidence, uuid.UUID(eid))
        if ev and ev.kind in ("monthly_activity", "trade_record", "digital_asset_event", "transaction"):
            facts.append({"key": ev.summary.get("key"), "params": ev.summary.get("params", {}), "evidence_ids": [eid],
                          "source": f"{ev.source_table}:{ev.source_record_id}"})
    content = {
        "kind_notice": "DRAFT - for internal review only. Not submitted to any authority. Indicators are hypotheses "
                       "requiring human assessment and are not findings of wrongdoing.",
        "case": {"reference": case.reference, "status": case.status, "priority": case.priority},
        "assessment": {"id": str(assessment.id) if assessment else None,
                       "route": assessment.route if assessment else None,
                       "risk_indicator_score": assessment.risk_indicator_score if assessment else None,
                       "evidence_sufficiency": assessment.evidence_sufficiency if assessment else None,
                       "policy_version": assessment.policy_version if assessment else None},
        "facts": facts, "indicators": indicators, "counter_evidence": counter, "missing_evidence": missing,
        "analyst_narrative": "",
        "generated_at": datetime.now(UTC).isoformat(),
    }
    return content, sorted(refs)


def create_draft(db: Session, p: Principal, case: Case, kind: str) -> Report:
    if kind not in KINDS:
        raise invalid("invalid_kind", "Unknown report kind", {"allowed": sorted(KINDS)})
    if case.owner_id != p.user_id and not p.has(P.CASES_ASSIGN):
        audit_denied(p, "report.create", "case", case.id, "not case owner")
        raise forbidden("not_case_owner", "Only the case owner can draft a report")
    content, refs = build_content(db, case)
    rep = Report(tenant_id=p.tenant_id, case_id=case.id, reference=next_ref(db, "RPT"), kind=kind, status="draft",
                 current_version=1, author_id=p.user_id)
    db.add(rep)
    db.flush()
    db.add(ReportVersion(tenant_id=p.tenant_id, report_id=rep.id, version=1, content=content, evidence_refs=refs,
                         author_id=p.user_id, generated_by="template", change_note="Generated from stored case evidence"))
    audit(db, p, "report.create", "report", rep.id, changes={"case": case.reference, "kind": kind, "evidence_refs": len(refs)})
    return rep


def edit(db: Session, p: Principal, rep: Report, narrative: str, note: str | None, expected_version: int | None) -> ReportVersion:
    if rep.status not in ("draft", "rejected"):
        raise conflict("invalid_state", "Only drafts can be edited")
    if expected_version is not None and expected_version != rep.current_version:
        raise conflict("version_conflict", "The report changed; reload and retry", {"current_version": rep.current_version})
    cur = db.scalar(select(ReportVersion).where(ReportVersion.report_id == rep.id, ReportVersion.version == rep.current_version))
    if len(narrative) > 20000:
        raise invalid("too_long", "Narrative too long")
    content = {**cur.content, "analyst_narrative": narrative}
    v = ReportVersion(tenant_id=rep.tenant_id, report_id=rep.id, version=rep.current_version + 1, content=content,
                      evidence_refs=cur.evidence_refs, author_id=p.user_id, generated_by="analyst",
                      change_note=(note or "")[:500] or None)
    db.add(v)
    rep.current_version += 1
    rep.status = "draft"
    db.flush()
    audit(db, p, "report.edit", "report", rep.id, changes={"version": v.version})
    return v


def submit(db: Session, p: Principal, rep: Report) -> None:
    if rep.status not in ("draft", "rejected"):
        raise conflict("invalid_state", "Report is not a draft")
    rep.status = "pending_approval"
    audit(db, p, "report.submit", "report", rep.id, changes={"version": rep.current_version})


def decide(db: Session, p: Principal, rep: Report, decision: str, reason: str) -> None:
    if rep.status != "pending_approval":
        raise conflict("invalid_state", "Report is not awaiting approval")
    authors = set(db.scalars(select(ReportVersion.author_id).where(ReportVersion.report_id == rep.id)))
    if p.user_id in authors or p.user_id == rep.author_id:
        audit_denied(p, "report.approve", "report", rep.id, "self-approval")
        raise forbidden("self_approval", "Authors cannot approve their own report")
    r = require_reason(reason)
    if decision not in ("approved", "rejected"):
        raise invalid("invalid_decision", "Decision must be approved or rejected")
    db.add(Approval(tenant_id=p.tenant_id, resource_type="report", resource_id=rep.id, resource_version=rep.current_version,
                    approver_id=p.user_id, decision=decision, reason=r))
    rep.status = decision
    if decision == "approved":
        rep.approver_id = p.user_id
        rep.approved_at = datetime.now(UTC)
    audit(db, p, f"report.{decision}", "report", rep.id, reason=r, changes={"version": rep.current_version})


def export(db: Session, p: Principal, rep: Report, fmt: str, reason: str) -> tuple[bytes, str, str]:
    if rep.status != "approved":
        audit_denied(p, "report.export", "report", rep.id, "report not approved")
        raise conflict("not_approved", "Only approved reports can be exported")
    r = require_reason(reason)
    v = db.scalar(select(ReportVersion).where(ReportVersion.report_id == rep.id, ReportVersion.version == rep.current_version))
    doc = {"reference": rep.reference, "kind": rep.kind, "version": v.version, "approved_at": rep.approved_at.isoformat(),
           "evidence_refs": v.evidence_refs, "content": v.content, "submitted_externally": False}
    if fmt == "json":
        data = json.dumps(doc, ensure_ascii=False, indent=2, default=str).encode()
        ctype, ext = "application/json", "json"
    elif fmt == "md":
        c = v.content
        lines = [f"# {rep.reference} ({rep.kind})", "", f"> {c['kind_notice']}", "",
                 f"Case {c['case']['reference']} - priority {c['case']['priority']}", "", "## Facts"]
        lines += [f"- {f['key']}: {json.dumps(f.get('params', {}), ensure_ascii=False)} [evidence: {', '.join(f.get('evidence_ids', [])) or 'profile'}]" for f in c["facts"]]
        lines += ["", "## Indicators (hypotheses for human assessment)"]
        lines += [f"- {i['code']} ({i['agent']}) [evidence: {', '.join(i['evidence_ids'])}]" for i in c["indicators"]] or ["- none"]
        lines += ["", "## Counter-evidence"] + ([f"- {i['code']} [evidence: {', '.join(i['evidence_ids'])}]" for i in c["counter_evidence"]] or ["- none"])
        lines += ["", "## Missing evidence"] + ([f"- {i['code']}: {json.dumps(i.get('params', {}), ensure_ascii=False)}" for i in c["missing_evidence"]] or ["- none"])
        lines += ["", "## Analyst narrative", c.get("analyst_narrative") or "_(empty)_", ""]
        data = "\n".join(lines).encode()
        ctype, ext = "text/markdown; charset=utf-8", "md"
    else:
        raise invalid("invalid_format", "Format must be json or md")
    checksum = hashlib.sha256(data).hexdigest()
    db.add(ExportRecord(tenant_id=p.tenant_id, resource_type="report", resource_id=str(rep.id), actor_id=p.user_id,
                        reason=r, export_format=fmt, checksum=checksum))
    audit(db, p, "report.export", "report", rep.id, reason=r, changes={"format": fmt, "checksum": checksum})
    return data, ctype, f"{rep.reference}-v{v.version}.{ext}"
