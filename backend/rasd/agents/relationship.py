"""Agent 2 - Relationship & Network Intelligence, with the TBML and digital-asset evidence adapters.

Shared relationships alone never prove wrongdoing; unknown ownership is shown as unknown (not zero);
volume growth of a trading business is never a signal on its own; asset type is never a signal.
The same source record reached through several paths is counted once (evidence ids are
deterministic per source record and fusion de-duplicates on them).
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import timedelta

from rasd.agents.context import BatchContext, CustomerContext
from rasd.agents.types import AgentOutput, EvidenceSpec, Signal
from rasd.services.policy import AGENT_VERSIONS


def _trade_ev(t: dict) -> EvidenceSpec:
    return EvidenceSpec(
        kind="trade_record", source_table="trade_records", source_record_id=str(t["id"]),
        observed_at=t["created_at"], summary_key="evidence.trade_record",
        params={"invoice_ref": t["invoice_ref"], "shipment_ref": t["shipment_ref"],
                "declared_amount": str(t["declared_amount"]), "currency": t["currency"], "goods": t["goods_category"]},
    )


def _ownership(ctx: BatchContext, c: CustomerContext, out: AgentOutput) -> None:
    today = ctx.as_of.date()
    entity_id = c.customer["entity_id"]
    current = [lk for lk in c.links if lk["valid_to"] is None or lk["valid_to"] >= today]
    historical = [lk for lk in c.links if lk not in current]
    if historical:
        out.notes.append(f"historical_links:{len(historical)}")
    owners_of_me = [lk for lk in current if lk["dst_entity_id"] == entity_id and lk["link_type"] == "owns"]
    by_owner: dict = defaultdict(list)
    for lk in owners_of_me:
        by_owner[lk["src_entity_id"]].append(lk)
    conflicts = []
    for owner, links in by_owner.items():
        pcts = {float(lk["ownership_pct"]) for lk in links if lk["ownership_pct"] is not None}
        if len(pcts) > 1:
            conflicts.append({"owner": str(owner), "values": sorted(pcts), "links": [str(lk["id"]) for lk in links]})
    known_total = sum(
        max(float(lk["ownership_pct"]) for lk in ls if lk["ownership_pct"] is not None)
        for ls in by_owner.values() if any(lk["ownership_pct"] is not None for lk in ls)
    )
    if known_total > 100.5:
        conflicts.append({"total_pct": round(known_total, 2)})
    if conflicts:
        out.signals.append(Signal(
            code="relationship.ownership_conflict", agent="relationship", kind="risk", category="aml",
            direction="supporting", route_hint="human_review", next_action="review_ownership_evidence",
            strength=0.8, params={"conflicts": conflicts[:5]},
            evidence=[
                EvidenceSpec(kind="entity_link", source_table="entity_links", source_record_id=str(lk["id"]),
                             observed_at=lk["created_at"], summary_key="evidence.ownership_link",
                             params={"owner": lk["src_name"], "pct": str(lk["ownership_pct"]) if lk["ownership_pct"] is not None else None,
                                     "status": lk["verification_status"]},
                             verification_status=lk["verification_status"])
                for lk in owners_of_me[:6]
            ],
        ))
    unknown = [lk for lk in owners_of_me if lk["ownership_pct"] is None and lk["verification_status"] != "verified"]
    if c.customer["entity_type"] == "business" and (unknown or not owners_of_me):
        out.missing_fields.append("beneficial_ownership")
        out.signals.append(Signal(
            code="relationship.ownership_unknown", agent="relationship", kind="quality", category="data_quality",
            direction="neutral", route_hint="verification_needed", next_action="request_ownership_information",
            params={"unknown_links": len(unknown), "declared_owners": len(owners_of_me)},
            missing=["beneficial_ownership"],
        ))


def _trade(ctx: BatchContext, c: CustomerContext, out: AgentOutput) -> None:
    tpol = ctx.policy["trade"]
    tol = tpol["amount_tolerance"]
    grace = timedelta(days=tpol["payment_grace_days"])
    seen_docs: dict[str, str] = {}
    for t in c.trades:
        ev = _trade_ev(t)
        payments = c.trade_payments.get(t["id"], [])
        declared = float(t["declared_amount_base"])
        ref_date = t["invoice_date"] or t["shipment_date"]
        mature = ref_date is not None and ref_date < (ctx.as_of - grace).date()
        # documentary completeness (documents may legitimately arrive within the grace period)
        if not mature and (t["invoice_document_id"] is None or t["shipment_document_id"] is None):
            out.notes.append(f"documents_pending:{t['external_id']}")
        if mature and t["invoice_document_id"] is None:
            out.signals.append(Signal(
                code="trade.missing_invoice", agent="relationship", kind="quality", category="tbml", direction="neutral",
                route_hint="verification_needed", next_action="request_trade_document", params={"trade": t["external_id"]},
                evidence=[ev], missing=["invoice"],
            ))
        if mature and t["shipment_document_id"] is None:
            out.signals.append(Signal(
                code="trade.missing_shipment_evidence", agent="relationship", kind="quality", category="tbml",
                direction="neutral", route_hint="verification_needed", next_action="request_trade_document",
                params={"trade": t["external_id"]}, evidence=[ev], missing=["shipment_document"],
            ))
        for key in ("invoice_checksum", "shipment_checksum"):
            chk = t.get(key)
            if chk:
                if chk in seen_docs and seen_docs[chk] != str(t["id"]):
                    out.notes.append(f"duplicate_document:{t['external_id']}")
                seen_docs[chk] = str(t["id"])
        # contradictory document fields
        inv, shp = t["invoice_fields"] or {}, t["shipment_fields"] or {}
        diffs = []
        for f in ("quantity", "goods_category", "consignee", "unit"):
            if f in inv and f in shp and str(inv[f]).strip().lower() != str(shp[f]).strip().lower():
                if f == "quantity":
                    try:
                        a, b = float(inv[f]), float(shp[f])
                        if abs(a - b) <= 0.02 * max(a, b):
                            continue
                    except (TypeError, ValueError):
                        pass
                diffs.append({"field": f, "invoice": inv[f], "shipment": shp[f]})
        if diffs:
            out.signals.append(Signal(
                code="trade.document_contradiction", agent="relationship", kind="risk", category="tbml",
                direction="supporting", route_hint="human_review", next_action="review_trade_documents",
                strength=0.85, confidence="medium", params={"trade": t["external_id"], "differences": diffs},
                evidence=[ev],
            ))
        # payment reconciliation
        if payments:
            paid = sum(float(p["amount_base"]) for p in payments)
            if declared > 0 and abs(paid - declared) > tol * declared:
                out.signals.append(Signal(
                    code="trade.amount_mismatch", agent="relationship", kind="risk", category="tbml",
                    direction="supporting", route_hint="human_review", next_action="reconcile_trade_payment",
                    strength=min(1.0, 0.6 + abs(paid - declared) / declared),
                    params={"trade": t["external_id"], "declared_base": round(declared, 3), "paid_base": round(paid, 3)},
                    evidence=[ev] + [EvidenceSpec(kind="transaction", source_table="transactions",
                                                  source_record_id=str(p["transaction_id"]), observed_at=p["booked_at"],
                                                  summary_key="evidence.transaction",
                                                  params={"amount": str(p["amount"]), "currency": p["currency"]})
                                     for p in payments[:5]],
                ))
            else:
                out.notes.append(f"reconciled:{t['external_id']}")
            payers = {p["counterparty_id"] for p in payments}
            if t["counterparty_id"] is not None and payers and t["counterparty_id"] not in payers:
                out.signals.append(Signal(
                    code="trade.third_party_payment", agent="relationship", kind="risk", category="tbml",
                    direction="supporting", route_hint="human_review", next_action="verify_payment_counterparty",
                    strength=0.7, params={"trade": t["external_id"]}, evidence=[ev],
                ))
        else:
            if mature:
                out.signals.append(Signal(
                    code="trade.unreconciled_payment", agent="relationship", kind="quality", category="tbml",
                    direction="neutral", route_hint="verification_needed", next_action="link_trade_payment",
                    params={"trade": t["external_id"]}, evidence=[ev], missing=["trade_payment_link"],
                ))
        # unit price against peer median for the goods category (peer context, not a verdict)
        med = ctx.peers.unit_price_median.get(t["goods_category"])
        if med and t["quantity"] and float(t["quantity"]) > 0:
            unit = declared / float(t["quantity"])
            ratio = unit / med if med else 1
            if ratio >= tpol["unit_price_ratio"] or ratio <= 1 / tpol["unit_price_ratio"]:
                out.signals.append(Signal(
                    code="trade.price_anomaly", agent="relationship", kind="risk", category="tbml",
                    direction="supporting", route_hint="human_review", next_action="review_trade_pricing",
                    strength=min(1.0, 0.4 + abs(math.log(ratio)) / 3), confidence="low",
                    params={"trade": t["external_id"], "unit_price": round(unit, 3), "peer_median": round(med, 3),
                            "ratio": round(ratio, 2)},
                    evidence=[ev],
                ))
        # counterparty identity
        if t["counterparty_id"] is not None and t.get("cp_verified") in ("candidate", "ambiguous"):
            out.signals.append(Signal(
                code="trade.counterparty_ambiguous", agent="relationship", kind="quality", category="tbml",
                direction="neutral", route_hint="verification_needed", next_action="verify_trade_counterparty",
                params={"trade": t["external_id"], "counterparty": t.get("cp_name")}, evidence=[ev],
                missing=["counterparty_identity"],
            ))


def _assets(ctx: BatchContext, c: CustomerContext, out: AgentOutput) -> None:
    seen_refs: dict[str, int] = defaultdict(int)
    for a in c.assets:
        if a["provider_ref"]:
            seen_refs[a["provider_ref"]] += 1
    dupes = [r for r, n in seen_refs.items() if n > 1]
    if dupes:
        out.notes.append(f"duplicate_asset_events:{len(dupes)}")
    handled: set[str] = set()
    for a in c.assets:
        if a["provider_ref"] in handled:
            continue  # duplicate event: counted once
        if a["provider_ref"]:
            handled.add(a["provider_ref"])
        ev = EvidenceSpec(
            kind="digital_asset_event", source_table="digital_asset_events", source_record_id=str(a["id"]),
            observed_at=a["occurred_at"], summary_key="evidence.digital_asset_event",
            params={"provider": a["provider_name"], "provenance": a["provenance_status"], "amount_base": str(a["amount_base"]),
                    "event": a["event_type"]},
            verification_status=a["verification_status"],
        )
        st = a["provenance_status"]
        if st == "documented" and a["verification_status"] == "verified":
            out.signals.append(Signal(
                code="assets.documented_provenance", agent="relationship", kind="context", category="digital_asset",
                direction="opposing", route_hint="monitor", next_action="none", verification_state="verified",
                params={"provider": a["provider_name"]}, evidence=[ev],
            ))
        elif st in ("missing", "partial"):
            out.missing_fields.append("asset_provenance")
            out.signals.append(Signal(
                code="assets.missing_provenance", agent="relationship", kind="quality", category="digital_asset",
                direction="neutral", route_hint="verification_needed", next_action="request_asset_provenance",
                params={"provider": a["provider_name"], "status": st}, evidence=[ev], missing=["asset_provenance"],
            ))
        elif st == "unavailable":
            out.notes.append("asset_provider_data_unavailable")
            out.signals.append(Signal(
                code="assets.provider_data_unavailable", agent="relationship", kind="info", category="digital_asset",
                direction="neutral", route_hint="monitor", next_action="none", params={"provider": a["provider_name"]},
                evidence=[ev], missing=["provider_data"],
            ))
        elif st == "conflicting":
            out.signals.append(Signal(
                code="assets.conflicting_provider_records", agent="relationship", kind="risk", category="digital_asset",
                direction="supporting", route_hint="human_review", next_action="review_provider_records",
                strength=0.75, params={"provider": a["provider_name"], "details": (a["provenance"] or {}).get("conflict")},
                evidence=[ev],
            ))


def run(ctx: BatchContext, c: CustomerContext) -> AgentOutput:
    out = AgentOutput(agent="relationship", agent_version=AGENT_VERSIONS["relationship"])
    _ownership(ctx, c, out)
    _trade(ctx, c, out)
    _assets(ctx, c, out)
    if not c.links and not c.trades and not c.assets:
        out.status = "ok"
        out.uncertainty = "medium" if c.customer["entity_type"] == "business" else "low"
    else:
        quality = [s for s in out.signals if s.kind == "quality"]
        out.uncertainty = "high" if len(quality) >= 2 else ("medium" if quality else "low")
    risk = [s for s in out.signals if s.kind == "risk"]
    out.recommended_next_action = (risk or out.signals)[0].next_action if out.signals else "none"
    return out
