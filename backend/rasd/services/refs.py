from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

_SEQ = {"CASE": "rasd_case_ref_seq", "VR": "rasd_vr_ref_seq", "RPT": "rasd_report_ref_seq"}


def next_ref(db: Session, kind: str) -> str:
    n = db.execute(text(f"SELECT nextval('{_SEQ[kind]}')")).scalar_one()
    return f"{kind}-{datetime.now(UTC).year}-{n:06d}"
