"""Agent 1 - Identity & Entity Intelligence (deterministic).

KYC completeness against the policy's required-field matrix, staleness, expired documents,
candidate identity matches (never merged automatically), conflicting identifiers and screening
candidates against *authorised* lists (only synthetic lists exist in this build).
Missing data produces a quality task, never an accusation. Nationality is never used.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from rasd.agents.context import BatchContext, CustomerContext
from rasd.agents.types import AgentOutput, EvidenceSpec, Signal
from rasd.services.policy import AGENT_VERSIONS

PROFILE_FIELD_COLUMN = {"registration_number": "registration_number_hash"}


def field_state(profile: dict, field: str) -> str:
    prov = (profile.get("field_provenance") or {}).get(field) or {}
    if prov.get("state") in ("not_applicable", "unknown"):
        return prov["state"]
    value = profile.get(PROFILE_FIELD_COLUMN.get(field, field))
    if value is None or (isinstance(value, str) and not value.strip()):
        return "missing"
    return "present"


def run(ctx: BatchContext, c: CustomerContext) -> AgentOutput:
    out = AgentOutput(agent="identity", agent_version=AGENT_VERSIONS["identity"])
    pol = ctx.policy
    cust = c.customer
    p = c.profile
    now = ctx.as_of
    if p is None:
        out.status = "abstained"
        out.uncertainty = "high"
        out.missing_fields = ["profile"]
        out.signals.append(Signal(
            code="identity.profile_missing", agent="identity", kind="quality", category="data_quality",
            direction="neutral", route_hint="verification_needed", next_action="request_profile",
            missing=["profile"],
        ))
        out.recommended_next_action = "request_profile"
        return out

    profile_ev = EvidenceSpec(
        kind="kyc_profile", source_table="customer_profiles", source_record_id=str(p["id"]), source_version=p["version"],
        observed_at=p["effective_from"], summary_key="evidence.kyc_profile",
        params={"version": p["version"], "verification": p["verification_status"]},
        verification_status=p["verification_status"],
    )

    required = pol["required_fields"].get(cust["entity_type"], [])
    missing = [f for f in required if field_state(p, f) == "missing"]
    unknown = [f for f in required if field_state(p, f) == "unknown"]
    if missing:
        out.missing_fields.extend(missing)
        out.signals.append(Signal(
            code="identity.kyc_incomplete", agent="identity", kind="quality", category="data_quality",
            direction="neutral", route_hint="verification_needed", next_action="request_kyc_update",
            strength=min(1.0, 0.2 * len(missing)), params={"fields": missing}, missing=missing, evidence=[profile_ev],
        ))
    if unknown:
        out.notes.append(f"unknown_fields:{','.join(unknown)}")

    last_verified = p.get("last_verified_at")
    stale_days = pol["identity"]["kyc_stale_days"]
    if last_verified is None or last_verified < now - timedelta(days=stale_days):
        out.signals.append(Signal(
            code="identity.kyc_stale", agent="identity", kind="quality", category="data_quality", direction="neutral",
            route_hint="verification_needed", next_action="request_kyc_refresh",
            params={"last_verified_at": last_verified.isoformat() if last_verified else None, "threshold_days": stale_days},
            evidence=[profile_ev], missing=["kyc_refresh"],
        ))
    expiry = p.get("id_document_expiry")
    if expiry is not None and expiry < now.date():
        out.signals.append(Signal(
            code="identity.document_expired", agent="identity", kind="quality", category="data_quality",
            direction="neutral", route_hint="verification_needed", next_action="request_document_refresh",
            params={"expired_on": expiry.isoformat()}, evidence=[profile_ev], missing=["id_document"],
        ))

    for cand in c.candidates:
        other = cand["customer_b_id"] if cand["customer_a_id"] == cust["id"] else cand["customer_a_id"]
        ev = EvidenceSpec(
            kind="identity_candidate", source_table="identity_candidates", source_record_id=str(cand["id"]),
            observed_at=cand["created_at"], summary_key="evidence.identity_candidate",
            params={"score": cand["score"], "match_kind": cand["match_kind"], "fields": cand["matched_fields"],
                    "conflicts": cand["conflicts"]},
            data={"other_customer_id": str(other) if other else None},
        )
        if cand["status"] == "confirmed":
            continue  # resolved by a human; nothing to raise
        if cand["match_kind"] == "screening":
            if not ctx.screening_available:
                continue
            out.signals.append(Signal(
                code="identity.screening_candidate", agent="identity", kind="risk", category="compliance",
                direction="supporting", route_hint="human_review", next_action="review_screening_candidate",
                strength=0.8, confidence="low" if cand["score"] < 0.95 else "medium",
                params={"score": cand["score"], "list": (cand["matched_fields"] or [{}])[0].get("list") if cand["matched_fields"] else None},
                evidence=[ev],
            ))
        elif cand["match_kind"] == "identifier_conflict":
            out.signals.append(Signal(
                code="identity.conflicting_identifier", agent="identity", kind="risk", category="identity",
                direction="supporting", route_hint="verification_needed", next_action="verify_identifier",
                strength=0.5, params={"conflicts": cand["conflicts"]}, evidence=[ev, profile_ev],
                missing=["identifier_verification"],
            ))
        elif cand["match_kind"] == "exact_identifier":
            out.signals.append(Signal(
                code="identity.possible_duplicate_record", agent="identity", kind="quality", category="data_quality",
                direction="neutral", route_hint="verification_needed", next_action="review_identity_candidate",
                params={"score": cand["score"]}, evidence=[ev],
            ))
        else:
            out.signals.append(Signal(
                code="identity.candidate_match", agent="identity", kind="quality", category="identity",
                direction="neutral", route_hint="verification_needed", next_action="review_identity_candidate",
                confidence="low", params={"score": cand["score"]}, evidence=[ev],
            ))

    if not ctx.screening_available:
        out.status = "degraded"
        out.notes.append("screening_source_unavailable")
        out.signals.append(Signal(
            code="identity.screening_unavailable", agent="identity", kind="info", category="compliance",
            direction="neutral", route_hint="verification_needed", next_action="retry_when_source_available",
            params={}, missing=["screening_result"],
        ))
        out.missing_fields.append("screening_result")

    n_quality = sum(1 for s in out.signals if s.kind == "quality")
    out.uncertainty = "high" if (missing or out.status == "degraded") else ("medium" if n_quality else "low")
    actions = [s.next_action for s in out.signals]
    out.recommended_next_action = actions[0] if actions else "none"
    out.side_effects["profile_last_verified"] = last_verified.isoformat() if last_verified else None
    out.side_effects["checked_at"] = datetime.now(UTC).isoformat()
    return out
