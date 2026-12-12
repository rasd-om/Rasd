"""Runtime read access to the schema version (readiness probe).

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT SELECT ON alembic_version TO rasd_app")


def downgrade() -> None:
    op.execute("REVOKE SELECT ON alembic_version FROM rasd_app")
