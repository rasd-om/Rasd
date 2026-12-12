"""Decision fusion (spec section 7 / 16).

Keeps four things separate: risk indicators, data quality, evidence sufficiency and priority.
Signals that share a source record are treated as correlated (counted once, strongest wins);
independent groups combine with a noisy-OR. The score is a *review priority indicator*, not a
probability of crime. Output routes: monitor / verification_needed / human_review. A failed or
degraded agent can never yield a clean result.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from rasd.agents.types import AgentOutput, Signal

PRIORITY_ORDER = ["monitor", "verification_needed", "routine_review", "priority_review", "urgent"]


@dataclass
class FusionResult:
    risk_indicator_score: float
    data_quality_score: float
    evidence_sufficiency: str
    route: str
    priority: str
    recommended_next_action: str
    categories: list[str]
    rationale: list[dict] = field(default_factory=list)
    contradictions: list[dict] = field(default_factory=list)
    degraded_agents: list[str] = field(default_factory=list)


def _groups(signals: list[Signal]) -> list[list[Signal]]:
    """Union signals that share any evidence id (correlated evidence)."""
    parent = list(range(len(signals)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    owner: dict[str, int] = {}
    for i, s in enumerate(signals):
        for e in s.evidence_ids:
            if e in owner:
                parent[find(i)] = find(owner[e])
            else:
                owner[e] = i
    groups: dict[int, list[Signal]] = {}
    for i, s in enumerate(signals):
        groups.setdefault(find(i), []).append(s)
    return list(groups.values())


def fuse(outputs: list[AgentOutput], policy: dict) -> FusionResult:
    fpol = policy["fusion"]
    weights = fpol["weights"]
    signals = [s for o in outputs for s in o.signals]
    degraded = [o.agent for o in outputs if o.status in ("degraded", "failed")]

    risk = [s for s in signals if s.kind == "risk" and s.direction == "supporting"]
    rationale: list[dict] = []
    combined = 1.0
    independent_strong: set[str] = set()
    for group in _groups(risk):
        best = max(group, key=lambda s: weights.get(s.code, 0.3) * max(s.strength, 0.5))
        contribution = weights.get(best.code, 0.3) * max(best.strength, 0.5)
        combined *= 1 - min(contribution, 0.95)
        if contribution >= 0.4:
            independent_strong.add(best.agent + ":" + best.category)
        rationale.append({"code": best.code, "agent": best.agent, "contribution": round(contribution, 3),
                          "correlated_with": [s.code for s in group if s is not best], "evidence_ids": best.evidence_ids})
    risk_score = round(100 * (1 - combined), 1)

    quality = [s for s in signals if s.kind == "quality"]
    penalty = sum(15 if s.code.startswith("identity.kyc") else 10 for s in quality)
    quality_score = float(max(0, 100 - penalty))

    opposing = [s for s in signals if s.direction == "opposing"]
    contradictions = []
    for o in opposing:
        for r in risk:
            if r.category == o.category:
                contradictions.append({"supporting": r.code, "opposing": o.code})

    missing = {m for o in outputs for m in o.missing_fields}
    verified_support = [s for s in risk if s.verification_state == "verified" or any(True for _ in s.evidence_ids)]
    if degraded or (missing and not risk):
        sufficiency = "low"
    elif risk and len(verified_support) == len(risk) and not missing:
        sufficiency = "high"
    else:
        sufficiency = "medium"

    categories = sorted({s.category for s in signals if s.kind in ("risk", "quality") or s.route_hint != "monitor"})
    if risk_score >= fpol["review_threshold"]:
        route = "human_review"
        priority = "urgent" if (risk_score >= fpol["urgent_threshold"] and len(independent_strong) >= 2) else "priority_review"
        action = max(risk, key=lambda s: weights.get(s.code, 0.3)).next_action
    elif risk_score >= fpol["verification_threshold"] or any(s.route_hint == "verification_needed" for s in signals) or degraded:
        route = "verification_needed"
        priority = "routine_review" if risk_score >= fpol["verification_threshold"] else "verification_needed"
        firsts = [s.next_action for s in signals if s.route_hint == "verification_needed"] or [s.next_action for s in risk]
        action = firsts[0] if firsts else "retry_degraded_agent"
        if degraded and not firsts:
            action = "retry_degraded_agent"
    else:
        route = "monitor"
        priority = "monitor"
        ctx_actions = [s.next_action for s in signals if s.kind == "context" and s.next_action != "none"]
        action = ctx_actions[0] if ctx_actions else "none"

    for s in opposing:
        rationale.append({"code": s.code, "agent": s.agent, "contribution": 0.0, "direction": "opposing",
                          "evidence_ids": s.evidence_ids})
    return FusionResult(
        risk_indicator_score=risk_score, data_quality_score=quality_score, evidence_sufficiency=sufficiency,
        route=route, priority=priority, recommended_next_action=action, categories=categories,
        rationale=rationale, contradictions=contradictions, degraded_agents=degraded,
    )
