"""Job handlers. Each runs inside a tenant-scoped session opened by the worker."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from rasd.api.common import audit
from rasd.models import Case, IngestionBatch, Job, Policy, SimulationRun
from rasd.services import cases as case_svc
from rasd.services import ingestion
from rasd.services.analysis import run_analysis
from rasd.services.identity_resolution import resolve
from rasd.services.jobs import handler, set_progress
from rasd.services.policy import active_policy, merged_config


@handler("analysis.run")
def h_analysis(db: Session, job: Job) -> dict:
    p = job.payload
    ids = [uuid.UUID(x) for x in p["customer_ids"]] if p.get("customer_ids") else None
    if p.get("resolve_identities") or ids is None:
        resolve(db, job.tenant_id, ids, merged_config(active_policy(db, job.tenant_id).config))
    out = run_analysis(db, job.tenant_id, ids, trigger=p.get("trigger", "manual"), job_id=job.id,
                       progress=lambda **kw: set_progress(db, job.id, **kw))
    audit(db, None, "analysis.completed", "job", job.id, tenant_id=job.tenant_id, actor_name="worker",
          changes={k: v for k, v in out.items() if k in ("customers", "route_human_review", "route_verification_needed", "policy_version")})
    return out


@handler("identity.resolve")
def h_identity(db: Session, job: Job) -> dict:
    ids = [uuid.UUID(x) for x in job.payload.get("customer_ids", [])] or None
    return resolve(db, job.tenant_id, ids, merged_config(active_policy(db, job.tenant_id).config))


@handler("case.reanalyze")
def h_case_reanalyze(db: Session, job: Job) -> dict:
    case = db.get(Case, uuid.UUID(job.payload["case_id"]))
    resolve(db, job.tenant_id, [case.customer_id], merged_config(active_policy(db, job.tenant_id).config))
    out = run_analysis(db, job.tenant_id, [case.customer_id], trigger="case_reanalysis", job_id=job.id)
    case = db.get(Case, case.id)
    moved = case_svc.system_transition(db, case, "reanalysis_complete", {"job_id": str(job.id)})
    if moved and case.owner_id:
        case_svc._notify(db, case.tenant_id, [case.owner_id], "reanalysis_complete", "notif.reanalysis_complete",
                         {"reference": case.reference}, f"/cases/{case.id}")
    return {**out, "case_moved": moved}


@handler("ingestion.validate")
def h_validate(db: Session, job: Job) -> dict:
    batch = db.get(IngestionBatch, uuid.UUID(job.payload["batch_id"]))
    return ingestion.validate_batch(db, batch)


@handler("ingestion.commit")
def h_commit(db: Session, job: Job) -> dict:
    batch = db.get(IngestionBatch, uuid.UUID(job.payload["batch_id"]))
    batch.status = "committing"
    db.flush()
    out = ingestion.commit_batch(db, batch)
    audit(db, None, "ingestion.committed", "ingestion_batch", batch.id, tenant_id=job.tenant_id, actor_name="worker", changes=out)
    return out


@handler("sla.check")
def h_sla(db: Session, job: Job) -> dict:
    return case_svc.sla_check(db, job.tenant_id)


@handler("simulation.run")
def h_simulation(db: Session, job: Job) -> dict:
    from rasd.simulation.benchmark import run_benchmark

    sim = db.get(SimulationRun, uuid.UUID(job.payload["simulation_run_id"]))
    sim.status = "running"
    sim.started_at = datetime.now(UTC)
    db.commit()
    try:
        out = run_benchmark(db, sim, progress=lambda **kw: set_progress(db, job.id, **kw))
    except Exception as exc:
        db.rollback()
        sim = db.get(SimulationRun, sim.id)
        sim.status = "failed"
        sim.error = str(exc)[:2000]
        sim.finished_at = datetime.now(UTC)
        db.commit()
        raise
    sim = db.get(SimulationRun, sim.id)
    sim.status = "completed"
    sim.finished_at = datetime.now(UTC)
    audit(db, None, "simulation.completed", "simulation_run", sim.id, tenant_id=job.tenant_id, actor_name="worker",
          changes={"customers": out["customers"]})
    return {"customers": out["customers"], "class_balance": out["class_balance"]}


@handler("policy.replay")
def h_policy_replay(db: Session, job: Job) -> dict:
    from rasd.services.policy_replay import replay

    pol = db.get(Policy, uuid.UUID(job.payload["policy_id"]))
    result = replay(db, job.tenant_id, pol, sample=int(job.payload.get("sample", 5000)))
    pol = db.get(Policy, pol.id)
    pol.replay_result = result
    return {"changed": result["changed"], "sample": result["sample"]}
