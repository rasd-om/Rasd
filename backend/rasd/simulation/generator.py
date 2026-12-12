"""Seeded, reproducible synthetic population for the isolated simulation environment.

* exactly N fictional customers (default 50,000: 40,000 individuals + 10,000 businesses)
* ~1,000,000 transactions over 12 months, linked accounts, counterparties, trade records with
  document metadata and payments, digital-asset provider events, ownership links, context events,
  a clearly labelled SYNTHETIC screening list and a few upstream mandatory alerts
* every customer carries one scenario from the defensive test catalogue (spec section 17), including
  benign controls and evidence-insufficient / borderline variants
* expected review outcomes are written ONLY to the separate ``evaluation`` schema, which the runtime
  role cannot read; labels are not encoded in names, amounts or identifiers
* groups (owners + their companies, identity pairs) are split 60/20/20 by group id

The scenarios test detection and evidence quality; they are not instructions for committing or
concealing financial crime.
"""

from __future__ import annotations

import hashlib
import json
import logging
import random
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import text

from rasd.agents.normalize import normalize_name, skeleton
from rasd.db import get_owner_engine
from rasd.security.crypto import encrypt_field, keyed_hash
from rasd.simulation import names as N

log = logging.getLogger("rasd.generator")

DATASET_VERSION = "synthetic-v1"
FX = {"OMR": Decimal("1"), "USD": Decimal("0.3845"), "EUR": Decimal("0.4180"), "AED": Decimal("0.1047"),
      "SAR": Decimal("0.1025"), "INR": Decimal("0.0046"), "CNY": Decimal("0.0530"), "GBP": Decimal("0.4870")}
BRANCHES = [f"B{n:03d}" for n in range(1, 31)]
INDUSTRIES = ["retail", "construction", "food_services", "logistics", "technology", "professional_services",
              "wholesale", "manufacturing", "date_farming", "tourism"]
SEASONAL = {"date_farming": {8: 2.6, 9: 3.2, 10: 3.6, 11: 3.4}, "tourism": {10: 2.4, 11: 3.0, 12: 3.2, 1: 2.8, 2: 2.2}}
GOODS = {"electronics": 120, "textiles": 8, "foodstuffs": 3, "building_materials": 45, "auto_parts": 60,
         "dates": 2.5, "machinery": 900, "chemicals": 15, "furniture": 75, "medical_supplies": 30}
OCCUPATIONS = ["engineer", "teacher", "accountant", "nurse", "government_employee", "sales", "technician", "doctor",
               "manager", "driver", "retired", "student", "self_employed", "consultant"]
INCOME_RANGES = [(0, 500, "lt_500"), (500, 1000, "500_1000"), (1000, 2000, "1000_2000"), (2000, 4000, "2000_4000"),
                 (4000, 10**9, "gt_4000")]

MONITOR, VERIFY, REVIEW = "monitor", "verification_needed", "human_review"

# (family, scenario, share of eligible population, expected route, expected next action, eligibility)
SCENARIOS = [
    ("identity", "missing_kyc", 0.020, VERIFY, "request_kyc_update", "any"),
    ("identity", "expired_document", 0.010, VERIFY, "request_document_refresh", "individual"),
    ("identity", "stale_kyc", 0.010, VERIFY, "request_kyc_refresh", "any"),
    ("identity", "conflicting_identifier", 0.002, VERIFY, "verify_identifier", "individual_pair"),
    ("identity", "similar_names", 0.002, VERIFY, "review_identity_candidate", "individual_pair"),
    ("identity", "duplicate_record", 0.002, VERIFY, "review_identity_candidate", "individual_pair"),
    ("identity", "screening_match", 0.001, REVIEW, "review_screening_candidate", "individual"),
    ("behavior", "verified_property_sale", 0.006, MONITOR, "annotate_context_review", "individual"),
    ("behavior", "unverified_property_sale", 0.003, VERIFY, "request_context_verification", "individual"),
    ("behavior", "verified_inheritance", 0.003, MONITOR, "annotate_context_review", "individual"),
    ("behavior", "verified_salary_increase", 0.005, MONITOR, "propose_baseline_update", "individual"),
    ("behavior", "new_business_unverified", 0.004, VERIFY, "request_context_verification", "individual"),
    ("behavior", "sparse_history", 0.010, MONITOR, "monitor_until_history_available", "any"),
    ("behavior", "unexplained_deviation", 0.008, REVIEW, "human_review_with_context_request", "individual"),
    ("behavior", "business_unexplained_spike", 0.015, REVIEW, "human_review_with_context_request", "business"),
    ("behavior", "reversal", 0.004, MONITOR, "none", "individual"),
    ("trade", "reconciled_trade", 0.10, MONITOR, "none", "business"),
    ("trade", "currency_conversion", 0.04, MONITOR, "none", "business"),
    ("trade", "trade_seasonal_growth", 0.02, MONITOR, "none", "business"),
    ("trade", "missing_invoice", 0.025, VERIFY, "request_trade_document", "business"),
    ("trade", "incomplete_shipment", 0.025, VERIFY, "request_trade_document", "business"),
    ("trade", "ambiguous_counterparty", 0.02, VERIFY, "verify_trade_counterparty", "business"),
    ("trade", "contradictory_documents", 0.02, REVIEW, "review_trade_documents", "business"),
    ("trade", "amount_mismatch", 0.02, REVIEW, "reconcile_trade_payment", "business"),
    ("trade", "third_party_payment", 0.015, REVIEW, "verify_payment_counterparty", "business"),
    ("trade", "price_anomaly", 0.015, REVIEW, "review_trade_pricing", "business"),
    ("trade", "ownership_unknown", 0.03, VERIFY, "request_ownership_information", "business"),
    ("trade", "ownership_conflict", 0.015, REVIEW, "review_ownership_evidence", "business"),
    ("trade", "duplicate_document_upload", 0.01, MONITOR, "none", "business"),
    ("trade", "delayed_document", 0.012, MONITOR, "none", "business"),
    ("digital_assets", "documented_provider", 0.006, MONITOR, "none", "individual"),
    ("digital_assets", "missing_provenance", 0.003, VERIFY, "request_asset_provenance", "individual"),
    ("digital_assets", "provider_unavailable", 0.003, MONITOR, "none", "individual"),
    ("digital_assets", "conflicting_provider_records", 0.002, REVIEW, "review_provider_records", "individual"),
    ("digital_assets", "legitimate_asset_sale", 0.003, MONITOR, "annotate_context_review", "individual"),
    ("digital_assets", "duplicate_asset_event", 0.001, MONITOR, "none", "individual"),
]
SCENARIO_INFO = {s[1]: s for s in SCENARIOS}


def money(x: float) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


@dataclass
class Cust:
    idx: int
    id: uuid.UUID
    entity_id: uuid.UUID
    kind: str  # individual | business
    name_en: str
    name_ar: str
    reg: str
    branch: str
    onboarding: datetime
    income: float  # monthly salary (individual) or revenue (business)
    industry: str | None = None
    occupation: str | None = None
    scenario: str = "ordinary"
    family: str = "ordinary"
    variant: str = "standard"
    group: str = ""
    accounts: list[tuple[uuid.UUID, str]] = field(default_factory=list)
    trader: bool = False
    profile_overrides: dict = field(default_factory=dict)


class Gen:
    def __init__(self, tenant_id: uuid.UUID, seed: int, n_customers: int, as_of: date, n_months: int = 12):
        self.tenant_id = tenant_id
        self.seed = seed
        self.r = random.Random(seed)
        self.n = n_customers
        self.as_of = as_of
        self.months = [self._add_months(date(as_of.year, as_of.month, 1), -i) for i in range(n_months, 0, -1)]
        self.cur_month = self.months[-1]
        self.now = datetime.now(UTC)
        self.rows: dict[str, list[tuple]] = {k: [] for k in (
            "entities", "entity_aliases", "entity_links", "customers", "customer_profiles", "accounts", "counterparties",
            "transactions", "trade_records", "trade_payments", "documents", "digital_asset_events", "context_events",
            "screening_entries", "alerts", "labels")}
        self.ext_seq = 0
        self.source_ids = {k: uuid.uuid4() for k in ("core", "kyc", "trade", "assets", "screening", "upstream")}

    @staticmethod
    def _add_months(d: date, n: int) -> date:
        y, m = divmod(d.month - 1 + n, 12)
        return date(d.year + y, m + 1, 1)

    def ext(self, prefix: str) -> str:
        self.ext_seq += 1
        return f"{prefix}{self.r.randrange(10**9):09d}{self.ext_seq:07d}"

    def ts(self, month: date, day: int | None = None) -> datetime:
        d = day or self.r.randint(1, 28)
        return datetime(month.year, month.month, min(d, 28), self.r.randint(7, 20), self.r.randint(0, 59), tzinfo=UTC)

    # ------------------------------------------------------------------ names
    def person_name(self) -> tuple[str, str]:
        pool = N.MALE if self.r.random() < 0.6 else N.FEMALE
        first = self.r.choice(pool)
        father, grand = self.r.choice(N.MALE), self.r.choice(N.MALE)
        fam = self.r.choice(N.FAMILY)
        connector_ar = "بن" if pool is N.MALE else "بنت"
        connector_en = "bin" if pool is N.MALE else "bint"
        ar = f"{first[0]} {connector_ar} {father[0]} {grand[0]} {fam[0]}"
        en = f"{first[1]} {connector_en} {father[1]} {grand[1]} {fam[1]}"
        return en, ar

    def business_name(self) -> tuple[str, str]:
        fam = self.r.choice(N.FAMILY)
        w = self.r.choice(N.BUSINESS_WORDS)
        t = self.r.choice(N.BUSINESS_TYPES)
        suffix = self.r.choice(["LLC", "SAOC", "SPC", "& Partners LLC"])
        return f"{fam[1]} {w[1]} {t[1]} {suffix}", f"شركة {fam[0]} {w[0]} {t[0]} ش.م.م"

    def alt_spelling(self, en: str) -> str:
        out = en
        for a, b in N.ALT_SPELLING.items():
            if a in out:
                out = out.replace(a, b, 1)
                if out != en and self.r.random() < 0.5:
                    break
        return out if out != en else en.replace(" bin ", " bin ").replace("Al ", "Al-", 1)

    # ------------------------------------------------------------------ population
    def build_population(self) -> list[Cust]:
        r = self.r
        n_bus = self.n // 5
        kinds = ["business"] * n_bus + ["individual"] * (self.n - n_bus)
        r.shuffle(kinds)
        custs: list[Cust] = []
        for i, kind in enumerate(kinds):
            if kind == "individual":
                en, ar = self.person_name()
                income = round(min(9000, max(250, r.lognormvariate(6.9, 0.6))), 0)
                occ = r.choice(OCCUPATIONS)
                industry = None
            else:
                en, ar = self.business_name()
                income = round(min(400000, max(4000, r.lognormvariate(10.0, 0.9))), 0)
                occ = None
                industry = r.choices(INDUSTRIES, weights=[14, 12, 12, 10, 8, 10, 12, 8, 7, 7])[0]
            years = r.choice([0.5, 1, 1.5, 2, 3, 4, 5, 6, 8, 10])
            onboarding = datetime.combine(self.months[0], datetime.min.time(), UTC) - timedelta(days=int(years * 365) + r.randint(0, 60))
            custs.append(Cust(idx=i, id=uuid.uuid4(), entity_id=uuid.uuid4(), kind=kind, name_en=en, name_ar=ar,
                              reg=f"{'CR' if kind == 'business' else ''}{r.randrange(10**9, 10**10)}", branch=r.choice(BRANCHES),
                              onboarding=onboarding, income=income, industry=industry, occupation=occ,
                              group=f"g{i}"))
        # traders: a share of businesses do international trade
        for c in custs:
            if c.kind == "business" and (r.random() < 0.32 or c.industry in ("wholesale", "manufacturing")):
                c.trader = True
        # assign scenarios
        pool = {"individual": [c for c in custs if c.kind == "individual"], "business": [c for c in custs if c.kind == "business"]}
        r.shuffle(pool["individual"])
        r.shuffle(pool["business"])

        def take(kind: str, k: int, pred=None) -> list[Cust]:
            out = []
            for c in pool[kind]:
                if len(out) >= k:
                    break
                if c.scenario == "ordinary" and (pred is None or pred(c)):
                    out.append(c)
            return out

        for fam, scen, share, *_rest, elig in SCENARIOS:
            if elig == "individual_pair":
                k = max(2, int(self.n * share / 2))
                for c in take("individual", k):
                    c.family, c.scenario = fam, scen
            elif elig == "any":
                for kind in ("individual", "business"):
                    for c in take(kind, max(1, int(len(pool[kind]) * share))):
                        c.family, c.scenario = fam, scen
            elif elig == "business":
                base = len(pool["business"])
                if scen == "reconciled_trade":
                    continue  # assigned to all remaining traders below
                need_trader = fam == "trade" and scen not in ("ownership_unknown", "ownership_conflict")
                pred = (lambda c: c.trader) if need_trader else None
                if scen == "trade_seasonal_growth":
                    pred = lambda c: c.trader and c.industry == "date_farming"  # noqa: E731
                for c in take("business", max(1, int(base * share)), pred):
                    c.family, c.scenario = fam, scen
            else:
                for c in take("individual", max(1, int(len(pool["individual"]) * share))):
                    c.family, c.scenario = fam, scen
        for c in custs:
            if c.kind == "business" and c.industry in SEASONAL and c.scenario == "ordinary":
                c.family, c.scenario = "behavior", "seasonal_income"
            if c.kind == "business" and c.trader and c.scenario == "ordinary":
                c.family, c.scenario = "trade", "reconciled_trade"
            if c.scenario == "sparse_history":
                c.trader = False
                c.onboarding = datetime.combine(self._add_months(self.cur_month, -2), datetime.min.time(), UTC) + timedelta(days=r.randint(0, 20))
            if c.scenario == "unexplained_deviation" and r.random() < 0.2:
                c.variant = "borderline"
            if c.scenario in ("verified_salary_increase",):
                c.income = max(c.income, r.uniform(2200, 5000))
        return custs

    # ------------------------------------------------------------------ rows
    def add_label(self, c: Cust, expected_route: str, action: str, rationale: str) -> None:
        self.rows["labels"].append((c.id, c.group, c.family, c.scenario, c.variant, expected_route, action, rationale))

    def run(self) -> dict:
        t0 = time.perf_counter()
        r = self.r
        custs = self.build_population()
        by_id = {c.id: c for c in custs}
        self.counterparties = self._counterparties()
        # pair scenarios mutate the partner customer
        individuals_ordinary = [c for c in custs if c.kind == "individual" and c.scenario == "ordinary" and c.onboarding < datetime.combine(self.months[0], datetime.min.time(), UTC)]
        r.shuffle(individuals_ordinary)
        partner_iter = iter(individuals_ordinary)
        originals = [c for c in custs if c.scenario in ("conflicting_identifier", "similar_names", "duplicate_record")]
        for c in originals:
            if True:
                p = next(partner_iter)
                p.family, p.scenario, p.group = c.family, c.scenario, c.group
                if c.scenario == "conflicting_identifier":
                    p.reg = c.reg  # same identifier, different person name
                elif c.scenario == "similar_names":
                    p.name_en = self.alt_spelling(c.name_en)
                    p.name_ar = c.name_ar
                else:  # duplicate_record: same person imported twice with a spelling variant
                    p.reg = c.reg
                    p.name_en = self.alt_spelling(c.name_en)
                    p.name_ar = c.name_ar
                    p.branch = c.branch
        # owners for businesses (ownership links + shared split group)
        owners_pool = [c for c in custs if c.kind == "individual" and c.scenario == "ordinary"]
        self.watchlist = []
        for c in custs:
            if c.scenario == "screening_match":
                self.watchlist.append((c.name_en, c.name_ar))
        for _ in range(250):
            en, ar = self.person_name()
            self.watchlist.append((en, ar))
        for c in custs:
            self._customer(c)
        for c in custs:
            if c.kind == "business":
                self._ownership(c, owners_pool)
        for c in custs:
            self._activity(c)
        self._screening()
        self._upstream_alerts(custs)
        for c in custs:
            fam, scen, share, route, action, elig = SCENARIO_INFO.get(c.scenario, ("ordinary", "ordinary", 0, MONITOR, "none", "any"))
            if c.scenario == "seasonal_income":
                route, action = MONITOR, "none"
            self.add_label(c, route, action, f"Synthetic scenario '{c.scenario}' ({c.variant}) in family '{c.family}'.")
        _ = by_id
        stats = {k: len(v) for k, v in self.rows.items()}
        stats["generation_seconds"] = round(time.perf_counter() - t0, 1)
        stats["scenarios"] = dict(Counter(c.scenario for c in custs))
        return stats

    def _counterparties(self) -> dict[str, list[tuple[uuid.UUID, str]]]:
        r = self.r
        cps: dict[str, list[tuple[uuid.UUID, str]]] = {}

        def make(kind: str, n: int, namefn, cp_type: str, verified="verified") -> None:
            lst = []
            for _ in range(n):
                cid = uuid.uuid4()
                name = namefn()
                self.rows["counterparties"].append((cid, self.tenant_id, self.ext("CP"), None, name, cp_type, verified))
                lst.append((cid, name))
            cps[kind] = lst

        make("employer", 600, lambda: self.business_name()[0], "company")
        make("merchant", 400, lambda: f"Merchant {self.business_name()[0]}", "merchant")
        make("person", 2500, lambda: self.person_name()[0], "person", "unverified")
        make("buyer", 800, lambda: self.business_name()[0], "company")
        make("supplier", 800, lambda: self.business_name()[0], "company")
        make("foreign", 700, lambda: f"{r.choice(['Shenzhen', 'Mumbai', 'Dubai', 'Hamburg', 'Riyadh', 'Karachi', 'Istanbul'])} {r.choice(['Global', 'Prime', 'Allied', 'Pacific', 'Star'])} {r.choice(['Industries', 'Exports', 'Trading Co', 'Manufacturing'])} {r.randint(1, 999)}", "company")
        make("ambiguous", 80, lambda: f"{r.choice(['Global', 'Prime', 'Allied'])} {r.choice(['General Trading', 'Commodities'])} {r.randint(1, 99)}", "company", "ambiguous")
        make("real_estate", 60, lambda: f"{self.business_name()[0]} Real Estate Trust Account", "company")
        make("notary", 20, lambda: f"Estate Distribution Account {r.randint(100, 999)}", "government")
        make("asset_provider", 8, lambda: f"Synthetic Asset Exchange {r.randint(10, 99)}", "asset_provider")
        return cps

    def _customer(self, c: Cust) -> None:
        r = self.r
        tid = self.tenant_id
        self.rows["entities"].append((c.entity_id, tid, "person" if c.kind == "individual" else "company", c.name_en, c.name_ar,
                                      keyed_hash(c.reg), "verified"))
        for alias, lang in ((c.name_en, "en"), (c.name_ar, "ar")):
            self.rows["entity_aliases"].append((uuid.uuid4(), tid, c.entity_id, alias, lang, normalize_name(alias), skeleton(alias),
                                                self.source_ids["kyc"], "verified"))
        ext_id = self.ext("C")
        self.rows["customers"].append((c.id, tid, ext_id, c.entity_id, c.kind, "active", c.onboarding, 1, c.branch,
                                       "retail" if c.kind == "individual" else "sme", c.name_en, c.name_ar, "not_reviewed"))
        as_of_dt = datetime.combine(self.as_of, datetime.min.time(), UTC)
        last_verified = as_of_dt - timedelta(days=r.randint(15, 600))
        if last_verified < c.onboarding:
            last_verified = c.onboarding + timedelta(days=1)
        expected = money(c.income * r.uniform(1.15, 1.6))
        income_range = next(lbl for lo, hi, lbl in INCOME_RANGES if lo <= c.income < hi) if c.kind == "individual" else None
        prof = {
            "name_en": c.name_en, "name_ar": c.name_ar, "occupation": c.occupation, "industry": c.industry,
            "expected_monthly_volume": expected, "income_range": income_range,
            "source_of_funds": ("salary" if c.occupation not in ("self_employed", "retired", "student") else
                                {"self_employed": "business_income", "retired": "pension", "student": "family_support"}[c.occupation])
            if c.kind == "individual" else "business_revenue",
            "residency": "resident", "reg": c.reg,
            "id_document_expiry": (self.as_of + timedelta(days=r.randint(60, 2500))) if c.kind == "individual" else None,
            "seasonal": c.industry in SEASONAL,
        }
        prov = {}
        if c.scenario == "missing_kyc":
            required = ["occupation", "income_range", "source_of_funds", "id_document_expiry"] if c.kind == "individual" else ["industry", "source_of_funds", "expected_monthly_volume"]
            for f in r.sample(required, k=r.randint(1, 2)):
                prof[f] = None
                prov[f] = {"state": "missing", "source": "kyc_system"}
        if c.scenario == "expired_document":
            prof["id_document_expiry"] = self.as_of - timedelta(days=r.randint(5, 400))
        if c.scenario == "stale_kyc":
            last_verified = as_of_dt - timedelta(days=r.randint(760, 1500))
        if c.scenario == "sparse_history":
            last_verified = c.onboarding
        for f in ("name_en", "name_ar", "occupation", "industry", "expected_monthly_volume", "income_range", "source_of_funds",
                  "residency", "registration_number", "id_document_expiry"):
            if f not in prov:
                key = "reg" if f == "registration_number" else f
                if prof.get(key) is None:
                    prov[f] = {"state": "not_applicable" if (c.kind == "business" and f in ("occupation", "income_range", "id_document_expiry"))
                               or (c.kind == "individual" and f == "industry") else "missing", "source": "kyc_system"}
                else:
                    prov[f] = {"state": "present", "source": "kyc_system", "verified_at": last_verified.isoformat()}
        self.rows["customer_profiles"].append((
            uuid.uuid4(), tid, c.id, 1, prof["name_en"], prof["name_ar"], prof["occupation"], prof["industry"],
            prof["expected_monthly_volume"], None, prof["income_range"], prof["source_of_funds"], prof["residency"],
            encrypt_field(c.reg), keyed_hash(c.reg), prof["id_document_expiry"], prof["seasonal"], c.onboarding,
            "verified", last_verified, self.source_ids["kyc"], "Initial onboarding (synthetic)", json.dumps(prov)))
        n_acc = 1 if (c.kind == "individual" and r.random() < 0.8) else 2
        for k in range(n_acc):
            aid = uuid.uuid4()
            cur = "OMR" if k == 0 else r.choice(["OMR", "USD"])
            c.accounts.append((aid, cur))
            self.rows["accounts"].append((aid, tid, c.id, self.ext("A"), cur, "current" if k == 0 else "savings", c.onboarding, "active", c.branch))

    def _ownership(self, c: Cust, owners_pool: list[Cust]) -> None:
        r = self.r
        tid = self.tenant_id
        owners = r.sample(owners_pool, k=r.randint(1, 3))
        for o in owners:
            o.group = c.group  # owners and their company share one split group (no leakage)
        if c.scenario == "ownership_unknown":
            for o in owners:
                self.rows["entity_links"].append((uuid.uuid4(), tid, o.entity_id, c.entity_id, "owns", None, None,
                                                  self.source_ids["kyc"], None, None, "low", "unverified"))
            return
        cuts = sorted(r.sample(range(5, 96), k=len(owners) - 1))
        pcts = [b - a for a, b in zip([0] + cuts, cuts + [100], strict=True)]
        for o, pct in zip(owners, pcts, strict=True):
            self.rows["entity_links"].append((uuid.uuid4(), tid, o.entity_id, c.entity_id, "owns", Decimal(pct), None,
                                              self.source_ids["kyc"], c.onboarding.date(), None, "high", "verified"))
        if c.scenario == "ownership_conflict":
            o = owners[0]
            self.rows["entity_links"].append((uuid.uuid4(), tid, o.entity_id, c.entity_id, "owns", Decimal(min(99, pcts[0] + r.randint(20, 45))),
                                              None, self.source_ids["trade"], None, None, "medium", "unverified"))
        if r.random() < 0.05:  # historical relationship no longer valid (benign)
            old = r.choice(owners_pool)
            self.rows["entity_links"].append((uuid.uuid4(), tid, old.entity_id, c.entity_id, "director_of", None, None,
                                              self.source_ids["kyc"], c.onboarding.date(), self._add_months(self.months[0], -3), "high", "verified"))

    # ------------------------------------------------------------------ transactions
    def txn(self, c: Cust, when: datetime, amount: float, direction: str, channel: str, cp: uuid.UUID | None,
            currency: str = "OMR", reversal_of: uuid.UUID | None = None, desc: str | None = None, account=None) -> uuid.UUID:
        tid = uuid.uuid4()
        acc = account or c.accounts[0]
        amt = money(amount)
        rate = FX[currency]
        self.rows["transactions"].append((tid, self.tenant_id, acc[0], c.id, self.ext("T"), when, amt, currency, money(float(amt * rate)),
                                          rate, direction, channel, cp, self.source_ids["core"], reversal_of, desc))
        return tid

    def _activity(self, c: Cust) -> None:
        r = self.r
        cps = self.counterparties
        onboard_month = date(c.onboarding.year, c.onboarding.month, 1)
        active_months = [m for m in self.months if m >= onboard_month]
        if c.kind == "individual":
            employer = r.choice(cps["employer"])[0]
            merchant = r.choice(cps["merchant"])[0]
            for m in active_months:
                salary = c.income
                if c.scenario == "verified_salary_increase" and m >= self._add_months(self.cur_month, -2):
                    salary = c.income * 3.6
                self.txn(c, self.ts(m, 25), salary * r.uniform(0.98, 1.02), "credit", "transfer", employer, desc="salary")
                if r.random() < 0.55:
                    self.txn(c, self.ts(m), salary * r.uniform(0.4, 0.9), "debit", "card", merchant, desc="card settlement")
                if r.random() < 0.06:
                    self.txn(c, self.ts(m), salary * r.uniform(0.1, 0.6), "credit", "transfer", r.choice(cps["person"])[0])
            self._individual_scenario(c)
        else:
            buyers = [b[0] for b in r.sample(cps["buyer"], 4)]
            supplier = r.choice(cps["supplier"])[0]
            season = SEASONAL.get(c.industry or "", {})
            for m in active_months:
                rev = c.income * season.get(m.month, 1.0) * r.uniform(0.85, 1.15)
                if c.scenario == "trade_seasonal_growth" and m >= self._add_months(self.cur_month, -3):
                    rev *= 1.4
                parts = 1 if r.random() < 0.6 else 2
                for _ in range(parts):
                    self.txn(c, self.ts(m), rev / parts, "credit", "transfer", r.choice(buyers))
                self.txn(c, self.ts(m), rev * r.uniform(0.6, 0.9), "debit", "transfer", supplier)
            if c.scenario == "business_unexplained_spike":
                for _ in range(r.randint(3, 6)):
                    self.txn(c, self.ts(self.cur_month), c.income * r.uniform(1.2, 2.5) * max(1, 6 / 4), "credit",
                             r.choice(["transfer", "wire", "branch_cash"]), r.choice(cps["person"] + cps["foreign"])[0])
            if c.trader:
                self._trade(c)

    def _ctx(self, c: Cust, etype: str, when: datetime, amount: float | None, one_off: bool, verified: bool, desc: str) -> None:
        self.rows["context_events"].append((uuid.uuid4(), self.tenant_id, c.id, etype, when, money(amount) if amount else None,
                                            one_off, desc, "verified" if verified else "unverified",
                                            when + timedelta(days=3) if verified else None, self.source_ids["kyc"]))

    def _individual_scenario(self, c: Cust) -> None:
        r = self.r
        cps = self.counterparties
        s = c.scenario
        cm = self.cur_month
        if s in ("verified_property_sale", "unverified_property_sale", "verified_inheritance"):
            amount = r.uniform(18000, 140000)
            when = self.ts(cm)
            if s == "verified_inheritance":
                self.txn(c, when, amount, "credit", "transfer", r.choice(cps["notary"])[0], desc="estate distribution")
                self._ctx(c, "inheritance", when - timedelta(days=2), amount * r.uniform(0.98, 1.02), True, True, "Estate distribution (synthetic)")
            else:
                self.txn(c, when, amount, "credit", "transfer", r.choice(cps["real_estate"])[0], desc="property sale proceeds")
                self._ctx(c, "property_sale", when - timedelta(days=r.randint(1, 20)), amount * r.uniform(0.97, 1.03), True,
                          s == "verified_property_sale", "Sale of residential property (synthetic)")
        elif s == "verified_salary_increase":
            self._ctx(c, "salary_change", self.ts(self._add_months(cm, -2), 1), c.income * 3.6, False, True,
                      "Promotion with new employment contract (synthetic)")
        elif s == "new_business_unverified":
            for m in (self._add_months(cm, -1), cm):
                for _ in range(r.randint(2, 4)):
                    self.txn(c, self.ts(m), max(c.income * 2.2, r.uniform(2500, 6000)), "credit", "transfer", r.choice(cps["buyer"])[0])
            self._ctx(c, "new_business", self.ts(self._add_months(cm, -1), 2), None, False, False, "Customer states a new side business")
        elif s == "unexplained_deviation":
            if c.variant == "borderline":
                total = max(c.income * r.uniform(2.0, 3.3), r.uniform(2500, 5000))
            else:
                total = max(c.income * r.uniform(5, 10), r.uniform(6000, 30000))
            k = r.randint(3, 6)
            for _ in range(k):
                self.txn(c, self.ts(cm), total / k * r.uniform(0.8, 1.2), "credit", r.choice(["transfer", "branch_cash", "transfer"]),
                         r.choice(cps["person"])[0])
        elif s == "reversal":
            amount = r.uniform(15000, 60000)
            orig = self.txn(c, self.ts(cm, 5), amount, "credit", "wire", r.choice(cps["foreign"])[0], desc="incoming wire")
            self.txn(c, self.ts(cm, 9), amount, "debit", "wire", None, reversal_of=orig, desc="reversal of erroneous credit")
        elif c.family == "digital_assets":
            self._assets(c)

    def _assets(self, c: Cust) -> None:
        r = self.r
        tid = self.tenant_id
        provider_id, provider_name = r.choice(self.counterparties["asset_provider"])
        s = c.scenario
        n_events = r.randint(1, 3)
        for k in range(n_events):
            m = r.choice(self.months[-6:])
            amount = c.income * r.uniform(0.2, 0.8)
            when = self.ts(m)
            event_type = "purchase_funding"
            direction = "debit"
            if s == "legitimate_asset_sale" and k == 0:
                m = self.cur_month
                when = self.ts(m)
                amount = r.uniform(15000, 60000)
                event_type, direction = "sale_proceeds", "credit"
                self._ctx(c, "asset_sale", when - timedelta(days=1), amount, True, True, "Documented sale of digital assets (synthetic)")
            txn_id = self.txn(c, when, amount, direction, "digital_asset", provider_id)
            prov_status = {"documented_provider": "documented", "legitimate_asset_sale": "documented", "duplicate_asset_event": "documented",
                           "missing_provenance": "missing", "provider_unavailable": "unavailable",
                           "conflicting_provider_records": "conflicting"}[s]
            ver = "verified" if prov_status == "documented" else "unverified"
            ref = f"PRV-{r.randrange(10**10):010d}"
            provenance = {"provider_statement": prov_status == "documented", "wallet_attribution": "provider_reported" if prov_status == "documented" else None}
            if prov_status == "conflicting":
                provenance["conflict"] = {"provider_amount": str(money(amount * 1.8)), "bank_amount": str(money(amount))}
            self.rows["digital_asset_events"].append((uuid.uuid4(), tid, c.id, txn_id, self.ext("DA"), self.source_ids["assets"], ref,
                                                      provider_name, True, event_type, r.choice(["BTC", "ETH", "USDT"]), money(amount),
                                                      when, prov_status, json.dumps(provenance), ver))
            if s == "duplicate_asset_event" and k == 0:
                self.rows["digital_asset_events"].append((uuid.uuid4(), tid, c.id, txn_id, self.ext("DA"), self.source_ids["assets"], ref,
                                                          provider_name, True, event_type, "BTC", money(amount), when, prov_status,
                                                          json.dumps(provenance), ver))

    def _doc(self, kind: str, checksum: str | None = None) -> tuple[uuid.UUID, str]:
        did = uuid.uuid4()
        chk = checksum or hashlib.sha256(f"{self.seed}:{did}".encode()).hexdigest()
        self.rows["documents"].append((did, self.tenant_id, f"synthetic/{chk}", f"{kind}.pdf", "application/pdf", 0, chk,
                                       "synthetic_generator", "confidential", "{}", "synthetic_metadata_only", True))
        return did, chk

    def _trade(self, c: Cust) -> None:
        r = self.r
        tid = self.tenant_id
        s = c.scenario
        n = r.randint(3, 7)
        direction = r.choice(["import", "export"])
        goods = "dates" if c.industry == "date_farming" else r.choice(list(GOODS))
        cp_kind = "ambiguous" if s == "ambiguous_counterparty" else "foreign"
        partner = r.choice(self.counterparties[cp_kind])[0]
        anomaly_idx = n - 1  # the scenario-specific record is the most recent mature one
        dup_checksum = None
        for k in range(n):
            if s == "delayed_document" and k == n - 1:
                m = self.cur_month
            else:
                m = self.months[min(len(self.months) - 3, int(k * (len(self.months) - 2) / n))]
            inv_date = self.ts(m).date()
            unit_price = GOODS[goods] * r.uniform(0.85, 1.15)
            qty = money(max(1.0, c.income * r.uniform(0.25, 0.9) / GOODS[goods]))
            currency = "USD" if (s == "currency_conversion" or r.random() < 0.4) else "OMR"
            declared = money(float(qty) * unit_price / float(FX[currency]))
            if s == "price_anomaly" and k == anomaly_idx:
                declared = money(float(declared) * r.choice([4.2, 5.0, 0.18]))
            declared_base = money(float(declared * FX[currency]))
            inv_fields = {"quantity": str(qty), "goods_category": goods, "consignee": c.name_en if direction == "import" else "buyer", "unit": "kg"}
            shp_fields = dict(inv_fields)
            if s == "contradictory_documents" and k == anomaly_idx:
                if r.random() < 0.5:
                    shp_fields["quantity"] = str(money(float(qty) * r.uniform(0.45, 0.7)))
                else:
                    shp_fields["goods_category"] = r.choice([g for g in GOODS if g != goods])
            inv_doc = shp_doc = None
            if not (s == "missing_invoice" and k == anomaly_idx) and not (s == "delayed_document" and k == n - 1):
                if s == "duplicate_document_upload" and k == anomaly_idx and dup_checksum:
                    inv_doc, _ = self._doc("invoice", dup_checksum)
                else:
                    inv_doc, chk = self._doc("invoice")
                    if k == anomaly_idx - 1:
                        dup_checksum = chk
            if not (s == "incomplete_shipment" and k == anomaly_idx) and not (s == "delayed_document" and k == n - 1):
                shp_doc, _ = self._doc("bill_of_lading")
            trid = uuid.uuid4()
            self.rows["trade_records"].append((
                trid, tid, c.id, self.ext("TR"), self.source_ids["trade"], direction, f"INV-{r.randrange(10**8)}", f"BL-{r.randrange(10**8)}",
                inv_date, inv_date + timedelta(days=r.randint(3, 20)), declared, currency, declared_base, goods, qty, "kg", partner,
                inv_doc, shp_doc, json.dumps(inv_fields), json.dumps(shp_fields),
                "complete" if inv_doc and shp_doc else ("missing_invoice" if not inv_doc else "missing_shipment"),
                "reconciled"))
            if s == "delayed_document" and k == n - 1:
                continue  # payment and documents not yet arrived (within grace period)
            pay_amount = float(declared)
            pay_currency = currency
            if s == "currency_conversion":
                pay_currency = "OMR"
                pay_amount = float(declared_base) * r.uniform(0.995, 1.005)
            if s == "amount_mismatch" and k == anomaly_idx:
                pay_amount *= r.choice([1.35, 1.6, 0.6])
            payer = partner
            if s == "third_party_payment" and k == anomaly_idx:
                payer = r.choice(self.counterparties["person"] + self.counterparties["buyer"])[0]
            when = datetime.combine(inv_date + timedelta(days=r.randint(2, 30)), datetime.min.time(), UTC) + timedelta(hours=10)
            if when.date() >= self.as_of:
                when = datetime.combine(self.as_of - timedelta(days=1), datetime.min.time(), UTC)
            acc = c.accounts[0]
            txn = self.txn(c, when, pay_amount, "debit" if direction == "import" else "credit", "wire", payer,
                           currency=pay_currency, desc=f"trade settlement {direction}", account=acc)
            self.rows["trade_payments"].append((uuid.uuid4(), tid, trid, txn, "stable_identifier"))

    def _screening(self) -> None:
        for en, ar in self.watchlist:
            for name in (en, ar):
                self.rows["screening_entries"].append((uuid.uuid4(), self.tenant_id,
                                                       "SYNTHETIC-TEST-WATCHLIST (not an authorised source)", True, name,
                                                       skeleton(name), "sanctions", self.source_ids["screening"]))

    def _upstream_alerts(self, custs: list[Cust]) -> None:
        r = self.r
        for c in r.sample(custs, 40):
            self.rows["alerts"].append((uuid.uuid4(), self.tenant_id, c.id, "upstream", f"UPS-{r.randrange(10**8):08d}", True,
                                        r.choice(["aml", "fraud"]), "routine_review", "open", "alert.title.upstream",
                                        json.dumps({"description": "Mandatory alert from upstream monitoring system (synthetic)"}),
                                        f"upstream:{c.id}", 1))


COPY_COLUMNS = {
    "entities": "id, tenant_id, entity_type, canonical_name, canonical_name_ar, registration_ref_hash, verification_status",
    "entity_aliases": "id, tenant_id, entity_id, alias, language, normalized, skeleton, source_id, verification_status",
    "entity_links": "id, tenant_id, src_entity_id, dst_entity_id, link_type, ownership_pct, evidence_id, source_id, valid_from, valid_to, confidence, verification_status",
    "customers": "id, tenant_id, external_id, entity_id, entity_type, status, onboarding_at, current_profile_version, branch_code, segment, display_name, display_name_ar, review_status",
    "customer_profiles": "id, tenant_id, customer_id, version, name_en, name_ar, occupation, industry, expected_monthly_volume, expected_activity, income_range, source_of_funds, residency, registration_number_enc, registration_number_hash, id_document_expiry, seasonal_business, effective_from, verification_status, last_verified_at, source_id, change_reason, field_provenance",
    "accounts": "id, tenant_id, customer_id, external_id, currency, product, opened_at, status, branch_code",
    "counterparties": "id, tenant_id, external_id, entity_id, display_name, cp_type, verified_status",
    "transactions": "id, tenant_id, account_id, customer_id, external_id, booked_at, amount, currency, amount_base, fx_rate, direction, channel, counterparty_id, source_id, reversal_of, description",
    "documents": "id, tenant_id, object_key, filename, content_type, size_bytes, checksum, source, classification, access_scope, scan_status, is_synthetic",
    "trade_records": "id, tenant_id, customer_id, external_id, source_id, direction, invoice_ref, shipment_ref, invoice_date, shipment_date, declared_amount, currency, declared_amount_base, goods_category, quantity, unit, counterparty_id, invoice_document_id, shipment_document_id, invoice_fields, shipment_fields, document_status, reconciliation_status",
    "trade_payments": "id, tenant_id, trade_record_id, transaction_id, match_type",
    "digital_asset_events": "id, tenant_id, customer_id, transaction_id, external_id, source_id, provider_ref, provider_name, provider_licensed, event_type, asset_symbol, amount_base, occurred_at, provenance_status, provenance, verification_status",
    "context_events": "id, tenant_id, customer_id, event_type, occurred_at, amount_base, one_off, description, verification_status, verified_at, source_id",
    "screening_entries": "id, tenant_id, list_name, is_synthetic, name, skeleton, category, source_id",
    "alerts": "id, tenant_id, customer_id, source, upstream_alert_id, mandatory, category, priority, status, title_key, details, dedup_key, occurrences",
}
LOAD_ORDER = ["entities", "entity_aliases", "entity_links", "customers", "customer_profiles", "accounts", "counterparties",
              "transactions", "documents", "trade_records", "trade_payments", "digital_asset_events", "context_events",
              "screening_entries", "alerts"]


def split_for(group: str, seed: int) -> str:
    h = int(hashlib.sha256(f"{seed}:{group}".encode()).hexdigest()[:8], 16) % 100
    return "train" if h < 60 else ("validation" if h < 80 else "test")


def load(tenant_id: uuid.UUID, seed: int = 20261212, n_customers: int = 50_000, as_of: date = date(2026, 12, 1)) -> dict:
    """Generate and bulk-load the population into a synthetic tenant (owner connection, COPY)."""
    engine = get_owner_engine()
    with engine.begin() as conn:
        t = conn.execute(text("SELECT is_synthetic FROM tenants WHERE id = :t"), {"t": tenant_id}).first()
        if t is None or not t[0]:
            raise ValueError("Synthetic data can only be generated into a tenant marked is_synthetic")
        existing = conn.execute(text("SELECT count(*) FROM customers WHERE tenant_id = :t"), {"t": tenant_id}).scalar()
        if existing:
            raise ValueError(f"Tenant already has {existing} customers; use a fresh synthetic tenant or reset it")
    g = Gen(tenant_id, seed, n_customers, as_of)
    stats = g.run()
    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        sources = [
            (g.source_ids["core"], "synthetic_core_banking", "Synthetic core banking feed", "core_banking"),
            (g.source_ids["kyc"], "synthetic_kyc", "Synthetic KYC system", "kyc_system"),
            (g.source_ids["trade"], "synthetic_trade_finance", "Synthetic trade finance documents", "trade_finance"),
            (g.source_ids["assets"], "synthetic_asset_provider", "Synthetic digital-asset provider feed", "asset_provider"),
            (g.source_ids["screening"], "synthetic_watchlist", "SYNTHETIC test watch-list (not an authorised source)", "screening_list"),
            (g.source_ids["upstream"], "synthetic_upstream_alerts", "Synthetic upstream monitoring alerts", "upstream_alerts"),
        ]
        for sid, code, name, kind in sources:
            cur.execute(
                "INSERT INTO sources (id, tenant_id, code, name, kind, schema_version, is_synthetic, authorized, available, refresh_frequency, last_received_at) "
                "VALUES (%s,%s,%s,%s,%s,'1',true,true,true,'daily',now())", (sid, tenant_id, code, name, kind))
        checksums = {}
        for table in LOAD_ORDER:
            rows = g.rows[table]
            if not rows:
                continue
            h = hashlib.sha256()
            with cur.copy(f"COPY {table} ({COPY_COLUMNS[table]}) FROM STDIN") as cp:
                for row in rows:
                    cp.write_row(row)
                    h.update(repr(row[0]).encode())
            checksums[table] = h.hexdigest()
        kind_source = {"customers": "kyc", "transactions": "core", "trade_records": "trade", "digital_asset_events": "assets"}
        for kind, src in kind_source.items():
            cur.execute(
                "INSERT INTO ingestion_batches (id, tenant_id, source_id, kind, filename, content_format, checksum, schema_version, status, "
                "mapping, rows_total, rows_valid, rows_rejected, rows_duplicate, rows_committed, received_at, validated_at, committed_at) "
                "VALUES (%s,%s,%s,%s,%s,'generator',%s,'1','committed','{}',%s,%s,0,0,%s,now(),now(),now())",
                (uuid.uuid4(), tenant_id, g.source_ids[src], kind, f"generator seed={seed}", checksums[kind],
                 len(g.rows[kind]), len(g.rows[kind]), len(g.rows[kind])))
        labels = [(tenant_id, DATASET_VERSION, seed, cid, group, split_for(group, seed), fam, scen, variant, route, action, why)
                  for cid, group, fam, scen, variant, route, action, why in g.rows["labels"]]
        with cur.copy("COPY evaluation.scenario_labels (tenant_id, dataset_version, seed, customer_id, group_id, split, family, "
                      "scenario, variant, expected_route, expected_action, rationale) FROM STDIN") as cp:
            for row in labels:
                cp.write_row(row)
        cur.execute(
            "UPDATE tenants SET settings = settings || %s::jsonb WHERE id = %s",
            (json.dumps({"analysis_as_of": datetime.combine(as_of, datetime.min.time(), UTC).isoformat(),
                         "dataset": {"version": DATASET_VERSION, "seed": seed, "customers": n_customers,
                                     "transactions": len(g.rows["transactions"]), "generated_at": datetime.now(UTC).isoformat()}}),
             tenant_id))
        raw.commit()
    finally:
        raw.close()
    stats["label_splits"] = dict(Counter(lbl[5] for lbl in labels))
    stats["expected_routes"] = dict(Counter(lbl[9] for lbl in labels))
    return stats
