"""Bulk loading of everything the agents need for a set of customers, in a handful of queries.
Full-batch and incremental analysis share this path (incremental = a batch of one)."""

from __future__ import annotations

import statistics
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session


def month_start(d: datetime | date) -> date:
    return date(d.year, d.month, 1)


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


@dataclass
class CustomerContext:
    customer: dict
    profile: dict | None
    monthly: dict[date, dict] = field(default_factory=dict)
    context_events: list[dict] = field(default_factory=list)
    baselines: list[dict] = field(default_factory=list)
    trades: list[dict] = field(default_factory=list)
    trade_payments: dict[uuid.UUID, list[dict]] = field(default_factory=dict)
    assets: list[dict] = field(default_factory=list)
    links: list[dict] = field(default_factory=list)
    candidates: list[dict] = field(default_factory=list)
    open_upstream_alerts: list[dict] = field(default_factory=list)


@dataclass
class PeerStats:
    seasonal_index: dict[str, dict[int, float]] = field(default_factory=dict)
    unit_price_median: dict[str, float] = field(default_factory=dict)


@dataclass
class BatchContext:
    tenant_id: uuid.UUID
    as_of: datetime
    current_month: date
    policy: dict
    policy_version: int
    customers: dict[uuid.UUID, CustomerContext]
    peers: PeerStats
    screening_available: bool
    sources: dict[uuid.UUID, dict]


def _rows(db: Session, sql: str, **params: Any) -> list[dict]:
    return [dict(r) for r in db.execute(text(sql), params).mappings().all()]


def analysis_as_of(tenant_settings: dict) -> datetime:
    raw = (tenant_settings or {}).get("analysis_as_of")
    if raw:
        return datetime.fromisoformat(raw).astimezone(UTC)
    return datetime.now(UTC)


def compute_peer_stats(db: Session, tenant_id: uuid.UUID, as_of: datetime) -> PeerStats:
    start = add_months(month_start(as_of), -13)
    rows = _rows(
        db,
        """
        SELECT p.industry, c.id AS customer_id, date_trunc('month', t.booked_at)::date AS m,
               sum(t.amount_base) AS cr
        FROM transactions t
        JOIN customers c ON c.id = t.customer_id AND c.tenant_id = t.tenant_id
        JOIN customer_profiles p ON p.customer_id = c.id AND p.version = c.current_profile_version AND p.tenant_id = c.tenant_id
        WHERE t.tenant_id = :t AND c.entity_type = 'business' AND t.direction = 'credit'
          AND t.reversal_of IS NULL AND t.booked_at >= :start AND t.booked_at < :end AND p.industry IS NOT NULL
        GROUP BY 1, 2, 3
        """,
        t=tenant_id, start=start, end=as_of,
    )
    per_customer: dict[tuple[str, uuid.UUID], dict[int, float]] = defaultdict(dict)
    for r in rows:
        per_customer[(r["industry"], r["customer_id"])][r["m"].month] = float(r["cr"])
    by_industry: dict[str, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    counts: dict[str, int] = defaultdict(int)
    for (industry, _cid), months in per_customer.items():
        if len(months) < 10:
            continue
        mean = statistics.fmean(months.values()) or 1.0
        counts[industry] += 1
        for moy, v in months.items():
            by_industry[industry][moy].append(v / mean)
    seasonal = {}
    for industry, moys in by_industry.items():
        if counts[industry] < 20:
            continue
        seasonal[industry] = {moy: max(0.2, min(5.0, statistics.median(vals))) for moy, vals in moys.items()}
    prices = _rows(
        db,
        """
        SELECT goods_category, percentile_cont(0.5) WITHIN GROUP (ORDER BY declared_amount_base / quantity) AS med,
               count(*) AS n
        FROM trade_records WHERE tenant_id = :t AND quantity > 0 GROUP BY goods_category
        """,
        t=tenant_id,
    )
    return PeerStats(
        seasonal_index=seasonal,
        unit_price_median={r["goods_category"]: float(r["med"]) for r in prices if r["n"] >= 20},
    )


def load_batch(
    db: Session,
    tenant_id: uuid.UUID,
    customer_ids: list[uuid.UUID],
    *,
    as_of: datetime,
    policy: dict,
    policy_version: int,
    peers: PeerStats,
) -> BatchContext:
    ids = list(customer_ids)
    current_month = month_start(as_of - timedelta(days=1))
    hist_start = add_months(current_month, -12)

    customers = {
        r["id"]: CustomerContext(customer=r, profile=None)
        for r in _rows(
            db,
            """SELECT id, external_id, entity_id, entity_type, onboarding_at, display_name, display_name_ar, branch_code,
                      current_profile_version, status FROM customers WHERE tenant_id = :t AND id = ANY(:ids)""",
            t=tenant_id, ids=ids,
        )
    }
    for r in _rows(
        db,
        """SELECT p.* FROM customer_profiles p JOIN customers c ON c.id = p.customer_id AND c.tenant_id = p.tenant_id
           AND p.version = c.current_profile_version WHERE p.tenant_id = :t AND p.customer_id = ANY(:ids)""",
        t=tenant_id, ids=ids,
    ):
        customers[r["customer_id"]].profile = r

    for r in _rows(
        db,
        """
        SELECT t.customer_id, date_trunc('month', t.booked_at)::date AS m,
               coalesce(sum(t.amount_base) FILTER (WHERE t.direction = 'credit'), 0) AS credits,
               coalesce(sum(t.amount_base) FILTER (WHERE t.direction = 'debit'), 0) AS debits,
               count(*) AS n,
               coalesce(sum(t.amount_base) FILTER (WHERE t.direction = 'credit' AND t.channel = 'branch_cash'), 0) AS cash_credits,
               max(t.amount_base) AS max_amount
        FROM transactions t
        WHERE t.tenant_id = :t AND t.customer_id = ANY(:ids) AND t.booked_at >= :start AND t.booked_at < :end
          AND t.reversal_of IS NULL
          AND NOT EXISTS (SELECT 1 FROM transactions r WHERE r.tenant_id = t.tenant_id AND r.reversal_of = t.id)
        GROUP BY 1, 2
        """,
        t=tenant_id, ids=ids, start=hist_start, end=add_months(current_month, 1),
    ):
        customers[r["customer_id"]].monthly[r["m"]] = {
            "credits": float(r["credits"]), "debits": float(r["debits"]), "n": int(r["n"]),
            "cash_credits": float(r["cash_credits"]), "max_amount": float(r["max_amount"] or 0),
        }

    for r in _rows(db, "SELECT * FROM context_events WHERE tenant_id = :t AND customer_id = ANY(:ids)", t=tenant_id, ids=ids):
        customers[r["customer_id"]].context_events.append(r)
    for r in _rows(
        db,
        "SELECT * FROM behavior_snapshots WHERE tenant_id = :t AND customer_id = ANY(:ids) AND status IN ('active','proposed')",
        t=tenant_id, ids=ids,
    ):
        customers[r["customer_id"]].baselines.append(r)

    trades = _rows(
        db,
        """SELECT tr.*, cp.display_name AS cp_name, cp.verified_status AS cp_verified, cp.entity_id AS cp_entity_id,
                  di.checksum AS invoice_checksum, ds.checksum AS shipment_checksum
           FROM trade_records tr
           LEFT JOIN counterparties cp ON cp.id = tr.counterparty_id AND cp.tenant_id = tr.tenant_id
           LEFT JOIN documents di ON di.id = tr.invoice_document_id AND di.tenant_id = tr.tenant_id
           LEFT JOIN documents ds ON ds.id = tr.shipment_document_id AND ds.tenant_id = tr.tenant_id
           WHERE tr.tenant_id = :t AND tr.customer_id = ANY(:ids)""",
        t=tenant_id, ids=ids,
    )
    trade_ids = [t["id"] for t in trades]
    for t in trades:
        customers[t["customer_id"]].trades.append(t)
    if trade_ids:
        for r in _rows(
            db,
            """SELECT tp.trade_record_id, tp.match_type, tx.id AS transaction_id, tx.amount_base, tx.amount, tx.currency,
                      tx.booked_at, tx.counterparty_id, tx.direction, tr.customer_id
               FROM trade_payments tp JOIN transactions tx ON tx.id = tp.transaction_id AND tx.tenant_id = tp.tenant_id
               JOIN trade_records tr ON tr.id = tp.trade_record_id AND tr.tenant_id = tp.tenant_id
               WHERE tp.tenant_id = :t AND tp.trade_record_id = ANY(:ids)""",
            t=tenant_id, ids=trade_ids,
        ):
            customers[r["customer_id"]].trade_payments.setdefault(r["trade_record_id"], []).append(r)

    for r in _rows(db, "SELECT * FROM digital_asset_events WHERE tenant_id = :t AND customer_id = ANY(:ids)", t=tenant_id, ids=ids):
        customers[r["customer_id"]].assets.append(r)

    entity_to_customer = {c.customer["entity_id"]: cid for cid, c in customers.items() if c.customer["entity_id"]}
    if entity_to_customer:
        for r in _rows(
            db,
            """SELECT l.*, es.canonical_name AS src_name, ed.canonical_name AS dst_name, es.entity_type AS src_type,
                      ed.entity_type AS dst_type
               FROM entity_links l
               JOIN entities es ON es.id = l.src_entity_id AND es.tenant_id = l.tenant_id
               JOIN entities ed ON ed.id = l.dst_entity_id AND ed.tenant_id = l.tenant_id
               WHERE l.tenant_id = :t AND (l.src_entity_id = ANY(:e) OR l.dst_entity_id = ANY(:e))""",
            t=tenant_id, e=list(entity_to_customer),
        ):
            for eid in (r["src_entity_id"], r["dst_entity_id"]):
                if eid in entity_to_customer:
                    customers[entity_to_customer[eid]].links.append(r)
    for r in _rows(
        db,
        """SELECT * FROM identity_candidates WHERE tenant_id = :t AND status IN ('pending','verification_requested','confirmed')
           AND (customer_a_id = ANY(:ids) OR customer_b_id = ANY(:ids))""",
        t=tenant_id, ids=ids,
    ):
        for cid in (r["customer_a_id"], r["customer_b_id"]):
            if cid in customers:
                customers[cid].candidates.append(r)
    for r in _rows(
        db,
        "SELECT id, customer_id, upstream_alert_id, category FROM alerts WHERE tenant_id = :t AND customer_id = ANY(:ids) "
        "AND source = 'upstream' AND status <> 'closed'",
        t=tenant_id, ids=ids,
    ):
        customers[r["customer_id"]].open_upstream_alerts.append(r)

    sources = {r["id"]: r for r in _rows(db, "SELECT id, code, kind, available, authorized, is_synthetic FROM sources WHERE tenant_id = :t", t=tenant_id)}
    screening = [s for s in sources.values() if s["kind"] == "screening_list"]
    screening_available = bool(screening) and all(s["available"] for s in screening)

    return BatchContext(
        tenant_id=tenant_id, as_of=as_of, current_month=current_month, policy=policy, policy_version=policy_version,
        customers=customers, peers=peers, screening_available=screening_available, sources=sources,
    )


def top_transactions(db: Session, tenant_id: uuid.UUID, customer_id: uuid.UUID, month: date, limit: int = 10) -> list[dict]:
    return _rows(
        db,
        """SELECT t.id, t.external_id, t.booked_at, t.amount_base, t.amount, t.currency, t.channel, t.direction,
                  cp.display_name AS counterparty
           FROM transactions t LEFT JOIN counterparties cp ON cp.id = t.counterparty_id AND cp.tenant_id = t.tenant_id
           WHERE t.tenant_id = :t AND t.customer_id = :c AND t.booked_at >= :s AND t.booked_at < :e AND t.direction = 'credit'
           ORDER BY t.amount_base DESC LIMIT :l""",
        t=tenant_id, c=customer_id, s=month, e=add_months(month, 1), l=limit,
    )
