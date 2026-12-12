"""Reference sequences and supporting indexes.

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

SEQUENCES = ("rasd_case_ref_seq", "rasd_vr_ref_seq", "rasd_report_ref_seq")


def upgrade() -> None:
    for s in SEQUENCES:
        op.execute(f"CREATE SEQUENCE IF NOT EXISTS {s} START 1000")
        op.execute(f"GRANT USAGE, SELECT ON SEQUENCE {s} TO rasd_app")
    op.execute("CREATE INDEX IF NOT EXISTS ix_txn_reversal_of ON transactions (tenant_id, reversal_of) WHERE reversal_of IS NOT NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_txn_tenant_booked ON transactions (tenant_id, booked_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_ra_current ON risk_assessments (tenant_id, customer_id) WHERE is_current")
    op.execute("CREATE INDEX IF NOT EXISTS ix_alerts_dedup_open ON alerts (tenant_id, dedup_key) WHERE status <> 'closed'")
    op.execute("CREATE INDEX IF NOT EXISTS ix_dq_dedup_open ON data_quality_issues (tenant_id, dedup_key) WHERE status NOT IN ('resolved','waived')")
    op.execute("CREATE INDEX IF NOT EXISTS ix_cases_customer_open ON cases (tenant_id, customer_id) WHERE status <> 'closed'")
    op.execute("CREATE INDEX IF NOT EXISTS ix_customers_priority ON customers (tenant_id, latest_priority, last_analyzed_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_audit_actor ON audit_events (tenant_id, actor_id, occurred_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_audit_resource ON audit_events (tenant_id, resource_type, resource_id)")


def downgrade() -> None:
    for idx in ("ix_txn_reversal_of", "ix_txn_tenant_booked", "ix_ra_current", "ix_alerts_dedup_open", "ix_dq_dedup_open",
                "ix_cases_customer_open", "ix_customers_priority", "ix_audit_actor", "ix_audit_resource"):
        op.execute(f"DROP INDEX IF EXISTS {idx}")
    for s in SEQUENCES:
        op.execute(f"DROP SEQUENCE IF EXISTS {s}")
