"""Analysis orchestration: snapshot inputs and policy, run the three agents (identity first, then
relationship and behaviour), store each agent result before fusion, then persist the fused
assessment, evidence, data-quality tasks, alerts and cases. Shared by full-batch and incremental runs."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import bindparam, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from rasd.agents import behavior, identity, relationship
from rasd.agents.context import (
    BatchContext,
    PeerStats,
    analysis_as_of,
    compute_peer_stats,
    load_batch,
    top_transactions,
)
from rasd.agents.fusion import PRIORITY_ORDER, FusionResult, fuse
from rasd.agents.types import AgentOutput, Signal
from rasd.models import (
    AgentResult,
    Alert,
    AnalysisRun,
    BehaviorSnapshot,
    Case,
    CaseAlert,
    CaseEvent,
    Customer,
    DataQualityIssue,
    Evidence,
    RiskAssessment,
    Tenant,
)
from rasd.services.policy import ENGINE_VERSION, active_policy, merged_config
from rasd.services.refs import next_ref

AGENTS = [("identity", identity.run), ("relationship", relationship.run), ("behavior", behavior.run)]
AGENT_BUDGET_MS = 5_000

QUALITY_ISSUE_TYPES = {
    "identity.kyc_incomplete": "missing",
    "identity.kyc_stale": "stale",
    "identity.document_expired": "expired",
    "identity.conflicting_identifier": "contradictory",
    "identity.possible_duplicate_record": "duplicate",
    "relationship.ownership_unknown": "missing",
    "trade.missing_invoice": "missing",
    "trade.missing_shipment_evidence": "missing",
    "trade.unreconciled_payment": "unreconciled",
    "trade.counterparty_ambiguous": "contradictory",
    "assets.missing_provenance": "missing",
}
SELF_CLOSING = {"identity.kyc_incomplete", "identity.kyc_stale", "identity.document_expired"}


def _run_agents(ctx: BatchContext, cid: uuid.UUID, fault: dict | None = None) -> list[AgentOutput]:
    c = ctx.customers[cid]
    outputs = []
    for name, fn in AGENTS:
        t0 = time.perf_counter()
        try:
            if fault and name in fault.get("fail_agents", []):
                raise TimeoutError(f"{name} agent exceeded its time budget (injected test fault)")
            out = fn(ctx, c)
        except Exception as exc:  # noqa: BLE001 - failure yields partial analysis, never clearance
            out = AgentOutput(agent=name, agent_version="?", status="failed", uncertainty="high",
                              error=f"{type(exc).__name__}: {exc}"[:500], recommended_next_action="retry_degraded_agent")
        out.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        if out.duration_ms > AGENT_BUDGET_MS and out.status == "ok":
            out.status = "degraded"
            out.notes.append("time_budget_exceeded")
        outputs.append(out)
    return outputs


def _quality_dedup(cid: uuid.UUID, s: Signal, field: str | None) -> str:
    return f"{cid}:{s.code}:{field or s.params.get('trade') or s.params.get('provider') or '-'}"


def run_analysis(
    db: Session,
    tenant_id: uuid.UUID,
    customer_ids: list[uuid.UUID] | None,
    *,
    trigger: str,
    job_id: uuid.UUID | None = None,
    batch_ref: str | None = None,
    chunk_size: int = 500,
    progress=None,
    create_cases: bool = True,
    fault: dict | None = None,
) -> dict:
    tenant = db.get(Tenant, tenant_id)
    as_of = analysis_as_of(tenant.settings)
    pol = active_policy(db, tenant_id)
    config = merged_config(pol.config)
    if customer_ids is None:
        customer_ids = list(db.scalars(select(Customer.id).where(Customer.tenant_id == tenant_id).order_by(Customer.id)))
    peers = compute_peer_stats(db, tenant_id, as_of) if customer_ids else PeerStats()
    batch_ref = batch_ref or f"{trigger}:{uuid.uuid4().hex[:12]}"
    totals: dict[str, int] = defaultdict(int)
    latencies: list[float] = []
    for i in range(0, len(customer_ids), chunk_size):
        chunk = customer_ids[i : i + chunk_size]
        ctx = load_batch(db, tenant_id, chunk, as_of=as_of, policy=config, policy_version=pol.version, peers=peers)
        stats = _process_chunk(db, ctx, trigger=trigger, job_id=job_id, batch_ref=batch_ref, create_cases=create_cases,
                               fault=fault)
        for k, v in stats["counts"].items():
            totals[k] += v
        latencies.extend(stats["latencies"])
        db.flush()
        if progress:
            progress(done=min(i + chunk_size, len(customer_ids)), total=len(customer_ids))
        if len(customer_ids) > chunk_size:
            db.commit()
    latencies.sort()

    def pct(p: float) -> float | None:
        return round(latencies[min(len(latencies) - 1, int(p * len(latencies)))], 2) if latencies else None

    return {"batch_ref": batch_ref, "customers": len(customer_ids), "policy_version": pol.version,
            "as_of": as_of.isoformat(), "p50_ms": pct(0.5), "p95_ms": pct(0.95), **totals}


def _process_chunk(db: Session, ctx: BatchContext, *, trigger: str, job_id, batch_ref: str, create_cases: bool,
                   fault: dict | None) -> dict:
    tid = ctx.tenant_id
    now = datetime.now(UTC)
    runs, agent_rows, assessments, evidence_rows, snapshots = [], [], [], [], []
    customer_updates = []
    fusions: dict[uuid.UUID, tuple[uuid.UUID, uuid.UUID, FusionResult, list[AgentOutput]]] = {}
    latencies = []
    counts: dict[str, int] = defaultdict(int)
    evidence_seen: set[uuid.UUID] = set()
    for cid in ctx.customers:
        t0 = time.perf_counter()
        outputs = _run_agents(ctx, cid, fault if fault and str(cid) in fault.get("customers", []) else None)
        # materialise evidence with deterministic ids so the same record is never double-counted
        for out in outputs:
            for s in out.signals:
                for ev in s.evidence:
                    eid = ev.evidence_id(tid)
                    s.evidence_ids.append(str(eid))
                    if eid in evidence_seen:
                        continue
                    evidence_seen.add(eid)
                    data = dict(ev.data)
                    if data.pop("needs_top_transactions", False):
                        data["top_transactions"] = [
                            {k: (str(v) if not isinstance(v, (int, float, str, type(None))) else v) for k, v in r.items()}
                            for r in top_transactions(db, tid, cid, date.fromisoformat(data["month"]))
                        ]
                    evidence_rows.append(dict(
                        id=eid, tenant_id=tid, subject_type="customer", subject_id=cid, kind=ev.kind,
                        source_table=ev.source_table, source_record_id=ev.source_record_id,
                        source_version=ev.source_version, document_id=ev.document_id, observed_at=ev.observed_at,
                        summary={"key": ev.summary_key, "params": json.loads(json.dumps(ev.params, default=str))},
                        data=json.loads(json.dumps(data, default=str)), verification_status=ev.verification_status,
                        classification="confidential", dedup_key=ev.dedup_key(), created_at=now, updated_at=now,
                    ))
        result = fuse(outputs, ctx.policy)
        run_id = uuid.uuid4()
        assessment_id = uuid.uuid4()
        elapsed = round((time.perf_counter() - t0) * 1000, 2)
        latencies.append(elapsed)
        c = ctx.customers[cid]
        snapshot = {
            "profile_version": c.profile["version"] if c.profile else None,
            "months": len(c.monthly), "trades": len(c.trades), "assets": len(c.assets), "links": len(c.links),
            "context_events": len(c.context_events), "as_of": ctx.as_of.isoformat(),
        }
        snapshot["hash"] = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()[:16]
        partial = any(o.status in ("failed", "degraded") for o in outputs)
        runs.append(dict(
            id=run_id, tenant_id=tid, subject_type="customer", subject_id=cid, trigger=trigger,
            status="partial" if partial else "completed", policy_version=ctx.policy_version,
            engine_version=ENGINE_VERSION, input_snapshot=snapshot, job_id=job_id, batch_ref=batch_ref,
            started_at=now, finished_at=datetime.now(UTC), duration_ms=elapsed, created_at=now, updated_at=now,
        ))
        for o in outputs:
            agent_rows.append(dict(
                id=uuid.uuid4(), tenant_id=tid, run_id=run_id, agent=o.agent, agent_version=o.agent_version,
                status=o.status, signals=[s.to_json() for s in o.signals],
                evidence_ids=sorted({e for s in o.signals if s.direction != "opposing" for e in s.evidence_ids}),
                counterevidence_ids=sorted({e for s in o.signals if s.direction == "opposing" for e in s.evidence_ids}),
                missing_fields=sorted(set(o.missing_fields)), uncertainty=o.uncertainty,
                recommended_next_action=o.recommended_next_action, duration_ms=o.duration_ms,
                error=o.error, created_at=now, updated_at=now,
            ))
            if o.agent == "behavior" and o.side_effects.get("propose_baseline"):
                pb = o.side_effects["propose_baseline"]
                existing = [b for b in c.baselines if b["last_verified_context"].get("context_event_id") == pb["context_event_id"]]
                if not existing:
                    snapshots.append(dict(cid=cid, pb=pb, features=o.side_effects.get("features", {})))
        assessments.append(dict(
            id=assessment_id, tenant_id=tid, run_id=run_id, customer_id=cid, policy_version=ctx.policy_version,
            risk_indicator_score=result.risk_indicator_score, data_quality_score=result.data_quality_score,
            evidence_sufficiency=result.evidence_sufficiency, route=result.route, priority=result.priority,
            recommended_next_action=result.recommended_next_action, categories=result.categories,
            rationale=result.rationale, contradictions=result.contradictions,
            degraded_agents=result.degraded_agents, is_current=True, created_at=now, updated_at=now,
        ))
        customer_updates.append({"b_id": cid, "b_priority": result.priority, "b_assessment": assessment_id,
                                 "b_quality": result.data_quality_score, "b_at": now})
        fusions[cid] = (run_id, assessment_id, result, outputs)
        counts[f"route_{result.route}"] += 1
        if partial:
            counts["partial_runs"] += 1

    ids = list(ctx.customers)
    db.execute(update(RiskAssessment).where(RiskAssessment.tenant_id == tid, RiskAssessment.customer_id.in_(ids),
                                            RiskAssessment.is_current.is_(True)).values(is_current=False))
    if evidence_rows:
        for i in range(0, len(evidence_rows), 2000):
            db.execute(insert(Evidence).values(evidence_rows[i : i + 2000]).on_conflict_do_nothing())
    db.execute(insert(AnalysisRun), runs)
    db.execute(insert(AgentResult), agent_rows)
    db.execute(insert(RiskAssessment), assessments)
    db.execute(
        Customer.__table__.update()
        .where(Customer.__table__.c.id == bindparam("b_id"))
        .values(latest_priority=bindparam("b_priority"),
                latest_assessment_id=bindparam("b_assessment"),
                quality_score=bindparam("b_quality"),
                last_analyzed_at=bindparam("b_at")),
        customer_updates,
    )
    _persist_snapshots(db, tid, snapshots, ctx)
    counts["quality_issues_created"] += _persist_quality(db, ctx, fusions)
    a, k = _persist_alerts_cases(db, ctx, fusions, create_cases=create_cases)
    counts["alerts_created"] += a
    counts["cases_created"] += k
    return {"counts": counts, "latencies": latencies}


def _persist_snapshots(db: Session, tid: uuid.UUID, snapshots: list[dict], ctx: BatchContext) -> None:
    for s in snapshots:
        cid, pb = s["cid"], s["pb"]
        exists = db.scalar(text(
            "SELECT 1 FROM behavior_snapshots WHERE tenant_id=:t AND customer_id=:c AND status IN ('proposed','active','rejected') "
            "AND last_verified_context->>'context_event_id' = :e LIMIT 1"), {"t": tid, "c": cid, "e": str(pb["context_event_id"])})
        if exists:
            continue  # one proposal per verified context change; reruns do not stack duplicates
        maxv = db.scalar(text("SELECT coalesce(max(baseline_version), 0) FROM behavior_snapshots WHERE tenant_id=:t AND customer_id=:c"),
                         {"t": tid, "c": cid})
        cur = ctx.current_month
        db.add(BehaviorSnapshot(
            tenant_id=tid, customer_id=cid, baseline_version=maxv + 1, feature_version=behavior.FEATURE_VERSION,
            window_start=datetime.combine(cur, datetime.min.time(), UTC),
            window_end=datetime.combine(cur, datetime.min.time(), UTC) + timedelta(days=31),
            baseline={"monthly_credit_median": round(float(pb["level"]), 3), "effective_from": pb["effective_from"],
                      "previous": s["features"]},
            uncertainty="medium", status="proposed", basis="approved_context_change",
            last_verified_context={"context_event_id": pb["context_event_id"]},
            reason="Proposed by behaviour agent after verified sustained change; requires approval",
        ))


def _persist_quality(db: Session, ctx: BatchContext, fusions: dict) -> int:
    tid = ctx.tenant_id
    ids = list(fusions)
    open_rows = db.execute(text(
        "SELECT id, dedup_key FROM data_quality_issues WHERE tenant_id=:t AND customer_id = ANY(:ids) "
        "AND status NOT IN ('resolved','waived')"), {"t": tid, "ids": ids}).all()
    open_keys = {r.dedup_key: r.id for r in open_rows}
    due = datetime.now(UTC) + timedelta(days=ctx.policy["verification"]["due_days"])
    seen_keys: set[str] = set()
    created = 0
    rows = []
    for cid, (_run_id, _aid, _res, outputs) in fusions.items():
        c = ctx.customers[cid]
        for o in outputs:
            for s in o.signals:
                itype = QUALITY_ISSUE_TYPES.get(s.code)
                if not itype:
                    continue
                fields = s.missing if (s.code == "identity.kyc_incomplete" and s.missing) else [None]
                for f in fields:
                    key = _quality_dedup(cid, s, f)
                    seen_keys.add(key)
                    if key in open_keys:
                        continue
                    open_keys[key] = None
                    rows.append(dict(
                        id=uuid.uuid4(), tenant_id=tid, customer_id=cid,
                        record_type="trade_record" if s.code.startswith("trade.") else
                        ("digital_asset_event" if s.code.startswith("assets.") else "customer_profile"),
                        record_id=c.profile["id"] if (c.profile and s.code.startswith("identity.")) else None,
                        field=f or (s.missing[0] if s.missing else None), issue_type=itype,
                        severity="high" if itype in ("contradictory", "expired") else "medium", status="open",
                        due_at=due, reason=s.code, source_id=c.profile.get("source_id") if c.profile else None,
                        last_verified_at=c.profile.get("last_verified_at") if c.profile else None, dedup_key=key,
                        created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
                    ))
                    created += 1
    if rows:
        db.execute(insert(DataQualityIssue), rows)
    # Issues whose condition is no longer present after reanalysis are closed with an explicit, audited resolution.
    stale = [r.id for r in open_rows if r.dedup_key not in seen_keys and r.dedup_key.split(":")[1] in SELF_CLOSING]
    if stale:
        db.execute(update(DataQualityIssue).where(DataQualityIssue.id.in_(stale)).values(
            status="resolved", resolution="Condition no longer present after reanalysis", resolved_at=datetime.now(UTC)))
    return created


def _primary_category(result: FusionResult, outputs: list[AgentOutput]) -> str:
    if result.route == "human_review" and result.rationale:
        top = max((r for r in result.rationale if r.get("contribution", 0) > 0), key=lambda r: r["contribution"], default=None)
        if top:
            for o in outputs:
                for s in o.signals:
                    if s.code == top["code"]:
                        return s.category
    for o in outputs:
        for s in o.signals:
            if s.route_hint == result.route:
                return s.category
    return "data_quality" if result.route == "verification_needed" else "aml"


def _persist_alerts_cases(db: Session, ctx: BatchContext, fusions: dict, *, create_cases: bool) -> tuple[int, int]:
    tid = ctx.tenant_id
    ids = list(fusions)
    existing = {a.dedup_key: a for a in db.scalars(
        select(Alert).where(Alert.tenant_id == tid, Alert.customer_id.in_(ids), Alert.status != "closed", Alert.source == "rasd"))}
    open_cases = {c.customer_id: c for c in db.scalars(
        select(Case).where(Case.tenant_id == tid, Case.customer_id.in_(ids), Case.status != "closed"))}
    sla_hours = ctx.policy["cases"]["sla_hours"]
    auto_routes = set(ctx.policy["cases"]["auto_case_routes"])
    created_alerts = created_cases = 0
    now = datetime.now(UTC)
    for cid, (run_id, assessment_id, result, outputs) in fusions.items():
        if result.route == "monitor":
            continue
        category = _primary_category(result, outputs)
        key = f"{cid}:{result.route}:{category}"
        details = {
            "codes": sorted({s.code for o in outputs for s in o.signals if s.kind in ("risk", "quality")}),
            "risk_indicator_score": result.risk_indicator_score, "route": result.route,
            "next_action": result.recommended_next_action,
        }
        alert = existing.get(key)
        if alert is not None:
            alert.occurrences += 1
            alert.run_id = run_id
            alert.assessment_id = assessment_id
            hist = list(alert.details.get("run_history", []))[-19:] + [str(run_id)]
            alert.details = {**details, "run_history": hist}
            if PRIORITY_ORDER.index(result.priority) > PRIORITY_ORDER.index(alert.priority):
                alert.priority = result.priority
        else:
            alert = Alert(
                tenant_id=tid, customer_id=cid, source="rasd", category=category, priority=result.priority,
                status="open", title_key=f"alert.title.{result.route}.{category}",
                details={**details, "run_history": [str(run_id)]}, run_id=run_id, assessment_id=assessment_id,
                dedup_key=key,
            )
            db.add(alert)
            db.flush()
            existing[key] = alert
            created_alerts += 1
        if not create_cases or result.route not in auto_routes:
            continue
        case = open_cases.get(cid)
        if case is None:
            case = Case(
                tenant_id=tid, reference=next_ref(db, "CASE"), customer_id=cid, status="new", priority=result.priority,
                categories=result.categories, opened_at=now, sla_due_at=now + timedelta(hours=sla_hours),
                status_changed_at=now, latest_assessment_id=assessment_id,
            )
            db.add(case)
            db.flush()
            db.add(CaseEvent(tenant_id=tid, case_id=case.id, event_type="created", to_status="new",
                             data={"assessment_id": str(assessment_id), "run_id": str(run_id)}))
            open_cases[cid] = case
            created_cases += 1
        else:
            case.latest_assessment_id = assessment_id
            if PRIORITY_ORDER.index(result.priority) > PRIORITY_ORDER.index(case.priority):
                case.priority = result.priority
            case.categories = sorted(set(case.categories) | set(result.categories))
            db.add(CaseEvent(tenant_id=tid, case_id=case.id, event_type="assessment_updated",
                             data={"assessment_id": str(assessment_id), "run_id": str(run_id), "route": result.route}))
        if alert.case_id is None:
            alert.case_id = case.id
            alert.status = "in_case"
            db.add(CaseAlert(tenant_id=tid, case_id=case.id, alert_id=alert.id))
    db.flush()
    return created_alerts, created_cases
