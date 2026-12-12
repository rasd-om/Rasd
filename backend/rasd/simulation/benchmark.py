"""Simulation-lab benchmark: replay the synthetic dataset through RASD and through a documented
simple baseline, then score both against hidden labels read with the *evaluator* role.

Positive class = expected route ``human_review``. Precision = TP/(TP+FP), recall = TP/(TP+FN),
FPR = FP/(FP+TN). Wilson 95% intervals are reported. Results compare RASD with a simple rule
baseline on identical data; they are NOT a comparison with any real bank's software.

Documented baseline (typical static threshold rules):
  B1 any single credit in the current month >= OMR 10,000 (individual) / 100,000 (business)
  B2 current-month credits > 3 x declared expected monthly volume
  B3 current-month cash credits >= OMR 5,000
"""

from __future__ import annotations

import math
import os
import platform
import time
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from rasd.agents.context import analysis_as_of, month_start
from rasd.db import get_eval_engine
from rasd.models import BenchmarkResult, SimulationRun, Tenant

ROUTES = ["monitor", "verification_needed", "human_review"]


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def hardware() -> dict:
    mem = None
    try:
        with open("/proc/meminfo") as f:
            mem = round(int(f.readline().split()[1]) / 1024 / 1024, 1)
    except OSError:
        pass
    cpu = platform.processor() or None
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    cpu = line.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    return {"cpu": cpu, "logical_cpus": os.cpu_count(), "memory_gb": mem, "python": platform.python_version(),
            "platform": platform.platform()}


def load_labels(tenant_id: uuid.UUID, splits: list[str]) -> dict[uuid.UUID, dict]:
    engine = get_eval_engine()
    if engine is None:
        raise RuntimeError("Evaluator credentials (RASD_EVAL_DATABASE_URL) are not configured for this worker")
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT customer_id, split, family, scenario, variant, expected_route, expected_action "
            "FROM evaluation.scenario_labels WHERE tenant_id = :t AND split = ANY(:s)"), {"t": tenant_id, "s": splits}).mappings().all()
    return {r["customer_id"]: dict(r) for r in rows}


def baseline_predictions(db: Session, tenant_id: uuid.UUID, customer_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    tenant = db.get(Tenant, tenant_id)
    as_of = analysis_as_of(tenant.settings)
    cur = month_start(as_of - timedelta(days=1))
    rows = db.execute(text(
        """SELECT c.id, c.entity_type, p.expected_monthly_volume AS declared,
                  coalesce(max(t.amount_base) FILTER (WHERE t.direction='credit'), 0) AS max_credit,
                  coalesce(sum(t.amount_base) FILTER (WHERE t.direction='credit'), 0) AS credits,
                  coalesce(sum(t.amount_base) FILTER (WHERE t.direction='credit' AND t.channel='branch_cash'), 0) AS cash
           FROM customers c
           JOIN customer_profiles p ON p.customer_id = c.id AND p.version = c.current_profile_version AND p.tenant_id = c.tenant_id
           LEFT JOIN transactions t ON t.customer_id = c.id AND t.tenant_id = c.tenant_id AND t.booked_at >= :s AND t.booked_at < :e
           WHERE c.tenant_id = :tid AND c.id = ANY(:ids)
           GROUP BY c.id, c.entity_type, p.expected_monthly_volume"""),
        {"tid": tenant_id, "ids": customer_ids, "s": cur, "e": as_of}).mappings().all()
    out = {}
    for r in rows:
        single_limit = 10_000 if r["entity_type"] == "individual" else 100_000
        b1 = float(r["max_credit"]) >= single_limit
        b2 = r["declared"] is not None and float(r["credits"]) > 3 * float(r["declared"])
        b3 = float(r["cash"]) >= 5_000
        out[r["id"]] = "human_review" if (b1 or b2 or b3) else "monitor"
    return out


def score(preds: dict[uuid.UUID, str], labels: dict[uuid.UUID, dict], key=None) -> dict:
    tp = fp = tn = fn = 0
    matrix = {e: {p: 0 for p in ROUTES} for e in ROUTES}
    burden = 0
    for cid, lab in labels.items():
        if key and not key(lab):
            continue
        pred = preds.get(cid, "monitor")
        exp = lab["expected_route"]
        matrix[exp][pred] += 1
        pos, ppos = exp == "human_review", pred == "human_review"
        tp += pos and ppos
        fp += (not pos) and ppos
        fn += pos and not ppos
        tn += (not pos) and not ppos
        if exp == "monitor" and pred != "monitor":
            burden += 1
    n = tp + fp + tn + fn
    routed = sum(matrix[e][p] for e in ROUTES for p in ROUTES if p != "monitor")
    exact = sum(matrix[r][r] for r in ROUTES)
    return {
        "n": n, "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "precision": round(tp / (tp + fp), 4) if tp + fp else None, "precision_ci95": wilson(tp, tp + fp),
        "recall": round(tp / (tp + fn), 4) if tp + fn else None, "recall_ci95": wilson(tp, tp + fn),
        "fpr": round(fp / (fp + tn), 4) if fp + tn else None, "fpr_ci95": wilson(fp, fp + tn),
        "routing_accuracy": round(exact / n, 4) if n else None,
        "confusion_matrix": matrix, "review_workload": tp + fp, "total_routed": routed,
        "false_alert_burden": burden, "positives": tp + fn, "negatives": fp + tn,
    }


def run_benchmark(db: Session, sim: SimulationRun, progress=None) -> dict:
    from rasd.services.analysis import run_analysis
    from rasd.services.identity_resolution import resolve
    from rasd.services.policy import active_policy, merged_config

    tenant_id = sim.tenant_id
    splits = [sim.split] if sim.split != "all" else ["train", "validation", "test"]
    labels = load_labels(tenant_id, splits)
    if not labels:
        raise RuntimeError("No evaluation labels found for this tenant and split")
    ids = sorted(labels, key=str)
    sim.hardware = hardware()
    sim.progress = {"stage": "identity_resolution", "total": len(ids)}
    db.commit()
    resolve(db, tenant_id, None, merged_config(active_policy(db, tenant_id).config))
    db.commit()
    t0 = time.perf_counter()
    sim.progress = {"stage": "rasd_analysis", "total": len(ids)}
    db.commit()
    stats = run_analysis(db, tenant_id, ids, trigger="simulation", batch_ref=f"sim:{sim.id}", create_cases=False,
                         progress=progress)
    rasd_seconds = time.perf_counter() - t0
    db.commit()
    preds = dict(db.execute(text(
        "SELECT ra.customer_id, ra.route FROM risk_assessments ra JOIN analysis_runs r ON r.id = ra.run_id "
        "WHERE ra.tenant_id = :t AND r.batch_ref = :b"), {"t": tenant_id, "b": f"sim:{sim.id}"}).all())
    evidence_ok = db.execute(text(
        """SELECT count(*) FILTER (WHERE jsonb_array_length(ra.rationale) > 0 AND EXISTS (
                    SELECT 1 FROM jsonb_array_elements(ra.rationale) e WHERE jsonb_array_length(e->'evidence_ids') > 0)),
                  count(*)
           FROM risk_assessments ra JOIN analysis_runs r ON r.id = ra.run_id
           WHERE ra.tenant_id = :t AND r.batch_ref = :b AND ra.route = 'human_review'"""),
        {"t": tenant_id, "b": f"sim:{sim.id}"}).first()
    t1 = time.perf_counter()
    base = baseline_predictions(db, tenant_id, ids)
    base_seconds = time.perf_counter() - t1

    results = {}
    for system, p in (("rasd", preds), ("baseline", base)):
        overall = score(p, labels)
        rows = [("overall", overall)]
        for fam in sorted({lab["family"] for lab in labels.values()}):
            rows.append((f"family:{fam}", score(p, labels, lambda lab, f=fam: lab["family"] == f)))
        for scen in sorted({lab["scenario"] for lab in labels.values()}):
            rows.append((f"scenario:{scen}", score(p, labels, lambda lab, s=scen: lab["scenario"] == s)))
        for var in sorted({lab["variant"] for lab in labels.values()} - {"standard"}):
            rows.append((f"variant:{var}", score(p, labels, lambda lab, v=var: lab["variant"] == v)))
        for scope, m in rows:
            extra = {}
            if scope == "overall":
                if system == "rasd":
                    extra = {"p50_ms_per_customer": stats["p50_ms"], "p95_ms_per_customer": stats["p95_ms"],
                             "total_seconds": round(rasd_seconds, 1),
                             "evidence_completeness": round(evidence_ok[0] / evidence_ok[1], 4) if evidence_ok[1] else None,
                             "partial_runs": stats.get("partial_runs", 0)}
                else:
                    extra = {"total_seconds": round(base_seconds, 2)}
            db.add(BenchmarkResult(tenant_id=tenant_id, simulation_run_id=sim.id, system=system, scope=scope, n=m["n"],
                                   tp=m["tp"], fp=m["fp"], tn=m["tn"], fn=m["fn"], metrics={**m, **extra}))
        results[system] = {**overall}
    class_balance = Counter(lab["expected_route"] for lab in labels.values())
    sim.progress = {"stage": "completed", "total": len(ids), "class_balance": dict(class_balance),
                    "splits": splits, "rasd": {k: results["rasd"][k] for k in ("precision", "recall", "fpr")},
                    "baseline": {k: results["baseline"][k] for k in ("precision", "recall", "fpr")}}
    return {"customers": len(ids), "class_balance": dict(class_balance), "results": results}


def per_scenario_table(results: list[BenchmarkResult]) -> dict:
    table: dict[str, dict] = defaultdict(dict)
    for r in results:
        table[r.scope][r.system] = r.metrics
    return table


def now() -> datetime:
    return datetime.now(UTC)
