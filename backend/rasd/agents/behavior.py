"""Agent 3 - Adaptive Behavioural Intelligence (deterministic, robust statistics).

Compares the current month with the customer's own history (median / MAD), adjusted by a peer
seasonal index for the customer's industry when enough peers exist, and with the declared profile.
Two separate axes are kept: *how unusual* the activity is, and *whether verified context explains it*.
Verified one-off events are annotated (never folded into the recurring baseline); verified
sustained changes only lead to a *proposed* baseline version that a permitted human must approve.
Sparse history abstains. No learning from unverified activity.
"""

from __future__ import annotations

import statistics
from datetime import UTC, datetime, timedelta

from rasd.agents.context import BatchContext, CustomerContext, add_months, month_start
from rasd.agents.types import AgentOutput, EvidenceSpec, Signal
from rasd.services.policy import AGENT_VERSIONS

FEATURE_VERSION = "monthly-credit-v1"
RECURRING_CONTEXT = {"salary_change", "new_business", "business_growth"}


def _mad(values: list[float], med: float) -> float:
    return statistics.median([abs(v - med) for v in values]) if values else 0.0


def baseline_stats(ctx: BatchContext, c: CustomerContext) -> dict | None:
    """Return the history statistics used for comparison or None when history is too sparse."""
    bpol = ctx.policy["behavior"]
    cur = ctx.current_month
    onboard = month_start(c.customer["onboarding_at"])
    industry = (c.profile or {}).get("industry")
    season = ctx.peers.seasonal_index.get(industry or "", {}) if c.customer["entity_type"] == "business" else {}
    approved = [b for b in c.baselines if b["status"] == "active" and b["basis"] == "approved_context_change"]
    approved.sort(key=lambda b: b["baseline_version"])
    hist = []
    for i in range(1, 13):
        m = add_months(cur, -i)
        if m < onboard:
            break
        v = c.monthly.get(m, {}).get("credits", 0.0)
        idx = season.get(m.month, 1.0)
        hist.append((m, v / idx))
    if approved:
        level = float(approved[-1]["baseline"].get("monthly_credit_median", 0))
        eff = datetime.fromisoformat(approved[-1]["baseline"]["effective_from"]).date()
        hist = [(m, v) for m, v in hist if m >= month_start(eff)] or [(cur, level)]
        median = level
        mad = max(_mad([v for _, v in hist], level), 0.1 * level)
        basis = f"approved_v{approved[-1]['baseline_version']}"
        n = max(len(hist), bpol["min_history_months"])
    else:
        if len(hist) < bpol["min_history_months"]:
            return None
        vals = [v for _, v in hist]
        median = statistics.median(vals)
        mad = _mad(vals, median)
        basis = "historical"
        n = len(vals)
    idx_cur = season.get(cur.month, 1.0)
    return {"median": median, "mad": mad, "months": n, "season_index": idx_cur, "basis": basis,
            "seasonal_adjusted": bool(season)}


def run(ctx: BatchContext, c: CustomerContext) -> AgentOutput:
    out = AgentOutput(agent="behavior", agent_version=AGENT_VERSIONS["behavior"])
    bpol = ctx.policy["behavior"]
    cur = ctx.current_month
    stats = baseline_stats(ctx, c)
    if stats is None:
        out.status = "abstained"
        out.uncertainty = "high"
        out.missing_fields.append("activity_history")
        out.recommended_next_action = "monitor_until_history_available"
        out.signals.append(Signal(
            code="behavior.sparse_history", agent="behavior", kind="info", category="aml", direction="neutral",
            route_hint="monitor", next_action="monitor_until_history_available",
            params={"required_months": bpol["min_history_months"]}, missing=["activity_history"],
        ))
        return out

    current = c.monthly.get(cur, {}).get("credits", 0.0)
    expected = stats["median"] * stats["season_index"]
    spread = max(1.4826 * stats["mad"] * stats["season_index"], 0.15 * expected, 300.0)
    z = (current - expected) / spread
    ratio = current / max(expected, 100.0)
    excess = current - expected
    deviation = ratio >= bpol["deviation_ratio"] and z >= bpol["deviation_z"] and excess >= bpol["min_abs_increase"]
    out.side_effects["features"] = {
        "current_month": cur.isoformat(), "current_credits": round(current, 3), "expected": round(expected, 3),
        "z": round(z, 2), "ratio": round(ratio, 2), "basis": stats["basis"], "months": stats["months"],
        "seasonal_adjusted": stats["seasonal_adjusted"],
    }
    out.uncertainty = "medium" if stats["months"] < 8 else "low"
    if not deviation:
        out.recommended_next_action = "none"
        return out

    agg_ev = EvidenceSpec(
        kind="monthly_activity", source_table="transactions", source_record_id=f"{c.customer['id']}:{cur.isoformat()}",
        observed_at=datetime.combine(add_months(cur, 1), datetime.min.time(), UTC) - timedelta(seconds=1),
        summary_key="evidence.monthly_activity",
        params={"month": cur.strftime("%Y-%m"), "credits": round(current, 3), "expected": round(expected, 3),
                "ratio": round(ratio, 2)},
        data={"needs_top_transactions": True, "customer_id": str(c.customer["id"]), "month": cur.isoformat()},
    )
    window_start = add_months(cur, -2)
    window_end = add_months(cur, 1)
    relevant = [e for e in c.context_events
                if window_start <= e["occurred_at"].date() < window_end or
                (e["event_type"] in RECURRING_CONTEXT and e["occurred_at"].date() < window_end)]
    verified = [e for e in relevant if e["verification_status"] == "verified"]
    tol = bpol["context_tolerance"]

    def ctx_ev(e: dict) -> EvidenceSpec:
        return EvidenceSpec(
            kind="context_event", source_table="context_events", source_record_id=str(e["id"]),
            observed_at=e["occurred_at"], summary_key="evidence.context_event",
            params={"type": e["event_type"], "amount": str(e["amount_base"]) if e["amount_base"] is not None else None,
                    "verification": e["verification_status"], "one_off": e["one_off"]},
            verification_status=e["verification_status"], document_id=None,
        )

    one_off_match = [
        e for e in verified if e["one_off"] and e["amount_base"] is not None
        and float(e["amount_base"]) >= excess * (1 - tol) and float(e["amount_base"]) <= max(current, excess) * (1 + tol)
    ]
    recurring = [e for e in verified if not e["one_off"] and e["event_type"] in RECURRING_CONTEXT]
    if one_off_match:
        out.signals.append(Signal(
            code="behavior.deviation_explained_by_verified_context", agent="behavior", kind="context", category="aml",
            direction="opposing", route_hint="monitor", next_action="annotate_context_review",
            verification_state="verified", confidence="medium",
            params={"event": one_off_match[0]["event_type"], **out.side_effects["features"]},
            evidence=[agg_ev, ctx_ev(one_off_match[0])],
        ))
        out.recommended_next_action = "annotate_context_review"
        out.notes.append("one_off_not_added_to_baseline")
        return out
    if recurring:
        out.signals.append(Signal(
            code="behavior.sustained_verified_change", agent="behavior", kind="context", category="aml",
            direction="opposing", route_hint="monitor", next_action="propose_baseline_update",
            verification_state="verified",
            params={"event": recurring[0]["event_type"], **out.side_effects["features"]},
            evidence=[agg_ev, ctx_ev(recurring[0])],
        ))
        out.recommended_next_action = "propose_baseline_update"
        out.side_effects["propose_baseline"] = {"level": current, "context_event_id": str(recurring[0]["id"]),
                                                "effective_from": cur.isoformat()}
        return out
    unverified = [e for e in relevant if e["verification_status"] != "verified"]
    if unverified:
        out.signals.append(Signal(
            code="behavior.context_unverified", agent="behavior", kind="quality", category="aml", direction="neutral",
            route_hint="verification_needed", next_action="request_context_verification",
            params={"event": unverified[0]["event_type"], **out.side_effects["features"]},
            evidence=[agg_ev, ctx_ev(unverified[0])], missing=["context_verification"],
        ))
        out.recommended_next_action = "request_context_verification"
        return out
    out.signals.append(Signal(
        code="behavior.unexplained_deviation", agent="behavior", kind="risk", category="aml", direction="supporting",
        route_hint="human_review", next_action="human_review_with_context_request",
        strength=min(1.0, 0.55 + 0.05 * (ratio - bpol["deviation_ratio"])), confidence="medium",
        params=out.side_effects["features"], evidence=[agg_ev],
    ))
    declared = (c.profile or {}).get("expected_monthly_volume")
    if declared is not None and float(declared) > 0 and current > float(declared) * bpol["declared_ratio"]:
        out.signals.append(Signal(
            code="behavior.exceeds_declared_profile", agent="behavior", kind="risk", category="aml",
            direction="supporting", route_hint="human_review", next_action="human_review_with_context_request",
            strength=0.4, params={"declared": float(declared), "current": round(current, 3)},
            evidence=[agg_ev, EvidenceSpec(
                kind="kyc_profile", source_table="customer_profiles", source_record_id=str(c.profile["id"]),
                source_version=c.profile["version"], observed_at=c.profile["effective_from"],
                summary_key="evidence.kyc_profile", params={"version": c.profile["version"]},
                verification_status=c.profile["verification_status"])],
        ))
    out.recommended_next_action = "human_review_with_context_request"
    return out
