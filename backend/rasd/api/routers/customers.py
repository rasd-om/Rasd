"""Customers: search, profile 360, versions, PII reveal, relationship graph, behaviour, trade, assets,
identity candidates, context verification and baseline approval."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session

from rasd.api.common import (
    PageParams,
    Principal,
    audit,
    audit_denied,
    conflict,
    forbidden,
    get_db,
    invalid,
    not_found,
    paginate,
    require,
    require_reason,
    utcnow,
)
from rasd.api.serialize import to_dict
from rasd.models import (
    Account,
    AgentResult,
    Alert,
    BehaviorSnapshot,
    Case,
    ContextEvent,
    Counterparty,
    Customer,
    CustomerProfile,
    DataQualityIssue,
    DigitalAssetEvent,
    Entity,
    EntityLink,
    Evidence,
    IdentityCandidate,
    RiskAssessment,
    Source,
    TradePayment,
    TradeRecord,
    Transaction,
)
from rasd.security.crypto import decrypt_field, mask_identifier
from rasd.security.rbac import P
from rasd.services import cases as case_svc
from rasd.services.jobs import enqueue

router = APIRouter(tags=["customers"])


def _customer(db: Session, cid: uuid.UUID) -> Customer:
    c = db.get(Customer, cid)
    if c is None:
        raise not_found("customer")
    return c


def _current_profile(db: Session, cid: uuid.UUID) -> CustomerProfile | None:
    return db.scalar(select(CustomerProfile).where(CustomerProfile.customer_id == cid, CustomerProfile.effective_to.is_(None))
                     .order_by(CustomerProfile.version.desc()).limit(1))


def profile_dict(pr: CustomerProfile | None) -> dict | None:
    if pr is None:
        return None
    d = to_dict(pr)
    d["registration_number_masked"] = mask_identifier(decrypt_field(pr.registration_number_enc)) if pr.registration_number_enc else None
    return d


CUSTOMER_LIST_FIELDS = {"id", "external_id", "entity_type", "display_name", "display_name_ar", "branch_code", "segment",
                        "status", "quality_score", "review_status", "latest_priority", "last_analyzed_at"}


@router.get("/customers")
def list_customers(
    page: PageParams = Depends(),
    q: str | None = Query(None, max_length=100),
    priority: str | None = Query(None, max_length=30),
    route: str | None = Query(None, max_length=30),
    review_status: str | None = Query(None, max_length=30),
    branch: str | None = Query(None, max_length=20),
    entity_type: str | None = Query(None, pattern="^(individual|business)$"),
    p: Principal = Depends(require(P.CUSTOMERS_READ)),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(Customer, RiskAssessment.route, RiskAssessment.risk_indicator_score).outerjoin(
        RiskAssessment, RiskAssessment.id == Customer.latest_assessment_id)
    if q:
        term = q.strip()
        stmt = stmt.where(or_(Customer.external_id == term, func.lower(Customer.display_name).contains(term.lower()),
                              Customer.display_name_ar.contains(term)))
    if priority:
        stmt = stmt.where(Customer.latest_priority == priority)
    if route:
        stmt = stmt.where(RiskAssessment.route == route)
    if review_status:
        stmt = stmt.where(Customer.review_status == review_status)
    if branch:
        stmt = stmt.where(Customer.branch_code == branch)
    if entity_type:
        stmt = stmt.where(Customer.entity_type == entity_type)
    sortable = {"name": Customer.display_name, "score": RiskAssessment.risk_indicator_score,
                "quality": Customer.quality_score, "analyzed": Customer.last_analyzed_at, "external_id": Customer.external_id}

    def m(r):
        d = to_dict(r[0], only=CUSTOMER_LIST_FIELDS)
        d["route"] = r[1]
        d["risk_indicator_score"] = float(r[2]) if r[2] is not None else None
        return d

    return paginate(db, stmt, page, sortable, "-score", m)


@router.get("/customers/{cid}")
def customer_detail(cid: uuid.UUID, p: Principal = Depends(require(P.CUSTOMERS_READ)), db: Session = Depends(get_db)) -> dict:
    c = _customer(db, cid)
    pr = _current_profile(db, cid)
    ra = db.get(RiskAssessment, c.latest_assessment_id) if c.latest_assessment_id else None
    agents = []
    if ra is not None:
        agents = [to_dict(a) for a in db.scalars(select(AgentResult).where(AgentResult.run_id == ra.run_id)
                                                 .order_by(AgentResult.agent)).all()]
    accounts = [to_dict(a) for a in db.scalars(select(Account).where(Account.customer_id == cid)).all()]
    alerts = [to_dict(a) for a in db.scalars(select(Alert).where(Alert.customer_id == cid)
                                             .order_by(Alert.created_at.desc()).limit(50)).all()]
    case_rows = db.scalars(select(Case).where(Case.customer_id == cid).order_by(Case.opened_at.desc()).limit(20)).all()
    cases = [to_dict(x, only={"id", "reference", "status", "priority", "opened_at", "sla_due_at", "outcome"})
             for x in case_rows if case_svc.can_view(db, p, x)]
    dq = [to_dict(x) for x in db.scalars(select(DataQualityIssue).where(DataQualityIssue.customer_id == cid,
                                                                         DataQualityIssue.status != "resolved")).all()]
    ctx = [to_dict(x) for x in db.scalars(select(ContextEvent).where(ContextEvent.customer_id == cid)
                                          .order_by(ContextEvent.occurred_at.desc())).all()]
    cands = [to_dict(x) for x in db.scalars(select(IdentityCandidate).where(
        or_(IdentityCandidate.customer_a_id == cid, IdentityCandidate.customer_b_id == cid))).all()]
    audit(db, p, "customer.view", "customer", cid)
    return {
        "customer": to_dict(c), "profile": profile_dict(pr), "assessment": to_dict(ra), "agent_results": agents,
        "accounts": accounts, "alerts": alerts, "cases": cases, "quality_issues": dq, "context_events": ctx,
        "identity_candidates": cands,
    }


@router.get("/customers/{cid}/profile-versions")
def profile_versions(cid: uuid.UUID, p: Principal = Depends(require(P.CUSTOMERS_READ)), db: Session = Depends(get_db)) -> list[dict]:
    _customer(db, cid)
    rows = db.scalars(select(CustomerProfile).where(CustomerProfile.customer_id == cid)
                      .order_by(CustomerProfile.version.desc())).all()
    return [profile_dict(r) for r in rows]


class RevealBody(BaseModel):
    field: str = Field(pattern="^registration_number$")
    reason: str = Field(min_length=5, max_length=1000)


@router.post("/customers/{cid}/reveal")
def reveal(cid: uuid.UUID, body: RevealBody, p: Principal = Depends(require(P.PII_REVEAL)), db: Session = Depends(get_db)) -> dict:
    pr = _current_profile(db, cid)
    if pr is None or not pr.registration_number_enc:
        raise not_found("value")
    audit(db, p, "pii.reveal", "customer", cid, reason=require_reason(body.reason), changes={"field": body.field})
    return {"field": body.field, "value": decrypt_field(pr.registration_number_enc)}


@router.get("/customers/{cid}/assessments")
def assessments(cid: uuid.UUID, page: PageParams = Depends(), p: Principal = Depends(require(P.CUSTOMERS_READ)),
                db: Session = Depends(get_db)) -> dict:
    stmt = select(RiskAssessment).where(RiskAssessment.customer_id == cid)
    return paginate(db, stmt, page, {"created": RiskAssessment.created_at}, "-created", lambda r: to_dict(r[0]))


@router.get("/customers/{cid}/transactions")
def transactions(cid: uuid.UUID, page: PageParams = Depends(), direction: str | None = Query(None, pattern="^(credit|debit)$"),
                 p: Principal = Depends(require(P.BEHAVIOR_READ)), db: Session = Depends(get_db)) -> dict:
    stmt = select(Transaction, Counterparty.display_name).outerjoin(Counterparty, Counterparty.id == Transaction.counterparty_id)\
        .where(Transaction.customer_id == cid)
    if direction:
        stmt = stmt.where(Transaction.direction == direction)

    def m(r):
        d = to_dict(r[0])
        d["counterparty_name"] = r[1]
        return d

    return paginate(db, stmt, page, {"booked": Transaction.booked_at, "amount": Transaction.amount_base}, "-booked", m)


@router.get("/customers/{cid}/behavior")
def behavior(cid: uuid.UUID, p: Principal = Depends(require(P.BEHAVIOR_READ)), db: Session = Depends(get_db)) -> dict:
    c = _customer(db, cid)
    rows = db.execute(text(
        "SELECT date_trunc('month', booked_at AT TIME ZONE 'UTC')::date AS m, direction, count(*) AS n, sum(amount_base) AS total "
        "FROM transactions t WHERE t.customer_id = :c AND t.reversal_of IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM transactions r WHERE r.reversal_of = t.id) "
        "GROUP BY 1, 2 ORDER BY 1"), {"c": cid}).mappings().all()
    months: dict[str, dict] = {}
    for r in rows:
        k = r["m"].isoformat()
        months.setdefault(k, {"month": k, "credits": 0.0, "debits": 0.0, "credit_count": 0, "debit_count": 0})
        if r["direction"] == "credit":
            months[k]["credits"] = float(r["total"] or 0)
            months[k]["credit_count"] = r["n"]
        else:
            months[k]["debits"] = float(r["total"] or 0)
            months[k]["debit_count"] = r["n"]
    snaps = [to_dict(s) for s in db.scalars(select(BehaviorSnapshot).where(BehaviorSnapshot.customer_id == cid)
                                            .order_by(BehaviorSnapshot.baseline_version.desc())).all()]
    ctx = [to_dict(x) for x in db.scalars(select(ContextEvent).where(ContextEvent.customer_id == cid)).all()]
    ra = db.get(RiskAssessment, c.latest_assessment_id) if c.latest_assessment_id else None
    beh = None
    if ra is not None:
        ar = db.scalar(select(AgentResult).where(AgentResult.run_id == ra.run_id, AgentResult.agent == "behavior"))
        beh = to_dict(ar)
    pr = _current_profile(db, cid)
    return {"months": sorted(months.values(), key=lambda x: x["month"]), "snapshots": snaps, "context_events": ctx,
            "agent_result": beh, "declared_monthly_volume": float(pr.expected_monthly_volume) if pr and pr.expected_monthly_volume else None}


@router.get("/customers/{cid}/graph")
def graph(cid: uuid.UUID, p: Principal = Depends(require(P.GRAPH_READ)), db: Session = Depends(get_db)) -> dict:
    c = _customer(db, cid)
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    root = f"e:{c.entity_id}"
    nodes[root] = {"id": root, "kind": "customer", "label": c.display_name, "label_ar": c.display_name_ar, "customer_id": str(c.id)}
    links = db.scalars(select(EntityLink).where(or_(EntityLink.src_entity_id == c.entity_id,
                                                    EntityLink.dst_entity_id == c.entity_id)).limit(200)).all()
    ent_ids = {lk.src_entity_id for lk in links} | {lk.dst_entity_id for lk in links}
    ents = {e.id: e for e in db.scalars(select(Entity).where(Entity.id.in_(ent_ids))).all()} if ent_ids else {}
    for lk in links:
        for eid in (lk.src_entity_id, lk.dst_entity_id):
            k = f"e:{eid}"
            if k not in nodes and eid in ents:
                nodes[k] = {"id": k, "kind": ents[eid].entity_type, "label": ents[eid].canonical_name,
                            "label_ar": ents[eid].canonical_name_ar, "verification_status": ents[eid].verification_status}
        edges.append({"source": f"e:{lk.src_entity_id}", "target": f"e:{lk.dst_entity_id}", "kind": lk.link_type,
                      "ownership_pct": float(lk.ownership_pct) if lk.ownership_pct is not None else None,
                      "verification_status": lk.verification_status, "evidence_id": str(lk.evidence_id) if lk.evidence_id else None,
                      "confidence": lk.confidence})  # a label such as "high", not a number
    cps = db.execute(
        select(Counterparty.id, Counterparty.display_name, Counterparty.cp_type, Counterparty.verified_status,
               Transaction.direction, func.count(), func.sum(Transaction.amount_base))
        .join(Transaction, Transaction.counterparty_id == Counterparty.id)
        .where(Transaction.customer_id == cid).group_by(Counterparty.id, Transaction.direction)
        .order_by(func.sum(Transaction.amount_base).desc()).limit(40)).all()
    for cp_id, name, typ, ver, direction, n, total in cps:
        k = f"c:{cp_id}"
        nodes.setdefault(k, {"id": k, "kind": "counterparty", "label": name, "cp_type": typ, "verification_status": ver})
        edges.append({"source": root if direction == "debit" else k, "target": k if direction == "debit" else root,
                      "kind": "payment", "count": n, "total_base": float(total or 0)})
    trades = db.execute(select(TradeRecord.counterparty_id, Counterparty.display_name, func.count(), func.sum(TradeRecord.declared_amount_base))
                        .join(Counterparty, Counterparty.id == TradeRecord.counterparty_id)
                        .where(TradeRecord.customer_id == cid).group_by(TradeRecord.counterparty_id, Counterparty.display_name)).all()
    for cp_id, name, n, total in trades:
        k = f"c:{cp_id}"
        nodes.setdefault(k, {"id": k, "kind": "counterparty", "label": name})
        edges.append({"source": root, "target": k, "kind": "trade", "count": n, "total_base": float(total or 0)})
    cands = db.scalars(select(IdentityCandidate).where(or_(IdentityCandidate.customer_a_id == cid,
                                                           IdentityCandidate.customer_b_id == cid))).all()
    for ic in cands:
        other = ic.customer_b_id if ic.customer_a_id == cid else ic.customer_a_id
        if other is None:
            continue
        oc = db.get(Customer, other)
        k = f"e:{oc.entity_id}"
        nodes.setdefault(k, {"id": k, "kind": "customer", "label": oc.display_name, "label_ar": oc.display_name_ar,
                             "customer_id": str(oc.id)})
        edges.append({"source": root, "target": k, "kind": f"identity_{ic.match_kind}", "score": float(ic.score or 0),
                      "status": ic.status})
    truncated = len(links) >= 200
    return {"nodes": list(nodes.values()), "edges": edges, "truncated": truncated}


@router.get("/customers/{cid}/trade")
def customer_trade(cid: uuid.UUID, p: Principal = Depends(require(P.TRADE_READ)), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(select(TradeRecord, Counterparty.display_name).outerjoin(Counterparty, Counterparty.id == TradeRecord.counterparty_id)
                      .where(TradeRecord.customer_id == cid).order_by(TradeRecord.invoice_date.desc()).limit(500)).all()
    ids = [r[0].id for r in rows]
    pays: dict[uuid.UUID, list] = {}
    if ids:
        for tp, tx in db.execute(select(TradePayment, Transaction).join(Transaction, Transaction.id == TradePayment.transaction_id)
                                 .where(TradePayment.trade_record_id.in_(ids))).all():
            pays.setdefault(tp.trade_record_id, []).append({"match_type": tp.match_type, "transaction": to_dict(tx)})
    out = []
    for tr, cpname in rows:
        d = to_dict(tr)
        d["counterparty_name"] = cpname
        d["payments"] = pays.get(tr.id, [])
        out.append(d)
    return out


@router.get("/customers/{cid}/assets")
def customer_assets(cid: uuid.UUID, p: Principal = Depends(require(P.ASSETS_READ)), db: Session = Depends(get_db)) -> list[dict]:
    return [to_dict(x) for x in db.scalars(select(DigitalAssetEvent).where(DigitalAssetEvent.customer_id == cid)
                                           .order_by(DigitalAssetEvent.occurred_at.desc()).limit(500)).all()]


@router.post("/customers/{cid}/analyze", status_code=202)
def analyze_customer(cid: uuid.UUID, p: Principal = Depends(require(P.ANALYSIS_RUN)), db: Session = Depends(get_db)) -> dict:
    _customer(db, cid)
    job_id = enqueue(db, p.tenant_id, "analysis.run", {"customer_ids": [str(cid)], "trigger": "manual"},
                     created_by=p.user_id, priority=50)
    audit(db, p, "analysis.requested", "customer", cid, changes={"job_id": str(job_id)})
    return {"job_id": str(job_id), "status": "queued"}


# --------------------------------------------------------------------------- evidence


@router.get("/evidence/{eid}")
def evidence(eid: uuid.UUID, p: Principal = Depends(require(P.CUSTOMERS_READ)), db: Session = Depends(get_db)) -> dict:
    ev = db.get(Evidence, eid)
    if ev is None:
        raise not_found("evidence")
    d = to_dict(ev)
    src = None
    if ev.data and ev.data.get("source_id"):
        s = db.get(Source, uuid.UUID(ev.data["source_id"]))
        src = to_dict(s, only={"code", "name", "kind", "is_synthetic", "authorized"}) if s else None
    d["source"] = src
    return d


@router.post("/evidence/batch")
def evidence_batch(ids: list[uuid.UUID], p: Principal = Depends(require(P.CUSTOMERS_READ)), db: Session = Depends(get_db)) -> list[dict]:
    if len(ids) > 200:
        raise invalid("too_many_ids", "At most 200 evidence ids per request")
    return [to_dict(e) for e in db.scalars(select(Evidence).where(Evidence.id.in_(ids))).all()]


# --------------------------------------------------------------------------- identity review


@router.get("/identity-candidates")
def identity_candidates(page: PageParams = Depends(), status: str | None = Query("open", max_length=20),
                        match_kind: str | None = Query(None, max_length=40),
                        p: Principal = Depends(require(P.IDENTITY_REVIEW)), db: Session = Depends(get_db)) -> dict:
    ca = Customer.__table__.alias("ca")
    cb = Customer.__table__.alias("cb")
    stmt = select(IdentityCandidate, ca.c.display_name, ca.c.display_name_ar, cb.c.display_name, cb.c.display_name_ar)\
        .outerjoin(ca, ca.c.id == IdentityCandidate.customer_a_id).outerjoin(cb, cb.c.id == IdentityCandidate.customer_b_id)
    if status and status != "all":
        stmt = stmt.where(IdentityCandidate.status == status)
    if match_kind:
        stmt = stmt.where(IdentityCandidate.match_kind == match_kind)

    def m(r):
        d = to_dict(r[0])
        d.update(customer_a_name=r[1], customer_a_name_ar=r[2], customer_b_name=r[3], customer_b_name_ar=r[4])
        return d

    return paginate(db, stmt, page, {"score": IdentityCandidate.score, "created": IdentityCandidate.created_at}, "-score", m)


class CandidateDecision(BaseModel):
    decision: str = Field(pattern="^(same_entity|different_entities|needs_verification|false_positive|confirmed_match)$")
    reason: str = Field(min_length=5, max_length=4000)


@router.post("/identity-candidates/{icid}/decide")
def decide_candidate(icid: uuid.UUID, body: CandidateDecision, p: Principal = Depends(require(P.IDENTITY_REVIEW)),
                     db: Session = Depends(get_db)) -> dict:
    ic = db.get(IdentityCandidate, icid)
    if ic is None:
        raise not_found("identity candidate")
    if ic.status != "open":
        raise conflict("already_decided", "This candidate was already decided")
    screening = ic.match_kind == "screening"
    if screening and body.decision not in ("false_positive", "confirmed_match", "needs_verification"):
        raise invalid("invalid_decision", "Screening candidates are decided as false_positive, confirmed_match or needs_verification")
    if not screening and body.decision in ("false_positive", "confirmed_match"):
        raise invalid("invalid_decision", "Use same_entity, different_entities or needs_verification")
    ic.status = body.decision
    ic.decided_by = p.user_id
    ic.decided_at = utcnow()
    ic.reason = body.reason
    # A human decision never merges records automatically: it is recorded and both customers are re-analysed.
    ids = [str(x) for x in (ic.customer_a_id, ic.customer_b_id) if x]
    job = enqueue(db, p.tenant_id, "analysis.run", {"customer_ids": ids, "trigger": "identity_decision"}, created_by=p.user_id)
    audit(db, p, "identity.decide", "identity_candidate", icid, reason=body.reason, changes={"decision": body.decision})
    return {"ok": True, "job_id": str(job)}


# --------------------------------------------------------------------------- context & baseline


class ContextDecision(BaseModel):
    decision: str = Field(pattern="^(verified|rejected)$")
    reason: str = Field(min_length=5, max_length=4000)
    evidence_id: uuid.UUID | None = None


@router.post("/context-events/{ceid}/verify")
def verify_context(ceid: uuid.UUID, body: ContextDecision, p: Principal = Depends(require(P.CONTEXT_VERIFY)),
                   db: Session = Depends(get_db)) -> dict:
    ce = db.get(ContextEvent, ceid)
    if ce is None:
        raise not_found("context event")
    if ce.verification_status in ("verified", "rejected"):
        raise conflict("already_decided", "Context event already decided")
    if body.decision == "verified" and not (body.evidence_id or ce.evidence_id):
        raise invalid("evidence_required", "Verifying context requires supporting evidence")
    if body.evidence_id:
        if db.get(Evidence, body.evidence_id) is None:
            raise not_found("evidence")
        ce.evidence_id = body.evidence_id
    ce.verification_status = body.decision
    ce.verified_by = p.user_id
    ce.verified_at = utcnow()
    job = enqueue(db, p.tenant_id, "analysis.run", {"customer_ids": [str(ce.customer_id)], "trigger": "context_verified"},
                  created_by=p.user_id)
    audit(db, p, "context.verify", "context_event", ceid, reason=body.reason, changes={"decision": body.decision})
    return {"ok": True, "job_id": str(job)}


class BaselineDecision(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    reason: str = Field(min_length=5, max_length=4000)


@router.post("/behavior-snapshots/{sid}/decide")
def decide_baseline(sid: uuid.UUID, body: BaselineDecision, p: Principal = Depends(require(P.BEHAVIOR_APPROVE_BASELINE)),
                    db: Session = Depends(get_db)) -> dict:
    snap = db.get(BehaviorSnapshot, sid)
    if snap is None:
        raise not_found("baseline")
    if snap.status != "proposed":
        raise conflict("not_proposed", "Only proposed baselines can be decided")
    if snap.proposed_by is not None and snap.proposed_by == p.user_id:
        audit_denied(p, "baseline.decide", "behavior_snapshot", sid, "self-approval")
        raise forbidden("self_approval", "The proposer cannot approve their own baseline change")
    now = utcnow()
    if body.decision == "approved":
        db.execute(BehaviorSnapshot.__table__.update().where(
            and_(BehaviorSnapshot.customer_id == snap.customer_id, BehaviorSnapshot.status == "active"))
            .values(status="superseded"))
        snap.status = "active"  # the behaviour agent uses active, approved baselines
    else:
        snap.status = "rejected"
    snap.approved_by = p.user_id
    snap.approved_at = now
    snap.reason = body.reason
    job = enqueue(db, p.tenant_id, "analysis.run", {"customer_ids": [str(snap.customer_id)], "trigger": "baseline_decision"},
                  created_by=p.user_id)
    audit(db, p, "baseline.decide", "behavior_snapshot", sid, reason=body.reason, changes={"decision": body.decision})
    return {"ok": True, "job_id": str(job)}


@router.get("/behavior-snapshots")
def list_snapshots(page: PageParams = Depends(), status: str | None = Query("proposed", max_length=20),
                   p: Principal = Depends(require(P.BEHAVIOR_READ)), db: Session = Depends(get_db)) -> dict:
    stmt = select(BehaviorSnapshot, Customer.display_name, Customer.display_name_ar).join(Customer, Customer.id == BehaviorSnapshot.customer_id)
    if status and status != "all":
        stmt = stmt.where(BehaviorSnapshot.status == status)

    def m(r):
        d = to_dict(r[0])
        d.update(customer_name=r[1], customer_name_ar=r[2])
        return d

    return paginate(db, stmt, page, {"created": BehaviorSnapshot.created_at}, "-created", m)


# --------------------------------------------------------------------------- trade & assets lists


@router.get("/trade-records")
def trade_records(page: PageParams = Depends(), reconciliation: str | None = Query(None, max_length=30),
                  document_status: str | None = Query(None, max_length=30),
                  p: Principal = Depends(require(P.TRADE_READ)), db: Session = Depends(get_db)) -> dict:
    stmt = select(TradeRecord, Customer.display_name, Customer.display_name_ar, Counterparty.display_name)\
        .join(Customer, Customer.id == TradeRecord.customer_id).outerjoin(Counterparty, Counterparty.id == TradeRecord.counterparty_id)
    if reconciliation:
        stmt = stmt.where(TradeRecord.reconciliation_status == reconciliation)
    if document_status:
        stmt = stmt.where(TradeRecord.document_status == document_status)

    def m(r):
        d = to_dict(r[0])
        d.update(customer_name=r[1], customer_name_ar=r[2], counterparty_name=r[3])
        return d

    return paginate(db, stmt, page, {"invoice_date": TradeRecord.invoice_date, "amount": TradeRecord.declared_amount_base},
                    "-invoice_date", m)


class TradeReview(BaseModel):
    reconciliation_status: str = Field(pattern="^(reconciled|discrepancy_confirmed|explained|needs_documents)$")
    reason: str = Field(min_length=5, max_length=4000)


@router.post("/trade-records/{tid}/review")
def review_trade(tid: uuid.UUID, body: TradeReview, p: Principal = Depends(require(P.TRADE_REVIEW)), db: Session = Depends(get_db)) -> dict:
    tr = db.get(TradeRecord, tid)
    if tr is None:
        raise not_found("trade record")
    before = tr.reconciliation_status
    tr.reconciliation_status = body.reconciliation_status
    db.execute(TradePayment.__table__.update().where(TradePayment.trade_record_id == tid).values(reviewed_by=p.user_id))
    job = enqueue(db, p.tenant_id, "analysis.run", {"customer_ids": [str(tr.customer_id)], "trigger": "trade_review"},
                  created_by=p.user_id)
    audit(db, p, "trade.review", "trade_record", tid, reason=body.reason,
          changes={"from": before, "to": body.reconciliation_status})
    return {"ok": True, "job_id": str(job)}


@router.get("/digital-asset-events")
def asset_events(page: PageParams = Depends(), provenance_status: str | None = Query(None, max_length=30),
                 p: Principal = Depends(require(P.ASSETS_READ)), db: Session = Depends(get_db)) -> dict:
    stmt = select(DigitalAssetEvent, Customer.display_name, Customer.display_name_ar).join(Customer, Customer.id == DigitalAssetEvent.customer_id)
    if provenance_status:
        stmt = stmt.where(DigitalAssetEvent.provenance_status == provenance_status)

    def m(r):
        d = to_dict(r[0])
        d.update(customer_name=r[1], customer_name_ar=r[2])
        return d

    return paginate(db, stmt, page, {"occurred": DigitalAssetEvent.occurred_at, "amount": DigitalAssetEvent.amount_base},
                    "-occurred", m)

