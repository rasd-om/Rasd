"""Durable job queue on PostgreSQL (SKIP LOCKED) with retries, idempotency and a dead-letter state.

Jobs are inserted in the same transaction as the change that causes them, which gives
transactional-outbox semantics without a second broker. See docs/adr/0002-job-queue.md.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
import time
import traceback
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from rasd.config import get_settings
from rasd.db import new_session, system_session
from rasd.models import Job

log = logging.getLogger("rasd.jobs")

Handler = Callable[[Session, Job], dict | None]
HANDLERS: dict[str, Handler] = {}


class RetryableError(Exception):
    pass


def handler(kind: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        HANDLERS[kind] = fn
        return fn

    return deco


def enqueue(
    db: Session,
    tenant_id: uuid.UUID,
    kind: str,
    payload: dict | None = None,
    *,
    idempotency_key: str | None = None,
    priority: int = 100,
    created_by: uuid.UUID | None = None,
    run_after: datetime | None = None,
    max_attempts: int = 3,
) -> uuid.UUID:
    """Insert a job; with an idempotency key a repeated enqueue returns the existing job."""
    values = dict(
        id=uuid.uuid4(), tenant_id=tenant_id, kind=kind, payload=payload or {}, status="queued", priority=priority,
        idempotency_key=idempotency_key, created_by=created_by, run_after=run_after or datetime.now(UTC),
        max_attempts=max_attempts, attempts=0, progress={}, result={},
    )
    stmt = insert(Job).values(**values)
    if idempotency_key:
        stmt = stmt.on_conflict_do_nothing(constraint="uq_jobs_idempotency")
    db.execute(stmt)
    if idempotency_key:
        existing = db.scalar(select(Job.id).where(Job.tenant_id == tenant_id, Job.idempotency_key == idempotency_key))
        return existing or values["id"]
    return values["id"]


def set_progress(db: Session, job_id: uuid.UUID | None, **progress) -> None:
    """Progress is written through a separate short transaction so the UI can poll real status."""
    if job_id is None:
        return
    tenant_id = db.info.get("tenant_id")
    s = new_session(tenant_id)
    try:
        s.execute(text("UPDATE jobs SET progress = progress || CAST(:p AS jsonb), updated_at = now() WHERE id = :id"),
                  {"p": __import__("json").dumps(progress, default=str), "id": job_id})
        s.commit()
    finally:
        s.close()


def _worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{threading.get_ident() % 10000}"


def process_one(worker_id: str | None = None) -> bool:
    """Claim and run one job. Returns False when the queue is empty."""
    worker_id = worker_id or _worker_id()
    with system_session() as sys:
        claimed = sys.execute(text("SELECT * FROM rasd_claim_job(:w)"), {"w": worker_id}).first()
    if not claimed:
        return False
    job_id, tenant_id = claimed
    session = new_session(tenant_id)
    try:
        job = session.get(Job, job_id)
        fn = HANDLERS.get(job.kind)
        if fn is None:
            raise RuntimeError(f"No handler registered for job kind {job.kind}")
        started = time.perf_counter()
        result = fn(session, job) or {}
        session.flush()
        job = session.get(Job, job_id)
        job.status = "succeeded"
        job.finished_at = datetime.now(UTC)
        job.result = {**result, "duration_ms": round((time.perf_counter() - started) * 1000, 1)}
        job.locked_by = None
        session.commit()
        return True
    except Exception as exc:  # noqa: BLE001 - every failure must be recorded on the job
        session.rollback()
        log.exception("job %s failed", job_id)
        fail = new_session(tenant_id)
        try:
            job = fail.get(Job, job_id)
            job.last_error = f"{type(exc).__name__}: {exc}"[:4000] + "\n" + traceback.format_exc()[-3000:]
            job.locked_by = None
            if job.attempts >= job.max_attempts:
                job.status = "dead"  # dead-letter: visible in System Health, retryable by authorised users
                job.finished_at = datetime.now(UTC)
            else:
                job.status = "queued"
                job.run_after = datetime.now(UTC) + timedelta(seconds=min(300, 5 * 2 ** job.attempts))
            fail.commit()
        finally:
            fail.close()
        return True
    finally:
        session.close()


def drain(max_jobs: int = 10_000) -> int:
    """Run queued jobs until the queue is empty (used by tests and CLI)."""
    n = 0
    while n < max_jobs and process_one():
        n += 1
    return n


def schedule_periodic() -> None:
    """Enqueue periodic maintenance (SLA checks) for each active tenant, at most once per 5 minutes."""
    bucket = datetime.now(UTC).strftime("%Y%m%d%H") + f"{datetime.now(UTC).minute // 5:02d}"
    with system_session() as sys:
        tenants = sys.execute(text("SELECT id FROM rasd_active_tenants()")).scalars().all()
    for tid in tenants:
        s = new_session(tid)
        try:
            enqueue(s, tid, "sla.check", {}, idempotency_key=f"sla.check:{bucket}", priority=50)
            s.commit()
        finally:
            s.close()


def run_worker(stop: threading.Event | None = None) -> None:
    from rasd.services import register_handlers

    register_handlers()
    settings = get_settings()
    worker_id = _worker_id()
    log.info("worker %s started", worker_id)
    last_periodic = 0.0
    while not (stop and stop.is_set()):
        if time.monotonic() - last_periodic > 60:
            try:
                schedule_periodic()
            except Exception:  # noqa: BLE001
                log.exception("periodic scheduling failed")
            last_periodic = time.monotonic()
        try:
            busy = process_one(worker_id)
        except Exception:  # noqa: BLE001
            log.exception("worker loop error")
            busy = False
        if not busy:
            time.sleep(settings.worker_poll_seconds)
