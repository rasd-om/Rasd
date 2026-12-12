"""Hidden ground truth for the simulation benchmark.

Lives in the separate ``evaluation`` schema. The runtime role (rasd_app) has no privileges on this
schema; only the evaluator role used by benchmark scoring can read it. Nothing in the API reads it.
"""

from __future__ import annotations

import uuid

from sqlalchemy import BigInteger, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from rasd.models.base import Base


class ScenarioLabel(Base):
    __tablename__ = "scenario_labels"
    __table_args__ = (
        UniqueConstraint("tenant_id", "customer_id", name="uq_scenario_labels_customer"),
        {"schema": "evaluation"},
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(index=True)
    dataset_version: Mapped[str] = mapped_column(String(40))
    seed: Mapped[int] = mapped_column(BigInteger)
    customer_id: Mapped[uuid.UUID]
    group_id: Mapped[str] = mapped_column(String(40))
    split: Mapped[str] = mapped_column(String(12))  # train, validation, test
    family: Mapped[str] = mapped_column(String(30))
    scenario: Mapped[str] = mapped_column(String(60))
    variant: Mapped[str] = mapped_column(String(30), default="standard")
    expected_route: Mapped[str] = mapped_column(String(30))  # monitor, verification_needed, human_review
    expected_action: Mapped[str] = mapped_column(String(60))
    rationale: Mapped[str] = mapped_column(Text)
    review_worthy_month: Mapped[int | None] = mapped_column(Integer)
