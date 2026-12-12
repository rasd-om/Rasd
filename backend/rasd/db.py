"""Database engines and tenant-scoped sessions.

Tenant isolation is enforced twice: PostgreSQL row-level security (policies read the
transaction-local setting ``app.tenant_id``) and explicit service-layer filters. The setting is
re-applied at the start of *every* transaction on a session, so commits inside a request never
drop the tenant context, and a session without a tenant sees no tenant rows at all.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from rasd.config import get_settings


@lru_cache
def get_engine() -> Engine:
    s = get_settings()
    return create_engine(s.database_url, pool_pre_ping=True, pool_size=10, max_overflow=20, future=True)


@lru_cache
def get_owner_engine() -> Engine:
    return create_engine(get_settings().migration_database_url, pool_pre_ping=True, future=True)


@lru_cache
def get_eval_engine() -> Engine | None:
    url = get_settings().eval_database_url
    return create_engine(url, pool_pre_ping=True, future=True) if url else None


@lru_cache
def _factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False, future=True)


@event.listens_for(Session, "after_begin")
def _apply_tenant_context(session: Session, transaction, connection) -> None:  # noqa: ANN001
    tenant_id = session.info.get("tenant_id")
    user_id = session.info.get("user_id")
    connection.exec_driver_sql(
        "SELECT set_config('app.tenant_id', %s, true), set_config('app.user_id', %s, true)",
        (str(tenant_id) if tenant_id else "", str(user_id) if user_id else ""),
    )


def new_session(tenant_id: uuid.UUID | None = None, user_id: uuid.UUID | None = None) -> Session:
    session = _factory()()
    session.info["tenant_id"] = tenant_id
    session.info["user_id"] = user_id
    return session


def bind_tenant(session: Session, tenant_id: uuid.UUID, user_id: uuid.UUID | None = None) -> None:
    """Attach tenant context to an open session; takes effect for the current and later transactions."""
    session.info["tenant_id"] = tenant_id
    session.info["user_id"] = user_id
    if session.in_transaction():
        session.execute(
            text("SELECT set_config('app.tenant_id', :t, true), set_config('app.user_id', :u, true)"),
            {"t": str(tenant_id), "u": str(user_id) if user_id else ""},
        )


@contextmanager
def tenant_session(tenant_id: uuid.UUID, user_id: uuid.UUID | None = None) -> Iterator[Session]:
    session = new_session(tenant_id, user_id)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def system_session() -> Iterator[Session]:
    """Session without tenant context: only SECURITY DEFINER functions return data through it."""
    session = new_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
