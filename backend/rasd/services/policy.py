"""Versioned analysis policy. Thresholds here are engineering proposals for the synthetic
environment; an institution must validate and approve its own values (section 7 / 19 of the spec)."""

from __future__ import annotations

import copy
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from rasd.models import Policy

ENGINE_VERSION = "1.0.0"
AGENT_VERSIONS = {"identity": "1.0.0", "relationship": "1.0.0", "behavior": "1.0.0", "fusion": "1.0.0"}

DEFAULT_POLICY: dict = {
    "required_fields": {
        "individual": ["name_en", "name_ar", "occupation", "income_range", "source_of_funds", "residency",
                        "registration_number", "id_document_expiry", "expected_monthly_volume"],
        "business": ["name_en", "name_ar", "industry", "expected_monthly_volume", "source_of_funds",
                      "registration_number", "residency"],
    },
    "identity": {"kyc_stale_days": 730, "candidate_min_similarity": 0.92, "screening_min_similarity": 0.9},
    "behavior": {
        "min_history_months": 4,
        "deviation_ratio": 3.0,
        "deviation_z": 4.0,
        "min_abs_increase": 4000,
        "context_tolerance": 0.35,
        "declared_ratio": 3.0,
    },
    "trade": {"amount_tolerance": 0.04, "unit_price_ratio": 2.5, "payment_grace_days": 45},
    "fusion": {
        "weights": {
            "behavior.unexplained_deviation": 0.65,
            "behavior.exceeds_declared_profile": 0.25,
            "trade.document_contradiction": 0.6,
            "trade.amount_mismatch": 0.45,
            "trade.price_anomaly": 0.4,
            "trade.third_party_payment": 0.45,
            "relationship.ownership_conflict": 0.6,
            "assets.conflicting_provider_records": 0.6,
            "identity.screening_candidate": 0.6,
            "identity.conflicting_identifier": 0.35,
        },
        "review_threshold": 55,
        "urgent_threshold": 85,
        "verification_threshold": 25,
    },
    "cases": {"sla_hours": 48, "auto_case_routes": ["human_review"], "committee_categories": [], "committee_quorum": 2},
    "verification": {"due_days": 5},
}


def default_policy() -> dict:
    return copy.deepcopy(DEFAULT_POLICY)


def active_policy(db: Session, tenant_id: uuid.UUID) -> Policy:
    pol = db.scalar(
        select(Policy).where(Policy.tenant_id == tenant_id, Policy.name == "fusion", Policy.status == "active")
        .order_by(Policy.version.desc()).limit(1)
    )
    if pol is None:
        pol = Policy(tenant_id=tenant_id, name="fusion", version=1, status="active", config=default_policy(),
                     change_reason="Initial engineering baseline (synthetic environment)")
        db.add(pol)
        db.flush()
    return pol


def merged_config(config: dict) -> dict:
    """Fill any missing keys from defaults so older policy versions keep working."""
    base = default_policy()

    def merge(dst: dict, src: dict) -> dict:
        for k, v in src.items():
            if isinstance(v, dict) and isinstance(dst.get(k), dict):
                merge(dst[k], v)
            else:
                dst[k] = v
        return dst

    return merge(base, config or {})
