"""Batch ingestion (spec section 5): stage -> validate schema/types/currency/timestamps/references ->
quarantine invalid rows with error codes -> deduplicate -> reconcile counts -> commit -> enqueue
incremental analysis. Re-uploading the same file is idempotent (checksum per source+kind).
Conflicting values never silently overwrite verified profile data: they open a quality issue."""

from __future__ import annotations

import csv
import io
import json
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from rasd.agents.normalize import normalize_name, skeleton
from rasd.models import (
    Account,
    Alert,
    Counterparty,
    Customer,
    CustomerProfile,
    DataQualityIssue,
    DigitalAssetEvent,
    Entity,
    EntityAlias,
    IngestionBatch,
    IngestionError,
    Source,
    TradePayment,
    TradeRecord,
    Transaction,
)
from rasd.security.crypto import encrypt_field, keyed_hash
from rasd.services import storage
from rasd.services.jobs import enqueue
from rasd.simulation.generator import FX

MAX_ROWS = 200_000
CURRENCIES = set(FX)


class FieldSpec:
    def __init__(self, name: str, kind: str, required: bool = False, choices: set[str] | None = None, max_len: int = 300):
        self.name, self.kind, self.required, self.choices, self.max_len = name, kind, required, choices, max_len


def F(name, kind="str", required=False, choices=None, max_len=300):  # noqa: N802
    return FieldSpec(name, kind, required, choices, max_len)


SCHEMAS: dict[str, list[FieldSpec]] = {
    "customers": [
        F("external_id", required=True, max_len=64), F("entity_type", required=True, choices={"individual", "business"}),
        F("name_en", required=True), F("name_ar"), F("occupation"), F("industry"), F("expected_monthly_volume", "decimal"),
        F("income_range"), F("source_of_funds"), F("residency"), F("registration_number", max_len=40),
        F("id_document_expiry", "date"), F("branch_code", max_len=20), F("onboarding_at", "datetime", required=True),
        F("seasonal_business", "bool"),
    ],
    "accounts": [
        F("external_id", required=True, max_len=64), F("customer_external_id", required=True, max_len=64),
        F("currency", required=True, choices=CURRENCIES), F("product", required=True, max_len=40),
        F("opened_at", "datetime", required=True), F("status", choices={"active", "dormant", "closed"}),
    ],
    "transactions": [
        F("external_id", required=True, max_len=64), F("account_external_id", required=True, max_len=64),
        F("booked_at", "datetime", required=True), F("amount", "decimal", required=True),
        F("currency", required=True, choices=CURRENCIES), F("direction", required=True, choices={"credit", "debit"}),
        F("channel", required=True, choices={"branch_cash", "transfer", "card", "wire", "cheque", "digital_asset", "trade"}),
        F("counterparty_external_id", max_len=64), F("counterparty_name"),
        F("counterparty_type", choices={"person", "company", "bank", "merchant", "government", "asset_provider"}),
        F("reversal_of_external_id", max_len=64), F("description", max_len=200), F("fx_rate", "decimal"),
    ],
    "trade_records": [
        F("external_id", required=True, max_len=64), F("customer_external_id", required=True, max_len=64),
        F("direction", required=True, choices={"import", "export"}), F("invoice_ref", max_len=64), F("shipment_ref", max_len=64),
        F("invoice_date", "date"), F("shipment_date", "date"), F("declared_amount", "decimal", required=True),
        F("currency", required=True, choices=CURRENCIES), F("goods_category", required=True, max_len=80),
        F("quantity", "decimal"), F("unit", max_len=20), F("counterparty_external_id", max_len=64), F("counterparty_name"),
        F("payment_transaction_external_ids", max_len=2000),
    ],
    "digital_asset_events": [
        F("external_id", required=True, max_len=64), F("customer_external_id", required=True, max_len=64),
        F("transaction_external_id", max_len=64), F("provider_ref", max_len=80), F("provider_name", max_len=120),
        F("event_type", required=True, choices={"purchase_funding", "sale_proceeds", "transfer"}), F("asset_symbol", max_len=20),
        F("amount_base", "decimal", required=True), F("occurred_at", "datetime", required=True),
        F("provenance_status", required=True, choices={"documented", "partial", "missing", "unavailable", "conflicting"}),
    ],
    "upstream_alerts": [
        F("upstream_alert_id", required=True, max_len=80), F("customer_external_id", required=True, max_len=64),
        F("category", required=True, choices={"aml", "fraud", "compliance", "tbml", "digital_asset"}),
        F("priority", choices={"routine_review", "priority_review", "urgent"}), F("mandatory", "bool"),
        F("description", max_len=1000),
    ],
}


def parse_file(data: bytes, fmt: str) -> list[dict]:
    text_data = data.decode("utf-8-sig")
    if fmt == "csv":
        reader = csv.DictReader(io.StringIO(text_data))
        rows = [dict(r) for r in reader]
    elif fmt == "json":
        parsed = json.loads(text_data)
        if isinstance(parsed, dict):
            parsed = parsed.get("records", [])
        if not isinstance(parsed, list) or not all(isinstance(r, dict) for r in parsed):
            raise ValueError("JSON must be a list of objects or {\"records\": [...]}")
        rows = parsed
    else:
        raise ValueError("format must be csv or json")
    if len(rows) > MAX_ROWS:
        raise ValueError(f"Batch exceeds {MAX_ROWS} rows; split it")
    return rows


def _convert(spec: FieldSpec, raw) -> object:
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        return None
    value = raw.strip() if isinstance(raw, str) else raw
    if spec.kind == "str":
        value = str(value)
        if len(value) > spec.max_len:
            raise ValueError("too_long")
        if any(ord(ch) < 32 and ch not in "\t" for ch in value):
            raise ValueError("control_characters")
        if spec.choices and value not in spec.choices:
            raise ValueError("invalid_choice")
        return value
    if spec.kind == "decimal":
        try:
            d = Decimal(str(value))
        except InvalidOperation:
            raise ValueError("invalid_decimal")
        if not d.is_finite() or abs(d) > Decimal("1e13"):
            raise ValueError("out_of_range")
        return d
    if spec.kind == "date":
        return date.fromisoformat(str(value)[:10])
    if spec.kind == "datetime":
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError("timestamp_without_timezone")
        if dt.astimezone(UTC) > datetime.now(UTC).replace(year=datetime.now(UTC).year + 1):
            raise ValueError("timestamp_in_future")
        return dt.astimezone(UTC)
    if spec.kind == "bool":
        s = str(value).lower()
        if s in ("true", "1", "yes"):
            return True
        if s in ("false", "0", "no"):
            return False
        raise ValueError("invalid_boolean")
    raise ValueError("unknown_type")


def validate_rows(kind: str, rows: list[dict], mapping: dict[str, str]) -> tuple[list[tuple[int, dict]], list[dict]]:
    specs = SCHEMAS[kind]
    valid, errors = [], []
    seen: set[str] = set()
    for i, raw in enumerate(rows, start=1):
        # mapping: source column -> RASD field; columns without a mapping keep their own name
        src = {mapping.get(k, k): v for k, v in raw.items()} if mapping else raw
        rec, row_errors = {}, []
        for spec in specs:
            try:
                v = _convert(spec, src.get(spec.name))
            except (ValueError, TypeError) as exc:
                row_errors.append({"row_number": i, "error_code": str(exc) if str(exc).isidentifier() else "invalid_value",
                                   "field": spec.name, "message": f"{spec.name}: {exc}"})
                continue
            if v is None and spec.required:
                row_errors.append({"row_number": i, "error_code": "required", "field": spec.name, "message": f"{spec.name} is required"})
            rec[spec.name] = v
        key = str(rec.get("external_id") or rec.get("upstream_alert_id"))
        if not row_errors and key in seen:
            row_errors.append({"row_number": i, "error_code": "duplicate_in_batch", "field": "external_id",
                               "message": "Duplicate identifier within this batch"})
        if row_errors:
            for e in row_errors:
                e["raw"] = {k: (str(v)[:200] if v is not None else None) for k, v in list(raw.items())[:40]}
            errors.extend(row_errors)
        else:
            seen.add(key)
            valid.append((i, rec))
    return valid, errors


def stage(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, *, source: Source, kind: str, filename: str,
          data: bytes, mapping: dict) -> tuple[IngestionBatch, bool]:
    if kind not in SCHEMAS:
        raise ValueError(f"Unknown batch kind {kind}")
    stored = storage.store(tenant_id, filename, data)
    fmt = "json" if stored["content_type"] == "application/json" else "csv"
    if stored["content_type"] not in ("application/json", "text/csv", "text/plain"):
        raise storage.UploadRejected("file_type_not_allowed", "Batches must be CSV or JSON")
    existing = db.scalar(select(IngestionBatch).where(IngestionBatch.source_id == source.id, IngestionBatch.kind == kind,
                                                      IngestionBatch.checksum == stored["checksum"]))
    if existing:
        return existing, True
    batch = IngestionBatch(tenant_id=tenant_id, source_id=source.id, kind=kind, filename=stored["filename"], content_format=fmt,
                           checksum=stored["checksum"], status="staged", mapping=mapping or {}, received_at=datetime.now(UTC),
                           created_by=user_id, object_key=stored["object_key"])
    db.add(batch)
    db.flush()
    enqueue(db, tenant_id, "ingestion.validate", {"batch_id": str(batch.id)}, idempotency_key=f"validate:{batch.id}", created_by=user_id)
    return batch, False


def _existing_ids(db: Session, model, tenant_id, values: list[str], col="external_id") -> dict[str, uuid.UUID]:
    if not values:
        return {}
    c = getattr(model, col)
    return dict(db.execute(select(c, model.id).where(model.tenant_id == tenant_id, c.in_(values))).all())


def _resolve_refs(db: Session, batch: IngestionBatch, valid: list[tuple[int, dict]]) -> tuple[list[tuple[int, dict]], list[dict], int]:
    """Reference checks and duplicate detection against already committed data."""
    tid = batch.tenant_id
    kind = batch.kind
    ok, errors, dup = [], [], 0
    recs = [r for _, r in valid]
    if kind in ("customers", "accounts", "transactions", "trade_records", "digital_asset_events"):
        model = {"customers": Customer, "accounts": Account, "transactions": Transaction, "trade_records": TradeRecord,
                 "digital_asset_events": DigitalAssetEvent}[kind]
        existing = _existing_ids(db, model, tid, [r["external_id"] for r in recs])
    elif kind == "upstream_alerts":
        existing = _existing_ids(db, Alert, tid, [r["upstream_alert_id"] for r in recs], "upstream_alert_id")
    cust_refs = _existing_ids(db, Customer, tid, [r.get("customer_external_id") for r in recs if r.get("customer_external_id")])
    acct_refs = _existing_ids(db, Account, tid, [r.get("account_external_id") for r in recs if r.get("account_external_id")])
    for i, r in valid:
        key = r.get("external_id") or r.get("upstream_alert_id")
        if key in existing and kind != "customers":
            dup += 1
            continue
        if "customer_external_id" in r and r["customer_external_id"] not in cust_refs:
            errors.append({"row_number": i, "error_code": "unknown_reference", "field": "customer_external_id",
                           "message": "Customer does not exist", "raw": {"customer_external_id": r["customer_external_id"]}})
            continue
        if kind == "transactions" and r["account_external_id"] not in acct_refs:
            errors.append({"row_number": i, "error_code": "unknown_reference", "field": "account_external_id",
                           "message": "Account does not exist", "raw": {"account_external_id": r["account_external_id"]}})
            continue
        if kind == "transactions" and r["amount"] <= 0:
            errors.append({"row_number": i, "error_code": "invalid_amount", "field": "amount",
                           "message": "Amount must be positive; use direction for sign", "raw": {}})
            continue
        ok.append((i, r))
    return ok, errors, dup


def validate_batch(db: Session, batch: IngestionBatch) -> dict:
    data = storage.read(batch.tenant_id, batch.object_key)
    try:
        rows = parse_file(data, batch.content_format)
    except (ValueError, UnicodeDecodeError) as exc:
        batch.status = "rejected"
        batch.error = str(exc)[:1000]
        return {"status": "rejected"}
    valid, errors = validate_rows(batch.kind, rows, batch.mapping)
    valid, ref_errors, dup = _resolve_refs(db, batch, valid)
    errors += ref_errors
    for e in errors[:5000]:
        db.add(IngestionError(tenant_id=batch.tenant_id, batch_id=batch.id, row_number=e["row_number"], error_code=e["error_code"],
                              field=e.get("field"), message=e["message"][:500], raw=e.get("raw", {})))
    batch.rows_total = len(rows)
    batch.rows_valid = len(valid)
    batch.rows_rejected = len({e["row_number"] for e in errors})
    batch.rows_duplicate = dup
    batch.status = "validated"
    batch.validated_at = datetime.now(UTC)
    if batch.rows_total != batch.rows_valid + batch.rows_rejected + batch.rows_duplicate:
        batch.error = "Count reconciliation mismatch"
        batch.status = "failed"
    return {"status": batch.status, "valid": len(valid), "rejected": batch.rows_rejected, "duplicates": dup}


def _cp(db: Session, tid: uuid.UUID, ext: str | None, name: str | None, typ: str | None, cache: dict) -> uuid.UUID | None:
    if not ext and not name:
        return None
    key = ext or f"name:{name}"
    if key in cache:
        return cache[key]
    cp = db.scalar(select(Counterparty).where(Counterparty.tenant_id == tid, Counterparty.external_id == key))
    if cp is None:
        cp = Counterparty(tenant_id=tid, external_id=key[:64], display_name=(name or ext)[:300], cp_type=typ or "company",
                          verified_status="unverified")
        db.add(cp)
        db.flush()
    cache[key] = cp.id
    return cp.id


def commit_batch(db: Session, batch: IngestionBatch) -> dict:
    if batch.status != "validated":
        raise ValueError(f"Batch is {batch.status}, expected validated")
    data = storage.read(batch.tenant_id, batch.object_key)
    rows = parse_file(data, batch.content_format)
    valid, _ = validate_rows(batch.kind, rows, batch.mapping)
    valid, _, _ = _resolve_refs(db, batch, valid)
    tid = batch.tenant_id
    affected: set[uuid.UUID] = set()
    committed = 0
    handler: Callable = {"customers": _commit_customer, "accounts": _commit_account, "transactions": _commit_transaction,
                         "trade_records": _commit_trade, "digital_asset_events": _commit_asset,
                         "upstream_alerts": _commit_upstream}[batch.kind]
    cache: dict = {}
    for _, r in valid:
        cid = handler(db, batch, r, cache)
        if cid:
            affected.add(cid)
        committed += 1
    batch.rows_committed = committed
    batch.status = "committed"
    batch.committed_at = datetime.now(UTC)
    src = db.get(Source, batch.source_id)
    src.last_received_at = datetime.now(UTC)
    if affected and batch.kind != "upstream_alerts":
        ids = [str(c) for c in affected]
        for i in range(0, len(ids), 2000):
            enqueue(db, tid, "analysis.run", {"customer_ids": ids[i : i + 2000], "trigger": "incremental",
                                              "resolve_identities": batch.kind == "customers"},
                    idempotency_key=f"analysis:{batch.id}:{i}", created_by=batch.created_by)
    return {"committed": committed, "customers_affected": len(affected)}


def _commit_customer(db: Session, batch: IngestionBatch, r: dict, cache: dict) -> uuid.UUID:
    tid = batch.tenant_id
    existing = db.scalar(select(Customer).where(Customer.tenant_id == tid, Customer.external_id == r["external_id"]))
    profile_fields = {k: r.get(k) for k in ("name_en", "name_ar", "occupation", "industry", "expected_monthly_volume",
                                            "income_range", "source_of_funds", "residency", "id_document_expiry")}
    if existing is None:
        ent = Entity(tenant_id=tid, entity_type="person" if r["entity_type"] == "individual" else "company",
                     canonical_name=r["name_en"], canonical_name_ar=r.get("name_ar"),
                     registration_ref_hash=keyed_hash(r["registration_number"]) if r.get("registration_number") else None)
        db.add(ent)
        db.flush()
        for alias, lang in ((r["name_en"], "en"), (r.get("name_ar"), "ar")):
            if alias:
                db.add(EntityAlias(tenant_id=tid, entity_id=ent.id, alias=alias, language=lang, normalized=normalize_name(alias),
                                   skeleton=skeleton(alias), source_id=batch.source_id))
        cust = Customer(tenant_id=tid, external_id=r["external_id"], entity_id=ent.id, entity_type=r["entity_type"],
                        onboarding_at=r["onboarding_at"], branch_code=r.get("branch_code"), display_name=r["name_en"],
                        display_name_ar=r.get("name_ar"), current_profile_version=1)
        db.add(cust)
        db.flush()
        prov = {f: {"state": "present" if v is not None else "missing", "source": f"batch:{batch.id}"}
                for f, v in {**profile_fields, "registration_number": r.get("registration_number")}.items()}
        db.add(CustomerProfile(
            tenant_id=tid, customer_id=cust.id, version=1, **profile_fields,
            registration_number_enc=encrypt_field(r.get("registration_number")),
            registration_number_hash=keyed_hash(r["registration_number"]) if r.get("registration_number") else None,
            seasonal_business=bool(r.get("seasonal_business")), effective_from=datetime.now(UTC), verification_status="unverified",
            source_id=batch.source_id, change_reason=f"Ingestion batch {batch.id}", field_provenance=prov))
        return cust.id
    # existing customer: never silently overwrite verified data
    cur = db.scalar(select(CustomerProfile).where(CustomerProfile.customer_id == existing.id,
                                                  CustomerProfile.version == existing.current_profile_version))
    changed = {k: v for k, v in profile_fields.items() if v is not None and getattr(cur, k) != v}
    if not changed:
        return existing.id
    if cur.verification_status == "verified":
        for field in changed:
            dedup = f"{existing.id}:ingestion_conflict:{field}"
            if db.scalar(select(DataQualityIssue.id).where(DataQualityIssue.tenant_id == tid, DataQualityIssue.dedup_key == dedup,
                                                           DataQualityIssue.status.notin_(["resolved", "waived"]))):
                continue
            db.add(DataQualityIssue(tenant_id=tid, customer_id=existing.id, record_type="customer_profile", record_id=cur.id,
                                    field=field, issue_type="contradictory", severity="high", status="open",
                                    reason=f"Batch {batch.id} supplied a different value than the verified profile",
                                    source_id=batch.source_id, dedup_key=dedup, last_verified_at=cur.last_verified_at))
        return existing.id
    data = {c.name: getattr(cur, c.name) for c in CustomerProfile.__table__.columns if c.name not in ("id", "created_at", "updated_at")}
    data.update(changed)
    data.update(version=cur.version + 1, effective_from=datetime.now(UTC), effective_to=None, source_id=batch.source_id,
                change_reason=f"Ingestion batch {batch.id}")
    cur.effective_to = datetime.now(UTC)
    db.add(CustomerProfile(**data))
    existing.current_profile_version = cur.version + 1
    return existing.id


def _commit_account(db: Session, batch: IngestionBatch, r: dict, cache: dict) -> uuid.UUID:
    cust = db.scalar(select(Customer).where(Customer.tenant_id == batch.tenant_id, Customer.external_id == r["customer_external_id"]))
    db.add(Account(tenant_id=batch.tenant_id, customer_id=cust.id, external_id=r["external_id"], currency=r["currency"],
                   product=r["product"], opened_at=r["opened_at"], status=r.get("status") or "active", branch_code=cust.branch_code))
    return cust.id


def _commit_transaction(db: Session, batch: IngestionBatch, r: dict, cache: dict) -> uuid.UUID:
    tid = batch.tenant_id
    acc = db.scalar(select(Account).where(Account.tenant_id == tid, Account.external_id == r["account_external_id"]))
    rate = r.get("fx_rate") or FX[r["currency"]]
    reversal = None
    if r.get("reversal_of_external_id"):
        reversal = db.scalar(select(Transaction.id).where(Transaction.tenant_id == tid,
                                                          Transaction.external_id == r["reversal_of_external_id"]))
    db.add(Transaction(
        tenant_id=tid, account_id=acc.id, customer_id=acc.customer_id, external_id=r["external_id"], booked_at=r["booked_at"],
        amount=r["amount"], currency=r["currency"], amount_base=(r["amount"] * Decimal(rate)).quantize(Decimal("0.001")),
        fx_rate=rate, direction=r["direction"], channel=r["channel"],
        counterparty_id=_cp(db, tid, r.get("counterparty_external_id"), r.get("counterparty_name"), r.get("counterparty_type"), cache),
        source_id=batch.source_id, batch_id=batch.id, reversal_of=reversal, description=r.get("description")))
    return acc.customer_id


def _commit_trade(db: Session, batch: IngestionBatch, r: dict, cache: dict) -> uuid.UUID:
    tid = batch.tenant_id
    cust = db.scalar(select(Customer).where(Customer.tenant_id == tid, Customer.external_id == r["customer_external_id"]))
    tr = TradeRecord(
        tenant_id=tid, customer_id=cust.id, external_id=r["external_id"], source_id=batch.source_id, direction=r["direction"],
        invoice_ref=r.get("invoice_ref"), shipment_ref=r.get("shipment_ref"), invoice_date=r.get("invoice_date"),
        shipment_date=r.get("shipment_date"), declared_amount=r["declared_amount"], currency=r["currency"],
        declared_amount_base=(r["declared_amount"] * FX[r["currency"]]).quantize(Decimal("0.001")),
        goods_category=r["goods_category"], quantity=r.get("quantity"), unit=r.get("unit"),
        counterparty_id=_cp(db, tid, r.get("counterparty_external_id"), r.get("counterparty_name"), "company", cache),
        document_status="pending", reconciliation_status="unreconciled",
        invoice_fields={}, shipment_fields={})
    db.add(tr)
    db.flush()
    for ext in [x.strip() for x in (r.get("payment_transaction_external_ids") or "").split(";") if x.strip()]:
        txn = db.scalar(select(Transaction.id).where(Transaction.tenant_id == tid, Transaction.external_id == ext))
        if txn:
            db.add(TradePayment(tenant_id=tid, trade_record_id=tr.id, transaction_id=txn, match_type="stable_identifier"))
    return cust.id


def _commit_asset(db: Session, batch: IngestionBatch, r: dict, cache: dict) -> uuid.UUID:
    tid = batch.tenant_id
    cust = db.scalar(select(Customer).where(Customer.tenant_id == tid, Customer.external_id == r["customer_external_id"]))
    txn = None
    if r.get("transaction_external_id"):
        txn = db.scalar(select(Transaction.id).where(Transaction.tenant_id == tid, Transaction.external_id == r["transaction_external_id"]))
    db.add(DigitalAssetEvent(
        tenant_id=tid, customer_id=cust.id, transaction_id=txn, external_id=r["external_id"], source_id=batch.source_id,
        provider_ref=r.get("provider_ref"), provider_name=r.get("provider_name"), event_type=r["event_type"],
        asset_symbol=r.get("asset_symbol"), amount_base=r["amount_base"], occurred_at=r["occurred_at"],
        provenance_status=r["provenance_status"], provenance={}, verification_status="unverified"))
    return cust.id


def _commit_upstream(db: Session, batch: IngestionBatch, r: dict, cache: dict) -> uuid.UUID:
    tid = batch.tenant_id
    cust = db.scalar(select(Customer).where(Customer.tenant_id == tid, Customer.external_id == r["customer_external_id"]))
    db.add(Alert(tenant_id=tid, customer_id=cust.id, source="upstream", upstream_alert_id=r["upstream_alert_id"],
                 mandatory=bool(r.get("mandatory", True)), category=r["category"], priority=r.get("priority") or "routine_review",
                 status="open", title_key="alert.title.upstream", details={"description": r.get("description")},
                 dedup_key=f"upstream:{r['upstream_alert_id']}"))
    return cust.id
