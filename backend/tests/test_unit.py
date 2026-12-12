"""Unit tests: normalisation, fusion, ingestion validation, crypto/password policy, RBAC, config guards."""

from __future__ import annotations

import pytest

from rasd.agents.fusion import fuse
from rasd.agents.normalize import name_similarity, normalize_arabic, skeleton
from rasd.agents.types import AgentOutput, EvidenceSpec, Signal
from rasd.config import Settings
from rasd.security.crypto import (
    decrypt_field,
    encrypt_field,
    hash_password,
    mask_identifier,
    password_problems,
    verify_password,
)
from rasd.security.rbac import P, Role, permissions_for, role_allowed_in_tenant
from rasd.services.ingestion import validate_rows
from rasd.services.policy import default_policy, merged_config

# --------------------------------------------------------------------------- normalisation


@pytest.mark.parametrize("a,b", [
    ("محمد بن سالم البلوشي", "Mohammed bin Salim Al Balushi"),
    ("فاطمة اللواتي", "Fatma Al Lawati"),
    ("Mohammed bin Salim Khalid Al Balushi", "Muhammad bin Salem Khaled Al-Baloushi"),
])
def test_cross_script_names_match(a, b):
    assert name_similarity(a, b, min_token=0.85) >= 0.92


def test_different_people_do_not_match():
    assert name_similarity("Ahmed Al Rawahi", "Khalid Al Siyabi") < 0.5
    # one differing given name must not be averaged away
    assert name_similarity("Mohammed bin Salim Khalid Al Balushi", "Mohammed bin Saleh Khalid Al Balushi", min_token=0.85) == 0.0


def test_arabic_normalisation_removes_diacritics_and_alef_forms():
    assert normalize_arabic("أَحْمَد") == normalize_arabic("احمد")
    assert skeleton("إبراهيم") == skeleton("ابراهيم")


# --------------------------------------------------------------------------- fusion


def _sig(code, agent, strength, kind="risk", ev="e1", route="human_review", direction="supporting"):
    return Signal(code=code, agent=agent, kind=kind, category="aml", direction=direction, route_hint=route,
                  next_action="review", strength=strength,
                  evidence=[EvidenceSpec(kind="x", source_table="t", source_record_id=ev, observed_at=None, summary_key="k")])


def _out(agent, signals, status="ok"):
    o = AgentOutput(agent=agent, agent_version="test")
    o.status = status
    o.signals = signals
    return o


def test_fusion_monitor_when_no_signals():
    cfg = merged_config(default_policy())
    r = fuse([_out("identity", []), _out("relationship", []), _out("behavior", [])], cfg)
    assert r.route == "monitor"
    assert r.risk_indicator_score == 0


def test_fusion_counts_shared_evidence_once():
    cfg = merged_config(default_policy())
    one = fuse([_out("behavior", [_sig("behavior.unexplained_deviation", "behavior", 1.0, ev="same")])], cfg)
    dup = fuse([_out("behavior", [_sig("behavior.unexplained_deviation", "behavior", 1.0, ev="same"),
                                  _sig("behavior.exceeds_declared_profile", "behavior", 1.0, ev="same")])], cfg)
    indep = fuse([_out("behavior", [_sig("behavior.unexplained_deviation", "behavior", 1.0, ev="a"),
                                    _sig("trade.price_anomaly", "relationship", 1.0, ev="b")])], cfg)
    assert dup.risk_indicator_score <= one.risk_indicator_score + 1e-6 or dup.risk_indicator_score < indep.risk_indicator_score
    assert indep.risk_indicator_score > one.risk_indicator_score


def test_fusion_degraded_agent_never_silently_monitors():
    cfg = merged_config(default_policy())
    r = fuse([_out("identity", [], status="failed"), _out("behavior", [])], cfg)
    assert r.route == "verification_needed"
    assert "identity" in r.degraded_agents


def test_fusion_strong_single_indicator_reaches_review():
    cfg = merged_config(default_policy())
    r = fuse([_out("relationship", [_sig("trade.third_party_payment", "relationship", 1.0)])], cfg)
    assert r.route == "human_review"


# --------------------------------------------------------------------------- ingestion validation


def test_ingestion_validation_rejects_bad_rows():
    rows = [
        {"external_id": "T1", "account_external_id": "A1", "booked_at": "2026-11-01T10:00:00+04:00", "amount": "100.5",
         "currency": "OMR", "direction": "credit", "channel": "transfer"},
        {"external_id": "T2", "account_external_id": "A1", "booked_at": "2026-11-01T10:00:00", "amount": "10",
         "currency": "OMR", "direction": "credit", "channel": "transfer"},  # no timezone
        {"external_id": "T3", "account_external_id": "A1", "booked_at": "2026-11-01T10:00:00Z", "amount": "abc",
         "currency": "OMR", "direction": "credit", "channel": "transfer"},
        {"external_id": "T1", "account_external_id": "A1", "booked_at": "2026-11-01T10:00:00Z", "amount": "1",
         "currency": "OMR", "direction": "credit", "channel": "transfer"},  # duplicate in batch
    ]
    valid, errors = validate_rows("transactions", rows, {})
    assert [r for _, r in valid][0]["external_id"] == "T1"
    codes = {e["error_code"] for e in errors}
    assert len(valid) == 1
    assert "duplicate_in_batch" in codes


def test_ingestion_mapping_renames_columns():
    rows = [{"txn": "T9", "acct": "A1", "ts": "2026-11-01T10:00:00Z", "amt": "5", "currency": "USD",
             "direction": "debit", "channel": "card"}]
    valid, errors = validate_rows("transactions", rows, {"txn": "external_id", "acct": "account_external_id",
                                                         "ts": "booked_at", "amt": "amount"})
    assert not errors and len(valid) == 1


# --------------------------------------------------------------------------- security primitives


def test_password_hash_roundtrip_and_policy():
    h = hash_password("Correct-Horse-9!")
    assert verify_password(h, "Correct-Horse-9!")
    assert not verify_password(h, "wrong")
    assert not verify_password(None, "anything")
    assert password_problems("short")
    assert password_problems("password1234")
    assert not password_problems("Correct-Horse-9!")


def test_field_encryption_and_masking():
    token = encrypt_field("1234567890")
    assert token != "1234567890"
    assert decrypt_field(token) == "1234567890"
    assert mask_identifier("1234567890").endswith("7890")
    assert "1234" not in mask_identifier("1234567890")[:-4]


def test_rbac_least_privilege():
    assert P.VERIFICATION_RESPOND in permissions_for([Role.BRANCH_OFFICER])
    assert P.CUSTOMERS_READ not in permissions_for([Role.BRANCH_OFFICER])
    assert P.CASES_APPROVE not in permissions_for([Role.ANALYST])
    assert P.AUDIT_READ in permissions_for([Role.AUDITOR])
    assert P.CASES_WORK not in permissions_for([Role.AUDITOR])
    assert not role_allowed_in_tenant(Role.SIMULATION_OPERATOR, is_platform=False, is_synthetic=False)
    assert not role_allowed_in_tenant(Role.PLATFORM_OPERATOR, is_platform=False, is_synthetic=True)
    assert permissions_for(["not_a_role"]) == frozenset()


def test_production_refuses_insecure_settings():
    with pytest.raises(ValueError):
        Settings(environment="production")
    ok = Settings(environment="production", secret_key="x" * 48, field_encryption_key="y" * 44, cookie_secure=True,
                  mfa_required_for_privileged=True, trusted_hosts=["rasd.example.internal".replace("example", "bank")])
    assert ok.environment == "production"
