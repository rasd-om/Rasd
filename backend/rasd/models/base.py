from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKeyConstraint, MetaData, Numeric, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

Money = Numeric(18, 3)


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
    type_annotation_map = {
        dict: JSONB,
        list: JSONB,
        Decimal: Money,
        datetime: DateTime(timezone=True),
        uuid.UUID: UUID(as_uuid=True),
    }


class TenantScoped:
    """Every business table: UUID PK, tenant_id, timestamps, and a (tenant_id, id) key so that
    foreign keys from other tenant tables can include the tenant boundary."""

    __tenant_scoped__ = True

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), default=utcnow, onupdate=utcnow)

    @declared_attr.directive
    def __table_args__(cls):  # noqa: N805
        extra = getattr(cls, "__extra_args__", ())
        fks = tuple(
            ForeignKeyConstraint(["tenant_id", col], [f"{target}.tenant_id", f"{target}.id"], ondelete=ondelete)
            for col, target, ondelete in getattr(cls, "__tenant_fks__", ())
        )
        base = (
            UniqueConstraint("tenant_id", "id", name=f"uq_{cls.__tablename__}_tenant_id"),
            ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name=f"fk_{cls.__tablename__}_tenant"),
        )
        return base + fks + tuple(extra)
