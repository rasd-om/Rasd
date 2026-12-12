"""Customers, profiles, accounts, transactions, counterparties, entities, trade and digital assets."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, Float, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from rasd.models.base import Base, TenantScoped


class Source(TenantScoped, Base):
    __tablename__ = "sources"
    __extra_args__ = (UniqueConstraint("tenant_id", "code", name="uq_sources_code"),)
    code: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(40))  # core_banking, kyc_system, trade_finance, asset_provider, upstream_alerts, synthetic_generator, manual
    schema_version: Mapped[str] = mapped_column(String(20), default="1")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    available: Mapped[bool] = mapped_column(Boolean, default=True)
    refresh_frequency: Mapped[str | None] = mapped_column(String(40))
    last_received_at: Mapped[datetime | None]


class Entity(TenantScoped, Base):
    """Canonical person or organisation. Customers and counterparties point at entities."""

    __tablename__ = "entities"
    entity_type: Mapped[str] = mapped_column(String(20))  # person, company
    canonical_name: Mapped[str] = mapped_column(String(300))
    canonical_name_ar: Mapped[str | None] = mapped_column(String(300))
    registration_ref_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")


class EntityAlias(TenantScoped, Base):
    __tablename__ = "entity_aliases"
    __tenant_fks__ = (("entity_id", "entities", "CASCADE"),)
    entity_id: Mapped[uuid.UUID] = mapped_column(index=True)
    alias: Mapped[str] = mapped_column(String(300))  # original text, never destroyed
    language: Mapped[str] = mapped_column(String(5))
    normalized: Mapped[str] = mapped_column(String(300))
    skeleton: Mapped[str] = mapped_column(String(300), index=True)
    source_id: Mapped[uuid.UUID | None]
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")


class EntityLink(TenantScoped, Base):
    __tablename__ = "entity_links"
    __tenant_fks__ = (("src_entity_id", "entities", "CASCADE"), ("dst_entity_id", "entities", "CASCADE"))
    src_entity_id: Mapped[uuid.UUID] = mapped_column(index=True)
    dst_entity_id: Mapped[uuid.UUID] = mapped_column(index=True)
    link_type: Mapped[str] = mapped_column(String(30))  # owns, director_of, family_of, employs, guarantor_for
    ownership_pct: Mapped[Decimal | None]  # NULL = unknown, which is NOT zero
    evidence_id: Mapped[uuid.UUID | None]
    source_id: Mapped[uuid.UUID | None]
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    confidence: Mapped[str] = mapped_column(String(12), default="medium")
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")


class Customer(TenantScoped, Base):
    __tablename__ = "customers"
    __tenant_fks__ = (("entity_id", "entities", None),)
    __extra_args__ = (UniqueConstraint("tenant_id", "external_id", name="uq_customers_external"),)
    external_id: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[uuid.UUID | None]
    entity_type: Mapped[str] = mapped_column(String(20))  # individual, business
    status: Mapped[str] = mapped_column(String(20), default="active")
    onboarding_at: Mapped[datetime]
    current_profile_version: Mapped[int] = mapped_column(Integer, default=1)
    branch_code: Mapped[str | None] = mapped_column(String(20), index=True)
    segment: Mapped[str | None] = mapped_column(String(40))
    display_name: Mapped[str] = mapped_column(String(300))
    display_name_ar: Mapped[str | None] = mapped_column(String(300))
    quality_score: Mapped[float | None] = mapped_column(Float)
    review_status: Mapped[str] = mapped_column(String(30), default="not_reviewed")
    latest_priority: Mapped[str | None] = mapped_column(String(30), index=True)
    latest_assessment_id: Mapped[uuid.UUID | None]
    last_analyzed_at: Mapped[datetime | None]


class CustomerProfile(TenantScoped, Base):
    """Versioned KYC profile. A new verified update creates a new version; old versions are kept."""

    __tablename__ = "customer_profiles"
    __tenant_fks__ = (("customer_id", "customers", "CASCADE"),)
    __extra_args__ = (UniqueConstraint("tenant_id", "customer_id", "version", name="uq_profiles_version"),)
    customer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    version: Mapped[int] = mapped_column(Integer)
    name_en: Mapped[str | None] = mapped_column(String(300))
    name_ar: Mapped[str | None] = mapped_column(String(300))
    occupation: Mapped[str | None] = mapped_column(String(120))
    industry: Mapped[str | None] = mapped_column(String(120))
    expected_monthly_volume: Mapped[Decimal | None]
    expected_activity: Mapped[str | None] = mapped_column(Text)
    income_range: Mapped[str | None] = mapped_column(String(40))
    source_of_funds: Mapped[str | None] = mapped_column(String(120))
    residency: Mapped[str | None] = mapped_column(String(40))
    registration_number_enc: Mapped[str | None] = mapped_column(Text)  # national ID / CR number, encrypted at rest
    registration_number_hash: Mapped[str | None] = mapped_column(String(64), index=True)  # keyed HMAC for exact matching
    id_document_expiry: Mapped[date | None] = mapped_column(Date)
    seasonal_business: Mapped[bool] = mapped_column(Boolean, default=False)
    effective_from: Mapped[datetime]
    effective_to: Mapped[datetime | None]
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")  # verified, unverified, pending, rejected
    last_verified_at: Mapped[datetime | None]
    verified_by: Mapped[uuid.UUID | None]
    source_id: Mapped[uuid.UUID | None]
    change_reason: Mapped[str | None] = mapped_column(Text)
    # Per-field state: {"occupation": {"state": "present|missing|not_applicable|unknown", "source": "...", "verified_at": "..."}}
    field_provenance: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))


class Account(TenantScoped, Base):
    __tablename__ = "accounts"
    __tenant_fks__ = (("customer_id", "customers", "CASCADE"),)
    __extra_args__ = (UniqueConstraint("tenant_id", "external_id", name="uq_accounts_external"),)
    customer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    external_id: Mapped[str] = mapped_column(String(64))
    currency: Mapped[str] = mapped_column(String(3))
    product: Mapped[str] = mapped_column(String(40))
    opened_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(String(20), default="active")
    branch_code: Mapped[str | None] = mapped_column(String(20))


class Counterparty(TenantScoped, Base):
    __tablename__ = "counterparties"
    __tenant_fks__ = (("entity_id", "entities", None),)
    __extra_args__ = (UniqueConstraint("tenant_id", "external_id", name="uq_counterparties_external"),)
    external_id: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[uuid.UUID | None]
    display_name: Mapped[str] = mapped_column(String(300))
    cp_type: Mapped[str] = mapped_column(String(30))  # person, company, bank, merchant, government, asset_provider
    verified_status: Mapped[str] = mapped_column(String(20), default="unverified")


class Transaction(TenantScoped, Base):
    __tablename__ = "transactions"
    __tenant_fks__ = (("account_id", "accounts", "CASCADE"), ("customer_id", "customers", "CASCADE"))
    __extra_args__ = (
        UniqueConstraint("tenant_id", "source_id", "external_id", name="uq_transactions_source_external"),
        Index("ix_txn_tenant_customer_time", "tenant_id", "customer_id", "booked_at"),
        Index("ix_txn_tenant_account_time", "tenant_id", "account_id", "booked_at"),
    )
    account_id: Mapped[uuid.UUID]
    customer_id: Mapped[uuid.UUID]
    external_id: Mapped[str] = mapped_column(String(64))
    booked_at: Mapped[datetime]
    amount: Mapped[Decimal]
    currency: Mapped[str] = mapped_column(String(3))
    amount_base: Mapped[Decimal]  # converted to tenant base currency at booking rate
    fx_rate: Mapped[Decimal | None]
    direction: Mapped[str] = mapped_column(String(6))  # credit, debit
    channel: Mapped[str] = mapped_column(String(20))  # branch_cash, transfer, card, wire, cheque, digital_asset, trade
    counterparty_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    source_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID | None]
    reversal_of: Mapped[uuid.UUID | None]
    description: Mapped[str | None] = mapped_column(String(200))


class TradeRecord(TenantScoped, Base):
    __tablename__ = "trade_records"
    __tenant_fks__ = (("customer_id", "customers", "CASCADE"),)
    __extra_args__ = (UniqueConstraint("tenant_id", "source_id", "external_id", name="uq_trade_source_external"),)
    customer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    external_id: Mapped[str] = mapped_column(String(64))
    source_id: Mapped[uuid.UUID]
    direction: Mapped[str] = mapped_column(String(10))  # import, export
    invoice_ref: Mapped[str | None] = mapped_column(String(64))
    shipment_ref: Mapped[str | None] = mapped_column(String(64))
    invoice_date: Mapped[date | None] = mapped_column(Date)
    shipment_date: Mapped[date | None] = mapped_column(Date)
    declared_amount: Mapped[Decimal]
    currency: Mapped[str] = mapped_column(String(3))
    declared_amount_base: Mapped[Decimal]
    goods_category: Mapped[str] = mapped_column(String(80))
    quantity: Mapped[Decimal | None]
    unit: Mapped[str | None] = mapped_column(String(20))
    counterparty_id: Mapped[uuid.UUID | None]
    invoice_document_id: Mapped[uuid.UUID | None]
    shipment_document_id: Mapped[uuid.UUID | None]
    # Field values as stated on each document; analysis compares them.
    invoice_fields: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    shipment_fields: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    document_status: Mapped[str] = mapped_column(String(30), default="pending")  # complete, missing_invoice, missing_shipment, pending
    reconciliation_status: Mapped[str] = mapped_column(String(30), default="unreconciled")


class TradePayment(TenantScoped, Base):
    __tablename__ = "trade_payments"
    __tenant_fks__ = (("trade_record_id", "trade_records", "CASCADE"), ("transaction_id", "transactions", "CASCADE"))
    __extra_args__ = (UniqueConstraint("tenant_id", "trade_record_id", "transaction_id", name="uq_trade_payment"),)
    trade_record_id: Mapped[uuid.UUID] = mapped_column(index=True)
    transaction_id: Mapped[uuid.UUID] = mapped_column(index=True)
    match_type: Mapped[str] = mapped_column(String(30), default="stable_identifier")  # stable_identifier, reviewed_candidate, candidate
    reviewed_by: Mapped[uuid.UUID | None]


class DigitalAssetEvent(TenantScoped, Base):
    __tablename__ = "digital_asset_events"
    __tenant_fks__ = (("customer_id", "customers", "CASCADE"),)
    __extra_args__ = (UniqueConstraint("tenant_id", "source_id", "external_id", name="uq_dae_source_external"),)
    customer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    external_id: Mapped[str] = mapped_column(String(64))
    source_id: Mapped[uuid.UUID]
    provider_ref: Mapped[str | None] = mapped_column(String(80))
    provider_name: Mapped[str | None] = mapped_column(String(120))
    provider_licensed: Mapped[bool | None]  # None = unknown
    event_type: Mapped[str] = mapped_column(String(30))  # purchase_funding, sale_proceeds, transfer
    asset_symbol: Mapped[str | None] = mapped_column(String(20))
    amount_base: Mapped[Decimal]
    occurred_at: Mapped[datetime]
    provenance_status: Mapped[str] = mapped_column(String(20))  # documented, partial, missing, unavailable, conflicting
    provenance: Mapped[dict] = mapped_column(default=dict, server_default=text("'{}'"))
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")


class ContextEvent(TenantScoped, Base):
    """Legitimate life/business context (property sale, salary change...). Only verified context can
    explain a deviation, and one-off events are annotated rather than folded into the baseline."""

    __tablename__ = "context_events"
    __tenant_fks__ = (("customer_id", "customers", "CASCADE"),)
    customer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    event_type: Mapped[str] = mapped_column(String(40))  # property_sale, salary_change, inheritance, new_business, seasonal_cycle, asset_sale
    occurred_at: Mapped[datetime]
    amount_base: Mapped[Decimal | None]
    one_off: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[str | None] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")
    evidence_id: Mapped[uuid.UUID | None]
    verified_by: Mapped[uuid.UUID | None]
    verified_at: Mapped[datetime | None]
    source_id: Mapped[uuid.UUID | None]


class ScreeningEntry(TenantScoped, Base):
    """Watch-list entries. In this build only clearly labelled SYNTHETIC lists exist."""

    __tablename__ = "screening_entries"
    list_name: Mapped[str] = mapped_column(String(80))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    name: Mapped[str] = mapped_column(String(300))
    skeleton: Mapped[str] = mapped_column(String(300), index=True)
    category: Mapped[str] = mapped_column(String(40))  # sanctions, pep
    source_id: Mapped[uuid.UUID | None]
