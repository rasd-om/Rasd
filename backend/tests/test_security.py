"""Integration tests for authentication, CSRF, tenant isolation (RLS), role separation and audit integrity."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.conftest import PASSWORD, needs_db

pytestmark = needs_db


def test_health_endpoints(app):
    c = TestClient(app)
    assert c.get("/api/v1/health/live").json() == {"status": "ok"}
    r = c.get("/api/v1/health/ready")
    assert r.status_code == 200 and r.json()["checks"]["database"] == "ok"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert "X-Request-ID" in r.headers


def test_unauthenticated_requests_are_rejected(app, world):
    c = TestClient(app)
    r = c.get("/api/v1/customers")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthenticated"


def test_login_failure_is_generic_and_lockout_applies(app, world):
    c = TestClient(app)
    unknown = c.post("/api/v1/auth/login", json={"username": "nobody-" + uuid.uuid4().hex, "password": "x"})
    wrong = c.post("/api/v1/auth/login", json={"username": world.u("analyst2"), "password": "wrong-password"})
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json()["error"]["message"] == wrong.json()["error"]["message"]
    # lock a throwaway account: auditor of tenant A
    user = world.u("auditor1")
    for _ in range(5):
        c.post("/api/v1/auth/login", json={"username": user, "password": "wrong-password"})
    locked = c.post("/api/v1/auth/login", json={"username": user, "password": PASSWORD})
    assert locked.status_code == 423
    # an admin unlocks it (audited)
    from tests.conftest import Api

    admin_c = TestClient(app)
    r = admin_c.post("/api/v1/auth/login", json={"username": world.u("admin"), "password": PASSWORD})
    admin = Api(admin_c, r.json()["csrf_token"])
    uid = next(u["id"] for u in admin.get("/users").json() if u["username"] == user)
    assert admin.patch(f"/users/{uid}", json={"unlock": True, "reason": "test unlock after lockout"}).status_code == 200
    assert c.post("/api/v1/auth/login", json={"username": user, "password": PASSWORD}).status_code == 200


def test_csrf_required_for_state_changes(login, world):
    api = login(world.u("manager1"))
    r = api.c.post("/api/v1/notifications/read", json=[])  # no CSRF header
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
    r = api.c.post("/api/v1/notifications/read", json=[], headers={"X-CSRF-Token": "forged"})
    assert r.status_code == 403
    assert api.post("/notifications/read", json=[]).status_code == 200


def test_logout_revokes_session(login, world):
    api = login(world.u("analyst2"), fresh=True)
    assert api.get("/auth/me").status_code == 200
    assert api.post("/auth/logout").status_code == 200
    api.c.cookies.clear()
    assert api.get("/auth/me").status_code == 401


def test_rls_blocks_rows_without_tenant_context(world):
    from rasd.db import new_session

    s = new_session()  # no tenant bound
    try:
        assert s.execute(text("SELECT count(*) FROM customers")).scalar() == 0
        assert s.execute(text("SELECT count(*) FROM cases")).scalar() == 0
    finally:
        s.close()
    s = new_session(world.tenant_b)
    try:
        # tenant B context cannot see tenant A rows even with an explicit filter
        n = s.execute(text("SELECT count(*) FROM customers WHERE tenant_id = :t"), {"t": world.tenant_a}).scalar()
        assert n == 0
    finally:
        s.close()


def test_runtime_role_cannot_read_labels_or_rewrite_audit(world):
    from sqlalchemy.exc import ProgrammingError

    from rasd.db import new_session

    s = new_session(world.tenant_a)
    try:
        with pytest.raises(ProgrammingError):
            s.execute(text("SELECT * FROM evaluation.scenario_labels LIMIT 1"))
        s.rollback()
        with pytest.raises(ProgrammingError):
            s.execute(text("DELETE FROM audit_events"))
        s.rollback()
        with pytest.raises(ProgrammingError):
            s.execute(text("UPDATE audit_events SET reason = 'tampered'"))
        s.rollback()
    finally:
        s.close()


def test_cross_tenant_access_returns_not_found(login, world):
    a = login(world.u("manager1"))
    b = login(world.u("manager1", "b"))
    cid = a.get("/customers?limit=1").json()["items"][0]["id"]
    assert a.get(f"/customers/{cid}").status_code == 200
    assert b.get(f"/customers/{cid}").status_code == 404
    case = a.get("/cases?limit=1").json()["items"][0]
    assert b.get(f"/cases/{case['id']}").status_code == 404


def test_role_separation(login, world):
    branch = login(world.u("branch1"))
    assert branch.get("/customers").status_code == 403
    assert branch.get("/cases").status_code == 403
    auditor = login(world.u("auditor1"), fresh=True)
    assert auditor.get("/audit?limit=5").status_code == 200
    assert auditor.get("/customers").status_code == 403
    analyst = login(world.u("analyst1"))
    assert analyst.get("/audit").status_code == 403
    assert analyst.get("/users").status_code == 403
    # analysts only see cases assigned to them
    listed = analyst.get("/cases?limit=200").json()
    assert all(c["owner_id"] == analyst.get("/auth/me").json()["id"] for c in listed["items"])


def test_admin_cannot_grant_own_roles_or_platform_roles(login, world):
    admin = login(world.u("admin"))
    me = admin.get("/auth/me").json()
    r = admin.patch(f"/users/{me['id']}", json={"roles": ["compliance_manager"], "reason": "self escalation attempt"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "self_grant"
    r = admin.post("/users", json={"username": f"{world.prefix}evil", "display_name": "Evil", "roles": ["platform_operator"],
                                   "reason": "should be refused"})
    assert r.status_code == 422


def test_simulation_lab_is_synthetic_only(login, world):
    b = login(world.u("manager1", "b"))
    r = b.get("/simulation/runs")
    assert r.status_code in (403,)


def test_pii_reveal_requires_permission_and_reason(login, world):
    analyst = login(world.u("analyst1"))
    manager = login(world.u("manager1"))
    cid = manager.get("/customers?limit=1").json()["items"][0]["id"]
    detail = manager.get(f"/customers/{cid}").json()
    masked = detail["profile"]["registration_number_masked"]
    assert masked is None or "*" in masked or "•" in masked
    assert analyst.post(f"/customers/{cid}/reveal", json={"field": "registration_number", "reason": "needed for test"}).status_code == 403
    r = manager.post(f"/customers/{cid}/reveal", json={"field": "registration_number", "reason": "verify identity for test"})
    assert r.status_code in (200, 404)
    if r.status_code == 200:
        audit = login(world.u("auditor1"), fresh=True).get(f"/audit?action=pii.reveal&resource_id={cid}").json()
        assert audit["total"] >= 1


def test_audit_chain_verifies(login, world):
    auditor = login(world.u("auditor1"), fresh=True)
    r = auditor.post("/audit/verify-chain")
    assert r.status_code == 200
    assert r.json()["intact"] is True and r.json()["checked"] > 0


def test_rate_limit_returns_429(app, monkeypatch):
    from rasd.api import ratelimit
    from rasd.config import get_settings

    monkeypatch.setattr(get_settings(), "login_rate_limit_per_minute", 3)
    ratelimit.limiter().reset()
    c = TestClient(app)
    codes = [c.post("/api/v1/auth/login", json={"username": "x", "password": "y"}).status_code for _ in range(5)]
    assert 429 in codes
    assert c.post("/api/v1/auth/login", json={"username": "x", "password": "y"}).headers.get("Retry-After")
    ratelimit.limiter().reset()


def test_mfa_enrolment_and_verification(app, login, world):
    import pyotp

    api = login(world.u("senior1"), fresh=True)
    setup = api.post("/auth/mfa/setup").json()
    totp = pyotp.TOTP(setup["secret"])
    assert api.post("/auth/mfa/enable", json={"code": "000000" if totp.now() != "000000" else "111111"}).status_code == 401
    r = api.post("/auth/mfa/enable", json={"code": totp.now()})
    assert r.status_code == 200
    # a new login now requires the second factor before any data access
    c = TestClient(app)
    lr = c.post("/api/v1/auth/login", json={"username": world.u("senior1"), "password": PASSWORD})
    assert lr.json()["mfa_required"] is True
    assert c.get("/api/v1/customers").status_code == 401
    v = c.post("/api/v1/auth/mfa/verify", json={"code": totp.now()}, headers={"X-CSRF-Token": lr.json()["csrf_token"]})
    assert v.status_code == 200
    assert c.get("/api/v1/customers?limit=1").status_code == 200
