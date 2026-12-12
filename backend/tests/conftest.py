"""Test fixtures. Integration tests run against a real PostgreSQL database (default: rasd_test on
localhost, override with the RASD_* URLs). Each test session creates its own uniquely named tenants and
users, so runs never collide with each other or with the demo tenants."""

from __future__ import annotations

import os
import tempfile
import uuid
from datetime import date

os.environ.setdefault("RASD_ENVIRONMENT", "test")
os.environ.setdefault("RASD_DATABASE_URL", "postgresql+psycopg://rasd_app:rasd_app_dev@localhost:5432/rasd_test")
os.environ.setdefault("RASD_MIGRATION_DATABASE_URL", "postgresql+psycopg://rasd_owner:rasd_owner_dev@localhost:5432/rasd_test")
os.environ.setdefault("RASD_EVAL_DATABASE_URL", "postgresql+psycopg://rasd_eval:rasd_eval_dev@localhost:5432/rasd_test")
os.environ.setdefault("RASD_LOGIN_RATE_LIMIT_PER_MINUTE", "100000")
os.environ.setdefault("RASD_RATE_LIMIT_PER_MINUTE", "1000000")
os.environ.setdefault("RASD_STORAGE_DIR", tempfile.mkdtemp(prefix="rasd-test-storage-"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASSWORD = "Rasd-Test-2026!q"
N_CUSTOMERS = 1200


def _db_available() -> bool:
    try:
        from sqlalchemy import create_engine, text

        with create_engine(os.environ["RASD_MIGRATION_DATABASE_URL"]).connect() as c:
            c.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001
        return False


DB_OK = _db_available()
needs_db = pytest.mark.skipif(not DB_OK, reason="PostgreSQL test database not reachable")


class World:
    def __init__(self) -> None:
        self.suffix = uuid.uuid4().hex[:6]
        self.prefix = f"t{self.suffix}_"
        self.tenant_a: uuid.UUID
        self.tenant_b: uuid.UUID

    def u(self, name: str, tenant: str = "a") -> str:
        return f"{self.prefix}{'' if tenant == 'a' else 'b_'}{name}"


@pytest.fixture(scope="session")
def world() -> World:
    if not DB_OK:
        pytest.skip("PostgreSQL test database not reachable")
    from rasd import cli
    from rasd.db import get_owner_engine, new_session
    from rasd.security.crypto import hash_password
    from rasd.services.analysis import run_analysis
    from rasd.services.identity_resolution import resolve
    from rasd.services.policy import active_policy, merged_config
    from rasd.simulation.generator import load

    cli.cmd_migrate(None)
    w = World()
    pw_hash = hash_password(PASSWORD)
    with get_owner_engine().begin() as conn:
        w.tenant_a = cli.create_tenant(conn, f"TA{w.suffix}".upper(), "Test Synthetic Bank", "بنك اختبار", synthetic=True)
        for u in cli.DEMO_USERS:
            cli.create_user(conn, w.tenant_a, *u, pw_hash, prefix=w.prefix)
        w.tenant_b = cli.create_tenant(conn, f"TB{w.suffix}".upper(), "Test Live Bank", "بنك حقيقي للاختبار", synthetic=False)
        for u in cli.DEMO_USERS[:6]:
            cli.create_user(conn, w.tenant_b, *u, pw_hash, prefix=w.prefix + "b_")
    load(w.tenant_a, seed=7, n_customers=N_CUSTOMERS, as_of=date(2026, 12, 1))
    db = new_session(w.tenant_a)
    try:
        resolve(db, w.tenant_a, None, merged_config(active_policy(db, w.tenant_a).config))
        db.commit()
        run_analysis(db, w.tenant_a, None, trigger="batch")
        db.commit()
    finally:
        db.close()
    return w


class Api:
    """A logged-in browser: cookie jar plus the CSRF header the SPA would send."""

    def __init__(self, client: TestClient, csrf: str | None):
        self.c = client
        self.csrf = csrf

    def _h(self, extra: dict | None = None) -> dict:
        h = {"X-CSRF-Token": self.csrf} if self.csrf else {}
        h.update(extra or {})
        return h

    def get(self, path: str, **kw):
        return self.c.get(f"/api/v1{path}", **kw)

    def post(self, path: str, json=None, headers=None, **kw):
        return self.c.post(f"/api/v1{path}", json=json, headers=self._h(headers), **kw)

    def put(self, path: str, json=None, headers=None):
        return self.c.put(f"/api/v1{path}", json=json, headers=self._h(headers))

    def patch(self, path: str, json=None, headers=None):
        return self.c.patch(f"/api/v1{path}", json=json, headers=self._h(headers))


@pytest.fixture(scope="session")
def app(world):
    """Depends on `world` so the schema exists before any request is served: the readiness
    endpoint reads alembic_version, which only exists once migrations have run."""
    from rasd.main import create_app

    return create_app()


@pytest.fixture(scope="session")
def login(app, world):
    cache: dict[str, Api] = {}

    def _login(username: str, fresh: bool = False) -> Api:
        if username in cache and not fresh:
            return cache[username]
        client = TestClient(app)
        r = client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
        assert r.status_code == 200, r.text
        api = Api(client, r.json()["csrf_token"])
        if not fresh:
            cache[username] = api
        return api

    return _login


def drain_jobs() -> int:
    from rasd.services import register_handlers
    from rasd.services.jobs import drain

    register_handlers()
    return drain()
