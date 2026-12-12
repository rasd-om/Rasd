"""Plain serialisation of ORM rows. Sensitive columns are never serialised by default."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

ALWAYS_HIDDEN = {
    "password_hash", "mfa_secret_enc", "registration_number_enc", "registration_number_hash", "token_hash",
    "csrf_hash", "registration_ref_hash", "object_key",
}


def jsonable(v: Any) -> Any:
    if isinstance(v, UUID):
        return str(v)
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, datetime | date):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: jsonable(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [jsonable(x) for x in v]
    return v


def to_dict(obj: Any, *, exclude: set[str] | None = None, only: set[str] | None = None) -> dict:
    if obj is None:
        return None  # type: ignore[return-value]
    hidden = ALWAYS_HIDDEN | (exclude or set())
    out = {}
    for col in obj.__table__.columns:
        name = col.key
        if name in hidden or (only is not None and name not in only):
            continue
        out[name] = jsonable(getattr(obj, name))
    return out


def mapping_dict(m: Any) -> dict:
    return {k: jsonable(v) for k, v in dict(m).items() if k not in ALWAYS_HIDDEN}
