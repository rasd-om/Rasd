"""Agent contract types (spec section 6/16)."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime

EVIDENCE_NS = uuid.UUID("6f1c2b8e-4f7d-4a51-9a3e-5e0c7a1d2b90")


@dataclass
class EvidenceSpec:
    kind: str
    source_table: str
    source_record_id: str
    observed_at: datetime
    summary_key: str
    params: dict = field(default_factory=dict)
    data: dict = field(default_factory=dict)
    source_version: int | None = None
    verification_status: str = "unverified"
    document_id: uuid.UUID | None = None

    def dedup_key(self) -> str:
        return f"{self.kind}:{self.source_table}:{self.source_record_id}:{self.source_version or 0}"

    def evidence_id(self, tenant_id: uuid.UUID) -> uuid.UUID:
        return uuid.uuid5(EVIDENCE_NS, f"{tenant_id}:{self.dedup_key()}")


@dataclass
class Signal:
    code: str
    agent: str
    kind: str  # risk | quality | context | info
    category: str  # aml, fraud, tbml, digital_asset, identity, data_quality, compliance
    direction: str  # supporting | opposing | neutral
    route_hint: str  # monitor | verification_needed | human_review
    next_action: str
    strength: float = 0.0
    confidence: str = "medium"
    verification_state: str = "unverified"
    params: dict = field(default_factory=dict)
    evidence: list[EvidenceSpec] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        d = asdict(self)
        d.pop("evidence")
        return d


@dataclass
class AgentOutput:
    agent: str
    agent_version: str
    status: str = "ok"  # ok, abstained, degraded, failed
    signals: list[Signal] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    uncertainty: str = "low"
    recommended_next_action: str | None = None
    duration_ms: float = 0.0
    error: str | None = None
    notes: list[str] = field(default_factory=list)
    side_effects: dict = field(default_factory=dict)
