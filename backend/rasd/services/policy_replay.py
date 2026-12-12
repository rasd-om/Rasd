"""Policy replay: evaluate a proposed policy version against the active one on the same stored
data without persisting anything, so approvers can see how routing would change before activation."""

from __future__ import annotations

import uuid
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from rasd.agents.context import analysis_as_of, compute_peer_stats, load_batch
from rasd.agents.fusion import fuse
from rasd.models import Customer, Policy, Tenant
from rasd.services.analysis import _run_agents
from rasd.services.policy import active_policy, merged_config


def _routes(db: Session, tenant_id: uuid.UUID, ids: list[uuid.UUID], config: dict, version: int, peers, as_of) -> dict:
    out = {}
    for i in range(0, len(ids), 500):
        ctx = load_batch(db, tenant_id, ids[i : i + 500], as_of=as_of, policy=config, policy_version=version, peers=peers)
        for cid in ctx.customers:
            outputs = _run_agents(ctx, cid)
            for o in outputs:
                for s in o.signals:
                    s.evidence_ids = [str(e.evidence_id(tenant_id)) for e in s.evidence]
            out[cid] = fuse(outputs, config).route
    return out


def replay(db: Session, tenant_id: uuid.UUID, draft: Policy, sample: int = 5000) -> dict:
    tenant = db.get(Tenant, tenant_id)
    as_of = analysis_as_of(tenant.settings)
    current = active_policy(db, tenant_id)
    ids = list(db.scalars(select(Customer.id).where(Customer.tenant_id == tenant_id).order_by(Customer.id).limit(sample)))
    peers = compute_peer_stats(db, tenant_id, as_of)
    a = _routes(db, tenant_id, ids, merged_config(current.config), current.version, peers, as_of)
    b = _routes(db, tenant_id, ids, merged_config(draft.config), draft.version, peers, as_of)
    transitions = Counter(f"{a[c]}->{b[c]}" for c in ids)
    changed = [c for c in ids if a[c] != b[c]]
    ext = dict(db.execute(select(Customer.id, Customer.external_id).where(Customer.id.in_(changed[:50]))).all()) if changed else {}
    return {"sample": len(ids), "changed": len(changed), "transitions": dict(transitions),
            "active_version": current.version, "draft_version": draft.version,
            "examples": [{"customer_id": str(c), "external_id": ext.get(c), "from": a[c], "to": b[c]} for c in changed[:50]],
            "note": "Replay compares routing only on stored data; it does not use evaluation labels."}
