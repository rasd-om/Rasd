"""initial schema

Revision ID: 0001
Revises: 
Create Date: 2026-12-12 12:30:05.466099
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql  # noqa: F401

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS evaluation")
    op.create_table('audit_events',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('actor_id', sa.UUID(), nullable=True),
    sa.Column('actor_name', sa.String(length=80), nullable=True),
    sa.Column('actor_roles', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('action', sa.String(length=80), nullable=False),
    sa.Column('resource_type', sa.String(length=60), nullable=False),
    sa.Column('resource_id', sa.String(length=80), nullable=True),
    sa.Column('outcome', sa.String(length=20), server_default=sa.text("'success'"), nullable=False),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('correlation_id', sa.String(length=64), nullable=True),
    sa.Column('ip', sa.String(length=64), nullable=True),
    sa.Column('change_summary', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('prev_hash', sa.String(length=64), nullable=True),
    sa.Column('hash', sa.String(length=64), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_events'))
    )
    op.create_index(op.f('ix_audit_events_action'), 'audit_events', ['action'], unique=False)
    op.create_index(op.f('ix_audit_events_tenant_id'), 'audit_events', ['tenant_id'], unique=False)
    op.create_index('ix_audit_tenant_time', 'audit_events', ['tenant_id', 'occurred_at'], unique=False)
    op.create_table('scenario_labels',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('dataset_version', sa.String(length=40), nullable=False),
    sa.Column('seed', sa.BigInteger(), nullable=False),
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('group_id', sa.String(length=40), nullable=False),
    sa.Column('split', sa.String(length=12), nullable=False),
    sa.Column('family', sa.String(length=30), nullable=False),
    sa.Column('scenario', sa.String(length=60), nullable=False),
    sa.Column('variant', sa.String(length=30), server_default=sa.text("'standard'"), nullable=False),
    sa.Column('expected_route', sa.String(length=30), nullable=False),
    sa.Column('expected_action', sa.String(length=60), nullable=False),
    sa.Column('rationale', sa.Text(), nullable=False),
    sa.Column('review_worthy_month', sa.Integer(), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_scenario_labels')),
    sa.UniqueConstraint('tenant_id', 'customer_id', name='uq_scenario_labels_customer'),
    schema='evaluation'
    )
    op.create_index(op.f('ix_evaluation_scenario_labels_tenant_id'), 'scenario_labels', ['tenant_id'], unique=False, schema='evaluation')
    op.create_table('tenants',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('code', sa.String(length=32), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('name_ar', sa.String(length=200), nullable=True),
    sa.Column('institution_type', sa.String(length=40), server_default=sa.text("'bank'"), nullable=False),
    sa.Column('jurisdiction', sa.String(length=8), server_default=sa.text("'OM'"), nullable=False),
    sa.Column('base_currency', sa.String(length=3), server_default=sa.text("'OMR'"), nullable=False),
    sa.Column('policy_version', sa.String(length=40), nullable=True),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
    sa.Column('is_synthetic', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('is_platform', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('settings', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_tenants')),
    sa.UniqueConstraint('code', name=op.f('uq_tenants_code'))
    )
    op.create_table('analysis_runs',
    sa.Column('subject_type', sa.String(length=30), server_default=sa.text("'customer'"), nullable=False),
    sa.Column('subject_id', sa.UUID(), nullable=False),
    sa.Column('trigger', sa.String(length=40), nullable=False),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'running'"), nullable=False),
    sa.Column('policy_version', sa.Integer(), nullable=False),
    sa.Column('engine_version', sa.String(length=20), nullable=False),
    sa.Column('input_snapshot', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=True),
    sa.Column('batch_ref', sa.String(length=80), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('duration_ms', sa.Float(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_analysis_runs_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_analysis_runs')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_analysis_runs_tenant_id')
    )
    op.create_index(op.f('ix_analysis_runs_batch_ref'), 'analysis_runs', ['batch_ref'], unique=False)
    op.create_index(op.f('ix_analysis_runs_tenant_id'), 'analysis_runs', ['tenant_id'], unique=False)
    op.create_index('ix_runs_subject', 'analysis_runs', ['tenant_id', 'subject_id', 'created_at'], unique=False)
    op.create_table('approvals',
    sa.Column('resource_type', sa.String(length=40), nullable=False),
    sa.Column('resource_id', sa.UUID(), nullable=False),
    sa.Column('resource_version', sa.Integer(), nullable=True),
    sa.Column('approver_id', sa.UUID(), nullable=False),
    sa.Column('decision', sa.String(length=20), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_approvals_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approvals')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_approvals_tenant_id')
    )
    op.create_index(op.f('ix_approvals_resource_id'), 'approvals', ['resource_id'], unique=False)
    op.create_index(op.f('ix_approvals_tenant_id'), 'approvals', ['tenant_id'], unique=False)
    op.create_table('documents',
    sa.Column('object_key', sa.String(length=300), nullable=False),
    sa.Column('filename', sa.String(length=255), nullable=False),
    sa.Column('content_type', sa.String(length=100), nullable=False),
    sa.Column('size_bytes', sa.BigInteger(), nullable=False),
    sa.Column('checksum', sa.String(length=64), nullable=False),
    sa.Column('source', sa.String(length=60), nullable=False),
    sa.Column('classification', sa.String(length=30), server_default=sa.text("'confidential'"), nullable=False),
    sa.Column('access_scope', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('retention_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('uploaded_by', sa.UUID(), nullable=True),
    sa.Column('scan_status', sa.String(length=30), server_default=sa.text("'pending'"), nullable=False),
    sa.Column('is_synthetic', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_documents_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_documents')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_documents_tenant_id')
    )
    op.create_index(op.f('ix_documents_checksum'), 'documents', ['checksum'], unique=False)
    op.create_index(op.f('ix_documents_tenant_id'), 'documents', ['tenant_id'], unique=False)
    op.create_table('entities',
    sa.Column('entity_type', sa.String(length=20), nullable=False),
    sa.Column('canonical_name', sa.String(length=300), nullable=False),
    sa.Column('canonical_name_ar', sa.String(length=300), nullable=True),
    sa.Column('registration_ref_hash', sa.String(length=64), nullable=True),
    sa.Column('verification_status', sa.String(length=20), server_default=sa.text("'unverified'"), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_entities_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_entities')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_entities_tenant_id')
    )
    op.create_index(op.f('ix_entities_registration_ref_hash'), 'entities', ['registration_ref_hash'], unique=False)
    op.create_index(op.f('ix_entities_tenant_id'), 'entities', ['tenant_id'], unique=False)
    op.create_table('evidence',
    sa.Column('subject_type', sa.String(length=40), nullable=False),
    sa.Column('subject_id', sa.UUID(), nullable=False),
    sa.Column('kind', sa.String(length=60), nullable=False),
    sa.Column('source_table', sa.String(length=60), nullable=False),
    sa.Column('source_record_id', sa.String(length=80), nullable=False),
    sa.Column('source_version', sa.Integer(), nullable=True),
    sa.Column('document_id', sa.UUID(), nullable=True),
    sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('summary', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('verification_status', sa.String(length=20), server_default=sa.text("'unverified'"), nullable=False),
    sa.Column('verified_by', sa.UUID(), nullable=True),
    sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('classification', sa.String(length=30), server_default=sa.text("'confidential'"), nullable=False),
    sa.Column('dedup_key', sa.String(length=200), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_evidence_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_evidence')),
    sa.UniqueConstraint('tenant_id', 'dedup_key', name='uq_evidence_dedup'),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_evidence_tenant_id')
    )
    op.create_index('ix_evidence_subject', 'evidence', ['tenant_id', 'subject_type', 'subject_id'], unique=False)
    op.create_index(op.f('ix_evidence_tenant_id'), 'evidence', ['tenant_id'], unique=False)
    op.create_table('exports',
    sa.Column('resource_type', sa.String(length=40), nullable=False),
    sa.Column('resource_id', sa.String(length=80), nullable=False),
    sa.Column('actor_id', sa.UUID(), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('export_format', sa.String(length=10), nullable=False),
    sa.Column('checksum', sa.String(length=64), nullable=False),
    sa.Column('row_count', sa.Integer(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_exports_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_exports')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_exports_tenant_id')
    )
    op.create_index(op.f('ix_exports_tenant_id'), 'exports', ['tenant_id'], unique=False)
    op.create_table('idempotency_records',
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('key', sa.String(length=120), nullable=False),
    sa.Column('method', sa.String(length=10), nullable=False),
    sa.Column('path', sa.String(length=300), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.Column('status_code', sa.Integer(), nullable=False),
    sa.Column('response', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_idempotency_records_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_idempotency_records')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_idempotency_records_tenant_id'),
    sa.UniqueConstraint('tenant_id', 'user_id', 'key', name='uq_idem_key')
    )
    op.create_index(op.f('ix_idempotency_records_tenant_id'), 'idempotency_records', ['tenant_id'], unique=False)
    op.create_table('identity_candidates',
    sa.Column('entity_a_id', sa.UUID(), nullable=False),
    sa.Column('entity_b_id', sa.UUID(), nullable=False),
    sa.Column('customer_a_id', sa.UUID(), nullable=True),
    sa.Column('customer_b_id', sa.UUID(), nullable=True),
    sa.Column('match_kind', sa.String(length=30), nullable=False),
    sa.Column('score', sa.Float(), nullable=False),
    sa.Column('confidence', sa.String(length=12), nullable=False),
    sa.Column('matched_fields', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('conflicts', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('status', sa.String(length=30), server_default=sa.text("'pending'"), nullable=False),
    sa.Column('decided_by', sa.UUID(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_identity_candidates_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_identity_candidates')),
    sa.UniqueConstraint('tenant_id', 'entity_a_id', 'entity_b_id', name='uq_identity_pair'),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_identity_candidates_tenant_id')
    )
    op.create_index(op.f('ix_identity_candidates_customer_a_id'), 'identity_candidates', ['customer_a_id'], unique=False)
    op.create_index(op.f('ix_identity_candidates_customer_b_id'), 'identity_candidates', ['customer_b_id'], unique=False)
    op.create_index(op.f('ix_identity_candidates_entity_a_id'), 'identity_candidates', ['entity_a_id'], unique=False)
    op.create_index(op.f('ix_identity_candidates_entity_b_id'), 'identity_candidates', ['entity_b_id'], unique=False)
    op.create_index(op.f('ix_identity_candidates_tenant_id'), 'identity_candidates', ['tenant_id'], unique=False)
    op.create_table('jobs',
    sa.Column('kind', sa.String(length=60), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'queued'"), nullable=False),
    sa.Column('priority', sa.Integer(), server_default=sa.text('100'), nullable=False),
    sa.Column('attempts', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('max_attempts', sa.Integer(), server_default=sa.text('3'), nullable=False),
    sa.Column('run_after', sa.DateTime(timezone=True), nullable=False),
    sa.Column('idempotency_key', sa.String(length=200), nullable=True),
    sa.Column('locked_by', sa.String(length=80), nullable=True),
    sa.Column('locked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('progress', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('result', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_jobs_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_jobs')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_jobs_tenant_id'),
    sa.UniqueConstraint('tenant_id', 'idempotency_key', name='uq_jobs_idempotency')
    )
    op.create_index('ix_jobs_status_run_after', 'jobs', ['status', 'run_after'], unique=False)
    op.create_index(op.f('ix_jobs_tenant_id'), 'jobs', ['tenant_id'], unique=False)
    op.create_table('model_versions',
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('version', sa.String(length=40), nullable=False),
    sa.Column('kind', sa.String(length=40), server_default=sa.text("'deterministic_rules'"), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('owner', sa.String(length=120), nullable=True),
    sa.Column('approved_by', sa.UUID(), nullable=True),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_model_versions_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_model_versions')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_model_versions_tenant_id'),
    sa.UniqueConstraint('tenant_id', 'name', 'version', name='uq_model_versions')
    )
    op.create_index(op.f('ix_model_versions_tenant_id'), 'model_versions', ['tenant_id'], unique=False)
    op.create_table('policies',
    sa.Column('name', sa.String(length=80), server_default=sa.text("'fusion'"), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=30), server_default=sa.text("'draft'"), nullable=False),
    sa.Column('config', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('change_reason', sa.Text(), nullable=True),
    sa.Column('proposed_by', sa.UUID(), nullable=True),
    sa.Column('approved_by', sa.UUID(), nullable=True),
    sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('activated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('effective_from', sa.DateTime(timezone=True), nullable=True),
    sa.Column('replay_result', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('based_on_version', sa.Integer(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_policies_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_policies')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_policies_tenant_id'),
    sa.UniqueConstraint('tenant_id', 'name', 'version', name='uq_policies_version')
    )
    op.create_index(op.f('ix_policies_tenant_id'), 'policies', ['tenant_id'], unique=False)
    op.create_table('screening_entries',
    sa.Column('list_name', sa.String(length=80), nullable=False),
    sa.Column('is_synthetic', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('name', sa.String(length=300), nullable=False),
    sa.Column('skeleton', sa.String(length=300), nullable=False),
    sa.Column('category', sa.String(length=40), nullable=False),
    sa.Column('source_id', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_screening_entries_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_screening_entries')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_screening_entries_tenant_id')
    )
    op.create_index(op.f('ix_screening_entries_skeleton'), 'screening_entries', ['skeleton'], unique=False)
    op.create_index(op.f('ix_screening_entries_tenant_id'), 'screening_entries', ['tenant_id'], unique=False)
    op.create_table('simulation_runs',
    sa.Column('dataset_version', sa.String(length=40), nullable=False),
    sa.Column('seed', sa.BigInteger(), nullable=False),
    sa.Column('engine_version', sa.String(length=20), nullable=False),
    sa.Column('policy_version', sa.Integer(), nullable=False),
    sa.Column('split', sa.String(length=20), server_default=sa.text("'test'"), nullable=False),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'queued'"), nullable=False),
    sa.Column('params', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('progress', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('hardware', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_simulation_runs_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_simulation_runs')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_simulation_runs_tenant_id')
    )
    op.create_index(op.f('ix_simulation_runs_tenant_id'), 'simulation_runs', ['tenant_id'], unique=False)
    op.create_table('sources',
    sa.Column('code', sa.String(length=60), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('kind', sa.String(length=40), nullable=False),
    sa.Column('schema_version', sa.String(length=20), server_default=sa.text("'1'"), nullable=False),
    sa.Column('is_synthetic', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('authorized', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('available', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('refresh_frequency', sa.String(length=40), nullable=True),
    sa.Column('last_received_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_sources_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sources')),
    sa.UniqueConstraint('tenant_id', 'code', name='uq_sources_code'),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_sources_tenant_id')
    )
    op.create_index(op.f('ix_sources_tenant_id'), 'sources', ['tenant_id'], unique=False)
    op.create_table('users',
    sa.Column('username', sa.String(length=80), nullable=False),
    sa.Column('display_name', sa.String(length=160), nullable=False),
    sa.Column('display_name_ar', sa.String(length=160), nullable=True),
    sa.Column('email', sa.String(length=200), nullable=True),
    sa.Column('idp_subject', sa.String(length=200), nullable=True),
    sa.Column('password_hash', sa.String(length=255), nullable=True),
    sa.Column('password_changed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('must_change_password', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('mfa_secret_enc', sa.Text(), nullable=True),
    sa.Column('mfa_enabled', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('failed_attempts', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_login_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('branch_code', sa.String(length=20), nullable=True),
    sa.Column('locale', sa.String(length=5), server_default=sa.text("'ar'"), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_users_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_users_tenant_id'),
    sa.UniqueConstraint('username', name='uq_users_username')
    )
    op.create_index(op.f('ix_users_tenant_id'), 'users', ['tenant_id'], unique=False)
    op.create_table('agent_results',
    sa.Column('run_id', sa.UUID(), nullable=False),
    sa.Column('agent', sa.String(length=30), nullable=False),
    sa.Column('agent_version', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('signals', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('evidence_ids', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('counterevidence_ids', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('missing_fields', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('uncertainty', sa.String(length=12), nullable=False),
    sa.Column('recommended_next_action', sa.String(length=60), nullable=True),
    sa.Column('duration_ms', sa.Float(), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'run_id'], ['analysis_runs.tenant_id', 'analysis_runs.id'], name=op.f('fk_agent_results_tenant_id_run_id_analysis_runs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_agent_results_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_agent_results')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_agent_results_tenant_id')
    )
    op.create_index(op.f('ix_agent_results_run_id'), 'agent_results', ['run_id'], unique=False)
    op.create_index(op.f('ix_agent_results_tenant_id'), 'agent_results', ['tenant_id'], unique=False)
    op.create_table('benchmark_results',
    sa.Column('simulation_run_id', sa.UUID(), nullable=False),
    sa.Column('system', sa.String(length=20), nullable=False),
    sa.Column('scope', sa.String(length=80), server_default=sa.text("'overall'"), nullable=False),
    sa.Column('n', sa.Integer(), nullable=False),
    sa.Column('tp', sa.Integer(), nullable=False),
    sa.Column('fp', sa.Integer(), nullable=False),
    sa.Column('tn', sa.Integer(), nullable=False),
    sa.Column('fn', sa.Integer(), nullable=False),
    sa.Column('metrics', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'simulation_run_id'], ['simulation_runs.tenant_id', 'simulation_runs.id'], name=op.f('fk_benchmark_results_tenant_id_simulation_run_id_simulation_runs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_benchmark_results_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_benchmark_results')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_benchmark_results_tenant_id')
    )
    op.create_index(op.f('ix_benchmark_results_simulation_run_id'), 'benchmark_results', ['simulation_run_id'], unique=False)
    op.create_index(op.f('ix_benchmark_results_tenant_id'), 'benchmark_results', ['tenant_id'], unique=False)
    op.create_table('counterparties',
    sa.Column('external_id', sa.String(length=64), nullable=False),
    sa.Column('entity_id', sa.UUID(), nullable=True),
    sa.Column('display_name', sa.String(length=300), nullable=False),
    sa.Column('cp_type', sa.String(length=30), nullable=False),
    sa.Column('verified_status', sa.String(length=20), server_default=sa.text("'unverified'"), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'entity_id'], ['entities.tenant_id', 'entities.id'], name=op.f('fk_counterparties_tenant_id_entity_id_entities')),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_counterparties_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_counterparties')),
    sa.UniqueConstraint('tenant_id', 'external_id', name='uq_counterparties_external'),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_counterparties_tenant_id')
    )
    op.create_index(op.f('ix_counterparties_tenant_id'), 'counterparties', ['tenant_id'], unique=False)
    op.create_table('customers',
    sa.Column('external_id', sa.String(length=64), nullable=False),
    sa.Column('entity_id', sa.UUID(), nullable=True),
    sa.Column('entity_type', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
    sa.Column('onboarding_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('current_profile_version', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('branch_code', sa.String(length=20), nullable=True),
    sa.Column('segment', sa.String(length=40), nullable=True),
    sa.Column('display_name', sa.String(length=300), nullable=False),
    sa.Column('display_name_ar', sa.String(length=300), nullable=True),
    sa.Column('quality_score', sa.Float(), nullable=True),
    sa.Column('review_status', sa.String(length=30), server_default=sa.text("'not_reviewed'"), nullable=False),
    sa.Column('latest_priority', sa.String(length=30), nullable=True),
    sa.Column('latest_assessment_id', sa.UUID(), nullable=True),
    sa.Column('last_analyzed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'entity_id'], ['entities.tenant_id', 'entities.id'], name=op.f('fk_customers_tenant_id_entity_id_entities')),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_customers_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_customers')),
    sa.UniqueConstraint('tenant_id', 'external_id', name='uq_customers_external'),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_customers_tenant_id')
    )
    op.create_index(op.f('ix_customers_branch_code'), 'customers', ['branch_code'], unique=False)
    op.create_index(op.f('ix_customers_latest_priority'), 'customers', ['latest_priority'], unique=False)
    op.create_index(op.f('ix_customers_tenant_id'), 'customers', ['tenant_id'], unique=False)
    op.create_table('entity_aliases',
    sa.Column('entity_id', sa.UUID(), nullable=False),
    sa.Column('alias', sa.String(length=300), nullable=False),
    sa.Column('language', sa.String(length=5), nullable=False),
    sa.Column('normalized', sa.String(length=300), nullable=False),
    sa.Column('skeleton', sa.String(length=300), nullable=False),
    sa.Column('source_id', sa.UUID(), nullable=True),
    sa.Column('verification_status', sa.String(length=20), server_default=sa.text("'unverified'"), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'entity_id'], ['entities.tenant_id', 'entities.id'], name=op.f('fk_entity_aliases_tenant_id_entity_id_entities'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_entity_aliases_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_entity_aliases')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_entity_aliases_tenant_id')
    )
    op.create_index(op.f('ix_entity_aliases_entity_id'), 'entity_aliases', ['entity_id'], unique=False)
    op.create_index(op.f('ix_entity_aliases_skeleton'), 'entity_aliases', ['skeleton'], unique=False)
    op.create_index(op.f('ix_entity_aliases_tenant_id'), 'entity_aliases', ['tenant_id'], unique=False)
    op.create_table('entity_links',
    sa.Column('src_entity_id', sa.UUID(), nullable=False),
    sa.Column('dst_entity_id', sa.UUID(), nullable=False),
    sa.Column('link_type', sa.String(length=30), nullable=False),
    sa.Column('ownership_pct', sa.Numeric(precision=18, scale=3), nullable=True),
    sa.Column('evidence_id', sa.UUID(), nullable=True),
    sa.Column('source_id', sa.UUID(), nullable=True),
    sa.Column('valid_from', sa.Date(), nullable=True),
    sa.Column('valid_to', sa.Date(), nullable=True),
    sa.Column('confidence', sa.String(length=12), server_default=sa.text("'medium'"), nullable=False),
    sa.Column('verification_status', sa.String(length=20), server_default=sa.text("'unverified'"), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'dst_entity_id'], ['entities.tenant_id', 'entities.id'], name=op.f('fk_entity_links_tenant_id_dst_entity_id_entities'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id', 'src_entity_id'], ['entities.tenant_id', 'entities.id'], name=op.f('fk_entity_links_tenant_id_src_entity_id_entities'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_entity_links_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_entity_links')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_entity_links_tenant_id')
    )
    op.create_index(op.f('ix_entity_links_dst_entity_id'), 'entity_links', ['dst_entity_id'], unique=False)
    op.create_index(op.f('ix_entity_links_src_entity_id'), 'entity_links', ['src_entity_id'], unique=False)
    op.create_index(op.f('ix_entity_links_tenant_id'), 'entity_links', ['tenant_id'], unique=False)
    op.create_table('ingestion_batches',
    sa.Column('source_id', sa.UUID(), nullable=False),
    sa.Column('kind', sa.String(length=30), nullable=False),
    sa.Column('filename', sa.String(length=255), nullable=True),
    sa.Column('content_format', sa.String(length=10), nullable=False),
    sa.Column('checksum', sa.String(length=64), nullable=False),
    sa.Column('schema_version', sa.String(length=20), server_default=sa.text("'1'"), nullable=False),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'staged'"), nullable=False),
    sa.Column('mapping', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('rows_total', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('rows_valid', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('rows_rejected', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('rows_duplicate', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('rows_committed', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('validated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('committed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('object_key', sa.String(length=300), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'source_id'], ['sources.tenant_id', 'sources.id'], name=op.f('fk_ingestion_batches_tenant_id_source_id_sources')),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_ingestion_batches_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ingestion_batches')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_ingestion_batches_tenant_id'),
    sa.UniqueConstraint('tenant_id', 'source_id', 'checksum', 'kind', name='uq_batch_checksum')
    )
    op.create_index(op.f('ix_ingestion_batches_tenant_id'), 'ingestion_batches', ['tenant_id'], unique=False)
    op.create_table('notifications',
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('kind', sa.String(length=60), nullable=False),
    sa.Column('title_key', sa.String(length=120), nullable=False),
    sa.Column('params', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('link', sa.String(length=300), nullable=True),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'user_id'], ['users.tenant_id', 'users.id'], name=op.f('fk_notifications_tenant_id_user_id_users'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_notifications_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_notifications')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_notifications_tenant_id')
    )
    op.create_index(op.f('ix_notifications_tenant_id'), 'notifications', ['tenant_id'], unique=False)
    op.create_index(op.f('ix_notifications_user_id'), 'notifications', ['user_id'], unique=False)
    op.create_table('sessions',
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('csrf_hash', sa.String(length=64), nullable=False),
    sa.Column('mfa_passed', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ip', sa.String(length=64), nullable=True),
    sa.Column('user_agent', sa.String(length=300), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'user_id'], ['users.tenant_id', 'users.id'], name=op.f('fk_sessions_tenant_id_user_id_users'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_sessions_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sessions')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_sessions_tenant_id'),
    sa.UniqueConstraint('token_hash', name=op.f('uq_sessions_token_hash'))
    )
    op.create_index(op.f('ix_sessions_tenant_id'), 'sessions', ['tenant_id'], unique=False)
    op.create_index(op.f('ix_sessions_user_id'), 'sessions', ['user_id'], unique=False)
    op.create_table('user_roles',
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('role', sa.String(length=40), nullable=False),
    sa.Column('scope', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('granted_by', sa.UUID(), nullable=True),
    sa.Column('active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'user_id'], ['users.tenant_id', 'users.id'], name=op.f('fk_user_roles_tenant_id_user_id_users'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_user_roles_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_user_roles')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_user_roles_tenant_id'),
    sa.UniqueConstraint('tenant_id', 'user_id', 'role', name='uq_user_roles_user_role')
    )
    op.create_index(op.f('ix_user_roles_tenant_id'), 'user_roles', ['tenant_id'], unique=False)
    op.create_index(op.f('ix_user_roles_user_id'), 'user_roles', ['user_id'], unique=False)
    op.create_table('accounts',
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('external_id', sa.String(length=64), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('product', sa.String(length=40), nullable=False),
    sa.Column('opened_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
    sa.Column('branch_code', sa.String(length=20), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'customer_id'], ['customers.tenant_id', 'customers.id'], name=op.f('fk_accounts_tenant_id_customer_id_customers'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_accounts_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_accounts')),
    sa.UniqueConstraint('tenant_id', 'external_id', name='uq_accounts_external'),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_accounts_tenant_id')
    )
    op.create_index(op.f('ix_accounts_customer_id'), 'accounts', ['customer_id'], unique=False)
    op.create_index(op.f('ix_accounts_tenant_id'), 'accounts', ['tenant_id'], unique=False)
    op.create_table('alerts',
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('upstream_alert_id', sa.String(length=80), nullable=True),
    sa.Column('mandatory', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('category', sa.String(length=30), nullable=False),
    sa.Column('priority', sa.String(length=30), nullable=False),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'open'"), nullable=False),
    sa.Column('title_key', sa.String(length=120), nullable=False),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('run_id', sa.UUID(), nullable=True),
    sa.Column('assessment_id', sa.UUID(), nullable=True),
    sa.Column('dedup_key', sa.String(length=200), nullable=False),
    sa.Column('case_id', sa.UUID(), nullable=True),
    sa.Column('assigned_to', sa.UUID(), nullable=True),
    sa.Column('occurrences', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'customer_id'], ['customers.tenant_id', 'customers.id'], name=op.f('fk_alerts_tenant_id_customer_id_customers'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_alerts_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_alerts')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_alerts_tenant_id')
    )
    op.create_index(op.f('ix_alerts_case_id'), 'alerts', ['case_id'], unique=False)
    op.create_index(op.f('ix_alerts_customer_id'), 'alerts', ['customer_id'], unique=False)
    op.create_index(op.f('ix_alerts_dedup_key'), 'alerts', ['dedup_key'], unique=False)
    op.create_index(op.f('ix_alerts_tenant_id'), 'alerts', ['tenant_id'], unique=False)
    op.create_index('ix_alerts_tenant_status_priority', 'alerts', ['tenant_id', 'status', 'priority'], unique=False)
    op.create_table('behavior_snapshots',
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('baseline_version', sa.Integer(), nullable=False),
    sa.Column('feature_version', sa.String(length=20), nullable=False),
    sa.Column('window_start', sa.DateTime(timezone=True), nullable=False),
    sa.Column('window_end', sa.DateTime(timezone=True), nullable=False),
    sa.Column('baseline', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('uncertainty', sa.String(length=12), nullable=False),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
    sa.Column('basis', sa.String(length=40), server_default=sa.text("'historical'"), nullable=False),
    sa.Column('last_verified_context', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('proposed_by', sa.UUID(), nullable=True),
    sa.Column('approved_by', sa.UUID(), nullable=True),
    sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'customer_id'], ['customers.tenant_id', 'customers.id'], name=op.f('fk_behavior_snapshots_tenant_id_customer_id_customers'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_behavior_snapshots_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_behavior_snapshots')),
    sa.UniqueConstraint('tenant_id', 'customer_id', 'baseline_version', name='uq_behavior_version'),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_behavior_snapshots_tenant_id')
    )
    op.create_index(op.f('ix_behavior_snapshots_customer_id'), 'behavior_snapshots', ['customer_id'], unique=False)
    op.create_index(op.f('ix_behavior_snapshots_tenant_id'), 'behavior_snapshots', ['tenant_id'], unique=False)
    op.create_table('cases',
    sa.Column('reference', sa.String(length=30), nullable=False),
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('status', sa.String(length=30), server_default=sa.text("'new'"), nullable=False),
    sa.Column('priority', sa.String(length=30), nullable=False),
    sa.Column('categories', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('owner_id', sa.UUID(), nullable=True),
    sa.Column('opened_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('sla_due_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('status_changed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('proposed_outcome', sa.String(length=40), nullable=True),
    sa.Column('proposed_by', sa.UUID(), nullable=True),
    sa.Column('outcome', sa.String(length=40), nullable=True),
    sa.Column('decision_reason', sa.Text(), nullable=True),
    sa.Column('committee_required', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('overdue_escalated', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('human_seconds', sa.Float(), nullable=False),
    sa.Column('external_wait_seconds', sa.Float(), nullable=False),
    sa.Column('machine_seconds', sa.Float(), nullable=False),
    sa.Column('latest_assessment_id', sa.UUID(), nullable=True),
    sa.Column('lock_version', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'customer_id'], ['customers.tenant_id', 'customers.id'], name=op.f('fk_cases_tenant_id_customer_id_customers')),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_cases_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cases')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_cases_tenant_id'),
    sa.UniqueConstraint('tenant_id', 'reference', name='uq_cases_reference')
    )
    op.create_index(op.f('ix_cases_customer_id'), 'cases', ['customer_id'], unique=False)
    op.create_index(op.f('ix_cases_owner_id'), 'cases', ['owner_id'], unique=False)
    op.create_index(op.f('ix_cases_tenant_id'), 'cases', ['tenant_id'], unique=False)
    op.create_index('ix_cases_tenant_status_priority', 'cases', ['tenant_id', 'status', 'priority'], unique=False)
    op.create_table('context_events',
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('event_type', sa.String(length=40), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('amount_base', sa.Numeric(precision=18, scale=3), nullable=True),
    sa.Column('one_off', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('verification_status', sa.String(length=20), server_default=sa.text("'unverified'"), nullable=False),
    sa.Column('evidence_id', sa.UUID(), nullable=True),
    sa.Column('verified_by', sa.UUID(), nullable=True),
    sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('source_id', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'customer_id'], ['customers.tenant_id', 'customers.id'], name=op.f('fk_context_events_tenant_id_customer_id_customers'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_context_events_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_context_events')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_context_events_tenant_id')
    )
    op.create_index(op.f('ix_context_events_customer_id'), 'context_events', ['customer_id'], unique=False)
    op.create_index(op.f('ix_context_events_tenant_id'), 'context_events', ['tenant_id'], unique=False)
    op.create_table('customer_profiles',
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('name_en', sa.String(length=300), nullable=True),
    sa.Column('name_ar', sa.String(length=300), nullable=True),
    sa.Column('occupation', sa.String(length=120), nullable=True),
    sa.Column('industry', sa.String(length=120), nullable=True),
    sa.Column('expected_monthly_volume', sa.Numeric(precision=18, scale=3), nullable=True),
    sa.Column('expected_activity', sa.Text(), nullable=True),
    sa.Column('income_range', sa.String(length=40), nullable=True),
    sa.Column('source_of_funds', sa.String(length=120), nullable=True),
    sa.Column('residency', sa.String(length=40), nullable=True),
    sa.Column('registration_number_enc', sa.Text(), nullable=True),
    sa.Column('registration_number_hash', sa.String(length=64), nullable=True),
    sa.Column('id_document_expiry', sa.Date(), nullable=True),
    sa.Column('seasonal_business', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('effective_from', sa.DateTime(timezone=True), nullable=False),
    sa.Column('effective_to', sa.DateTime(timezone=True), nullable=True),
    sa.Column('verification_status', sa.String(length=20), server_default=sa.text("'unverified'"), nullable=False),
    sa.Column('last_verified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('verified_by', sa.UUID(), nullable=True),
    sa.Column('source_id', sa.UUID(), nullable=True),
    sa.Column('change_reason', sa.Text(), nullable=True),
    sa.Column('field_provenance', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'customer_id'], ['customers.tenant_id', 'customers.id'], name=op.f('fk_customer_profiles_tenant_id_customer_id_customers'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_customer_profiles_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_customer_profiles')),
    sa.UniqueConstraint('tenant_id', 'customer_id', 'version', name='uq_profiles_version'),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_customer_profiles_tenant_id')
    )
    op.create_index(op.f('ix_customer_profiles_customer_id'), 'customer_profiles', ['customer_id'], unique=False)
    op.create_index(op.f('ix_customer_profiles_registration_number_hash'), 'customer_profiles', ['registration_number_hash'], unique=False)
    op.create_index(op.f('ix_customer_profiles_tenant_id'), 'customer_profiles', ['tenant_id'], unique=False)
    op.create_table('data_quality_issues',
    sa.Column('customer_id', sa.UUID(), nullable=True),
    sa.Column('record_type', sa.String(length=40), server_default=sa.text("'customer_profile'"), nullable=False),
    sa.Column('record_id', sa.UUID(), nullable=True),
    sa.Column('field', sa.String(length=80), nullable=True),
    sa.Column('issue_type', sa.String(length=30), nullable=False),
    sa.Column('severity', sa.String(length=10), server_default=sa.text("'medium'"), nullable=False),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'open'"), nullable=False),
    sa.Column('owner_id', sa.UUID(), nullable=True),
    sa.Column('due_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('source_id', sa.UUID(), nullable=True),
    sa.Column('last_verified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('dedup_key', sa.String(length=200), nullable=False),
    sa.Column('verification_request_id', sa.UUID(), nullable=True),
    sa.Column('resolution', sa.Text(), nullable=True),
    sa.Column('resolved_by', sa.UUID(), nullable=True),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'customer_id'], ['customers.tenant_id', 'customers.id'], name=op.f('fk_data_quality_issues_tenant_id_customer_id_customers'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_data_quality_issues_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_data_quality_issues')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_data_quality_issues_tenant_id')
    )
    op.create_index(op.f('ix_data_quality_issues_customer_id'), 'data_quality_issues', ['customer_id'], unique=False)
    op.create_index(op.f('ix_data_quality_issues_tenant_id'), 'data_quality_issues', ['tenant_id'], unique=False)
    op.create_index('ix_dq_tenant_status', 'data_quality_issues', ['tenant_id', 'status', 'severity'], unique=False)
    op.create_table('digital_asset_events',
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('transaction_id', sa.UUID(), nullable=True),
    sa.Column('external_id', sa.String(length=64), nullable=False),
    sa.Column('source_id', sa.UUID(), nullable=False),
    sa.Column('provider_ref', sa.String(length=80), nullable=True),
    sa.Column('provider_name', sa.String(length=120), nullable=True),
    sa.Column('provider_licensed', sa.Boolean(), nullable=True),
    sa.Column('event_type', sa.String(length=30), nullable=False),
    sa.Column('asset_symbol', sa.String(length=20), nullable=True),
    sa.Column('amount_base', sa.Numeric(precision=18, scale=3), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('provenance_status', sa.String(length=20), nullable=False),
    sa.Column('provenance', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('verification_status', sa.String(length=20), server_default=sa.text("'unverified'"), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'customer_id'], ['customers.tenant_id', 'customers.id'], name=op.f('fk_digital_asset_events_tenant_id_customer_id_customers'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_digital_asset_events_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_digital_asset_events')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_digital_asset_events_tenant_id'),
    sa.UniqueConstraint('tenant_id', 'source_id', 'external_id', name='uq_dae_source_external')
    )
    op.create_index(op.f('ix_digital_asset_events_customer_id'), 'digital_asset_events', ['customer_id'], unique=False)
    op.create_index(op.f('ix_digital_asset_events_tenant_id'), 'digital_asset_events', ['tenant_id'], unique=False)
    op.create_index(op.f('ix_digital_asset_events_transaction_id'), 'digital_asset_events', ['transaction_id'], unique=False)
    op.create_table('ingestion_errors',
    sa.Column('batch_id', sa.UUID(), nullable=False),
    sa.Column('row_number', sa.Integer(), nullable=False),
    sa.Column('error_code', sa.String(length=40), nullable=False),
    sa.Column('field', sa.String(length=80), nullable=True),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('raw', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'batch_id'], ['ingestion_batches.tenant_id', 'ingestion_batches.id'], name=op.f('fk_ingestion_errors_tenant_id_batch_id_ingestion_batches'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_ingestion_errors_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ingestion_errors')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_ingestion_errors_tenant_id')
    )
    op.create_index(op.f('ix_ingestion_errors_batch_id'), 'ingestion_errors', ['batch_id'], unique=False)
    op.create_index(op.f('ix_ingestion_errors_tenant_id'), 'ingestion_errors', ['tenant_id'], unique=False)
    op.create_table('risk_assessments',
    sa.Column('run_id', sa.UUID(), nullable=False),
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('policy_version', sa.Integer(), nullable=False),
    sa.Column('risk_indicator_score', sa.Float(), nullable=False),
    sa.Column('data_quality_score', sa.Float(), nullable=False),
    sa.Column('evidence_sufficiency', sa.String(length=12), nullable=False),
    sa.Column('route', sa.String(length=30), nullable=False),
    sa.Column('priority', sa.String(length=30), nullable=False),
    sa.Column('recommended_next_action', sa.String(length=60), nullable=False),
    sa.Column('categories', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('rationale', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('contradictions', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('degraded_agents', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('is_current', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'customer_id'], ['customers.tenant_id', 'customers.id'], name=op.f('fk_risk_assessments_tenant_id_customer_id_customers'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id', 'run_id'], ['analysis_runs.tenant_id', 'analysis_runs.id'], name=op.f('fk_risk_assessments_tenant_id_run_id_analysis_runs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_risk_assessments_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_risk_assessments')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_risk_assessments_tenant_id')
    )
    op.create_index(op.f('ix_risk_assessments_customer_id'), 'risk_assessments', ['customer_id'], unique=False)
    op.create_index(op.f('ix_risk_assessments_run_id'), 'risk_assessments', ['run_id'], unique=False)
    op.create_index(op.f('ix_risk_assessments_tenant_id'), 'risk_assessments', ['tenant_id'], unique=False)
    op.create_table('trade_records',
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('external_id', sa.String(length=64), nullable=False),
    sa.Column('source_id', sa.UUID(), nullable=False),
    sa.Column('direction', sa.String(length=10), nullable=False),
    sa.Column('invoice_ref', sa.String(length=64), nullable=True),
    sa.Column('shipment_ref', sa.String(length=64), nullable=True),
    sa.Column('invoice_date', sa.Date(), nullable=True),
    sa.Column('shipment_date', sa.Date(), nullable=True),
    sa.Column('declared_amount', sa.Numeric(precision=18, scale=3), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('declared_amount_base', sa.Numeric(precision=18, scale=3), nullable=False),
    sa.Column('goods_category', sa.String(length=80), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=18, scale=3), nullable=True),
    sa.Column('unit', sa.String(length=20), nullable=True),
    sa.Column('counterparty_id', sa.UUID(), nullable=True),
    sa.Column('invoice_document_id', sa.UUID(), nullable=True),
    sa.Column('shipment_document_id', sa.UUID(), nullable=True),
    sa.Column('invoice_fields', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('shipment_fields', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('document_status', sa.String(length=30), server_default=sa.text("'pending'"), nullable=False),
    sa.Column('reconciliation_status', sa.String(length=30), server_default=sa.text("'unreconciled'"), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'customer_id'], ['customers.tenant_id', 'customers.id'], name=op.f('fk_trade_records_tenant_id_customer_id_customers'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_trade_records_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_trade_records')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_trade_records_tenant_id'),
    sa.UniqueConstraint('tenant_id', 'source_id', 'external_id', name='uq_trade_source_external')
    )
    op.create_index(op.f('ix_trade_records_customer_id'), 'trade_records', ['customer_id'], unique=False)
    op.create_index(op.f('ix_trade_records_tenant_id'), 'trade_records', ['tenant_id'], unique=False)
    op.create_table('verification_requests',
    sa.Column('reference', sa.String(length=30), nullable=False),
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('case_id', sa.UUID(), nullable=True),
    sa.Column('quality_issue_ids', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('requested_fields', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('requested_documents', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('instructions', sa.Text(), nullable=True),
    sa.Column('reason_code', sa.String(length=60), nullable=False),
    sa.Column('recipient_id', sa.UUID(), nullable=True),
    sa.Column('branch_code', sa.String(length=20), nullable=True),
    sa.Column('due_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'open'"), nullable=False),
    sa.Column('requested_by', sa.UUID(), nullable=False),
    sa.Column('overdue_escalated', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'customer_id'], ['customers.tenant_id', 'customers.id'], name=op.f('fk_verification_requests_tenant_id_customer_id_customers'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_verification_requests_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_verification_requests')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_verification_requests_tenant_id')
    )
    op.create_index(op.f('ix_verification_requests_case_id'), 'verification_requests', ['case_id'], unique=False)
    op.create_index(op.f('ix_verification_requests_customer_id'), 'verification_requests', ['customer_id'], unique=False)
    op.create_index(op.f('ix_verification_requests_recipient_id'), 'verification_requests', ['recipient_id'], unique=False)
    op.create_index(op.f('ix_verification_requests_tenant_id'), 'verification_requests', ['tenant_id'], unique=False)
    op.create_index('ix_vr_tenant_recipient_status', 'verification_requests', ['tenant_id', 'recipient_id', 'status'], unique=False)
    op.create_table('case_alerts',
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('alert_id', sa.UUID(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'alert_id'], ['alerts.tenant_id', 'alerts.id'], name=op.f('fk_case_alerts_tenant_id_alert_id_alerts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id', 'case_id'], ['cases.tenant_id', 'cases.id'], name=op.f('fk_case_alerts_tenant_id_case_id_cases'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_case_alerts_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_case_alerts')),
    sa.UniqueConstraint('tenant_id', 'case_id', 'alert_id', name='uq_case_alert'),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_case_alerts_tenant_id')
    )
    op.create_index(op.f('ix_case_alerts_alert_id'), 'case_alerts', ['alert_id'], unique=False)
    op.create_index(op.f('ix_case_alerts_case_id'), 'case_alerts', ['case_id'], unique=False)
    op.create_index(op.f('ix_case_alerts_tenant_id'), 'case_alerts', ['tenant_id'], unique=False)
    op.create_table('case_assignments',
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('assignment_role', sa.String(length=30), nullable=False),
    sa.Column('assigned_by', sa.UUID(), nullable=True),
    sa.Column('active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'case_id'], ['cases.tenant_id', 'cases.id'], name=op.f('fk_case_assignments_tenant_id_case_id_cases'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id', 'user_id'], ['users.tenant_id', 'users.id'], name=op.f('fk_case_assignments_tenant_id_user_id_users')),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_case_assignments_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_case_assignments')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_case_assignments_tenant_id')
    )
    op.create_index(op.f('ix_case_assignments_case_id'), 'case_assignments', ['case_id'], unique=False)
    op.create_index(op.f('ix_case_assignments_tenant_id'), 'case_assignments', ['tenant_id'], unique=False)
    op.create_index(op.f('ix_case_assignments_user_id'), 'case_assignments', ['user_id'], unique=False)
    op.create_table('case_events',
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('event_type', sa.String(length=40), nullable=False),
    sa.Column('from_status', sa.String(length=30), nullable=True),
    sa.Column('to_status', sa.String(length=30), nullable=True),
    sa.Column('actor_id', sa.UUID(), nullable=True),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'case_id'], ['cases.tenant_id', 'cases.id'], name=op.f('fk_case_events_tenant_id_case_id_cases'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_case_events_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_case_events')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_case_events_tenant_id')
    )
    op.create_index(op.f('ix_case_events_case_id'), 'case_events', ['case_id'], unique=False)
    op.create_index(op.f('ix_case_events_tenant_id'), 'case_events', ['tenant_id'], unique=False)
    op.create_table('case_notes',
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('author_id', sa.UUID(), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('confidential', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'case_id'], ['cases.tenant_id', 'cases.id'], name=op.f('fk_case_notes_tenant_id_case_id_cases'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_case_notes_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_case_notes')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_case_notes_tenant_id')
    )
    op.create_index(op.f('ix_case_notes_case_id'), 'case_notes', ['case_id'], unique=False)
    op.create_index(op.f('ix_case_notes_tenant_id'), 'case_notes', ['tenant_id'], unique=False)
    op.create_table('case_tasks',
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('assignee_id', sa.UUID(), nullable=True),
    sa.Column('due_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'open'"), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'case_id'], ['cases.tenant_id', 'cases.id'], name=op.f('fk_case_tasks_tenant_id_case_id_cases'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_case_tasks_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_case_tasks')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_case_tasks_tenant_id')
    )
    op.create_index(op.f('ix_case_tasks_case_id'), 'case_tasks', ['case_id'], unique=False)
    op.create_index(op.f('ix_case_tasks_tenant_id'), 'case_tasks', ['tenant_id'], unique=False)
    op.create_table('committee_decisions',
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('member_id', sa.UUID(), nullable=False),
    sa.Column('round', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('decision', sa.String(length=40), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'case_id'], ['cases.tenant_id', 'cases.id'], name=op.f('fk_committee_decisions_tenant_id_case_id_cases'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_committee_decisions_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_committee_decisions')),
    sa.UniqueConstraint('tenant_id', 'case_id', 'member_id', 'round', name='uq_committee_vote'),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_committee_decisions_tenant_id')
    )
    op.create_index(op.f('ix_committee_decisions_case_id'), 'committee_decisions', ['case_id'], unique=False)
    op.create_index(op.f('ix_committee_decisions_tenant_id'), 'committee_decisions', ['tenant_id'], unique=False)
    op.create_table('reports',
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('reference', sa.String(length=30), nullable=False),
    sa.Column('kind', sa.String(length=30), nullable=False),
    sa.Column('status', sa.String(length=30), server_default=sa.text("'draft'"), nullable=False),
    sa.Column('current_version', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('author_id', sa.UUID(), nullable=False),
    sa.Column('approver_id', sa.UUID(), nullable=True),
    sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('submitted_externally', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'case_id'], ['cases.tenant_id', 'cases.id'], name=op.f('fk_reports_tenant_id_case_id_cases'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_reports_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_reports')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_reports_tenant_id')
    )
    op.create_index(op.f('ix_reports_case_id'), 'reports', ['case_id'], unique=False)
    op.create_index(op.f('ix_reports_tenant_id'), 'reports', ['tenant_id'], unique=False)
    op.create_table('transactions',
    sa.Column('account_id', sa.UUID(), nullable=False),
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('external_id', sa.String(length=64), nullable=False),
    sa.Column('booked_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('amount', sa.Numeric(precision=18, scale=3), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('amount_base', sa.Numeric(precision=18, scale=3), nullable=False),
    sa.Column('fx_rate', sa.Numeric(precision=18, scale=3), nullable=True),
    sa.Column('direction', sa.String(length=6), nullable=False),
    sa.Column('channel', sa.String(length=20), nullable=False),
    sa.Column('counterparty_id', sa.UUID(), nullable=True),
    sa.Column('source_id', sa.UUID(), nullable=False),
    sa.Column('batch_id', sa.UUID(), nullable=True),
    sa.Column('reversal_of', sa.UUID(), nullable=True),
    sa.Column('description', sa.String(length=200), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'account_id'], ['accounts.tenant_id', 'accounts.id'], name=op.f('fk_transactions_tenant_id_account_id_accounts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id', 'customer_id'], ['customers.tenant_id', 'customers.id'], name=op.f('fk_transactions_tenant_id_customer_id_customers'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_transactions_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_transactions')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_transactions_tenant_id'),
    sa.UniqueConstraint('tenant_id', 'source_id', 'external_id', name='uq_transactions_source_external')
    )
    op.create_index(op.f('ix_transactions_counterparty_id'), 'transactions', ['counterparty_id'], unique=False)
    op.create_index(op.f('ix_transactions_tenant_id'), 'transactions', ['tenant_id'], unique=False)
    op.create_index('ix_txn_tenant_account_time', 'transactions', ['tenant_id', 'account_id', 'booked_at'], unique=False)
    op.create_index('ix_txn_tenant_customer_time', 'transactions', ['tenant_id', 'customer_id', 'booked_at'], unique=False)
    op.create_table('verification_responses',
    sa.Column('request_id', sa.UUID(), nullable=False),
    sa.Column('responder_id', sa.UUID(), nullable=False),
    sa.Column('field_values', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('unavailable_fields', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('explanation', sa.Text(), nullable=True),
    sa.Column('document_ids', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('review_status', sa.String(length=20), server_default=sa.text("'pending'"), nullable=False),
    sa.Column('reviewer_id', sa.UUID(), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('review_reason', sa.Text(), nullable=True),
    sa.Column('resulting_profile_version', sa.Integer(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'request_id'], ['verification_requests.tenant_id', 'verification_requests.id'], name=op.f('fk_verification_responses_tenant_id_request_id_verification_requests'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_verification_responses_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_verification_responses')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_verification_responses_tenant_id')
    )
    op.create_index(op.f('ix_verification_responses_request_id'), 'verification_responses', ['request_id'], unique=False)
    op.create_index(op.f('ix_verification_responses_tenant_id'), 'verification_responses', ['tenant_id'], unique=False)
    op.create_table('report_versions',
    sa.Column('report_id', sa.UUID(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('content', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('evidence_refs', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('author_id', sa.UUID(), nullable=False),
    sa.Column('change_note', sa.Text(), nullable=True),
    sa.Column('generated_by', sa.String(length=30), server_default=sa.text("'template'"), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'report_id'], ['reports.tenant_id', 'reports.id'], name=op.f('fk_report_versions_tenant_id_report_id_reports'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_report_versions_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_report_versions')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_report_versions_tenant_id'),
    sa.UniqueConstraint('tenant_id', 'report_id', 'version', name='uq_report_version')
    )
    op.create_index(op.f('ix_report_versions_report_id'), 'report_versions', ['report_id'], unique=False)
    op.create_index(op.f('ix_report_versions_tenant_id'), 'report_versions', ['tenant_id'], unique=False)
    op.create_table('trade_payments',
    sa.Column('trade_record_id', sa.UUID(), nullable=False),
    sa.Column('transaction_id', sa.UUID(), nullable=False),
    sa.Column('match_type', sa.String(length=30), server_default=sa.text("'stable_identifier'"), nullable=False),
    sa.Column('reviewed_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'trade_record_id'], ['trade_records.tenant_id', 'trade_records.id'], name=op.f('fk_trade_payments_tenant_id_trade_record_id_trade_records'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id', 'transaction_id'], ['transactions.tenant_id', 'transactions.id'], name=op.f('fk_trade_payments_tenant_id_transaction_id_transactions'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_trade_payments_tenant'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_trade_payments')),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_trade_payments_tenant_id'),
    sa.UniqueConstraint('tenant_id', 'trade_record_id', 'transaction_id', name='uq_trade_payment')
    )
    op.create_index(op.f('ix_trade_payments_tenant_id'), 'trade_payments', ['tenant_id'], unique=False)
    op.create_index(op.f('ix_trade_payments_trade_record_id'), 'trade_payments', ['trade_record_id'], unique=False)
    op.create_index(op.f('ix_trade_payments_transaction_id'), 'trade_payments', ['transaction_id'], unique=False)
    # ### end Alembic commands ###


def downgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_index(op.f('ix_trade_payments_transaction_id'), table_name='trade_payments')
    op.drop_index(op.f('ix_trade_payments_trade_record_id'), table_name='trade_payments')
    op.drop_index(op.f('ix_trade_payments_tenant_id'), table_name='trade_payments')
    op.drop_table('trade_payments')
    op.drop_index(op.f('ix_report_versions_tenant_id'), table_name='report_versions')
    op.drop_index(op.f('ix_report_versions_report_id'), table_name='report_versions')
    op.drop_table('report_versions')
    op.drop_index(op.f('ix_verification_responses_tenant_id'), table_name='verification_responses')
    op.drop_index(op.f('ix_verification_responses_request_id'), table_name='verification_responses')
    op.drop_table('verification_responses')
    op.drop_index('ix_txn_tenant_customer_time', table_name='transactions')
    op.drop_index('ix_txn_tenant_account_time', table_name='transactions')
    op.drop_index(op.f('ix_transactions_tenant_id'), table_name='transactions')
    op.drop_index(op.f('ix_transactions_counterparty_id'), table_name='transactions')
    op.drop_table('transactions')
    op.drop_index(op.f('ix_reports_tenant_id'), table_name='reports')
    op.drop_index(op.f('ix_reports_case_id'), table_name='reports')
    op.drop_table('reports')
    op.drop_index(op.f('ix_committee_decisions_tenant_id'), table_name='committee_decisions')
    op.drop_index(op.f('ix_committee_decisions_case_id'), table_name='committee_decisions')
    op.drop_table('committee_decisions')
    op.drop_index(op.f('ix_case_tasks_tenant_id'), table_name='case_tasks')
    op.drop_index(op.f('ix_case_tasks_case_id'), table_name='case_tasks')
    op.drop_table('case_tasks')
    op.drop_index(op.f('ix_case_notes_tenant_id'), table_name='case_notes')
    op.drop_index(op.f('ix_case_notes_case_id'), table_name='case_notes')
    op.drop_table('case_notes')
    op.drop_index(op.f('ix_case_events_tenant_id'), table_name='case_events')
    op.drop_index(op.f('ix_case_events_case_id'), table_name='case_events')
    op.drop_table('case_events')
    op.drop_index(op.f('ix_case_assignments_user_id'), table_name='case_assignments')
    op.drop_index(op.f('ix_case_assignments_tenant_id'), table_name='case_assignments')
    op.drop_index(op.f('ix_case_assignments_case_id'), table_name='case_assignments')
    op.drop_table('case_assignments')
    op.drop_index(op.f('ix_case_alerts_tenant_id'), table_name='case_alerts')
    op.drop_index(op.f('ix_case_alerts_case_id'), table_name='case_alerts')
    op.drop_index(op.f('ix_case_alerts_alert_id'), table_name='case_alerts')
    op.drop_table('case_alerts')
    op.drop_index('ix_vr_tenant_recipient_status', table_name='verification_requests')
    op.drop_index(op.f('ix_verification_requests_tenant_id'), table_name='verification_requests')
    op.drop_index(op.f('ix_verification_requests_recipient_id'), table_name='verification_requests')
    op.drop_index(op.f('ix_verification_requests_customer_id'), table_name='verification_requests')
    op.drop_index(op.f('ix_verification_requests_case_id'), table_name='verification_requests')
    op.drop_table('verification_requests')
    op.drop_index(op.f('ix_trade_records_tenant_id'), table_name='trade_records')
    op.drop_index(op.f('ix_trade_records_customer_id'), table_name='trade_records')
    op.drop_table('trade_records')
    op.drop_index(op.f('ix_risk_assessments_tenant_id'), table_name='risk_assessments')
    op.drop_index(op.f('ix_risk_assessments_run_id'), table_name='risk_assessments')
    op.drop_index(op.f('ix_risk_assessments_customer_id'), table_name='risk_assessments')
    op.drop_table('risk_assessments')
    op.drop_index(op.f('ix_ingestion_errors_tenant_id'), table_name='ingestion_errors')
    op.drop_index(op.f('ix_ingestion_errors_batch_id'), table_name='ingestion_errors')
    op.drop_table('ingestion_errors')
    op.drop_index(op.f('ix_digital_asset_events_transaction_id'), table_name='digital_asset_events')
    op.drop_index(op.f('ix_digital_asset_events_tenant_id'), table_name='digital_asset_events')
    op.drop_index(op.f('ix_digital_asset_events_customer_id'), table_name='digital_asset_events')
    op.drop_table('digital_asset_events')
    op.drop_index('ix_dq_tenant_status', table_name='data_quality_issues')
    op.drop_index(op.f('ix_data_quality_issues_tenant_id'), table_name='data_quality_issues')
    op.drop_index(op.f('ix_data_quality_issues_customer_id'), table_name='data_quality_issues')
    op.drop_table('data_quality_issues')
    op.drop_index(op.f('ix_customer_profiles_tenant_id'), table_name='customer_profiles')
    op.drop_index(op.f('ix_customer_profiles_registration_number_hash'), table_name='customer_profiles')
    op.drop_index(op.f('ix_customer_profiles_customer_id'), table_name='customer_profiles')
    op.drop_table('customer_profiles')
    op.drop_index(op.f('ix_context_events_tenant_id'), table_name='context_events')
    op.drop_index(op.f('ix_context_events_customer_id'), table_name='context_events')
    op.drop_table('context_events')
    op.drop_index('ix_cases_tenant_status_priority', table_name='cases')
    op.drop_index(op.f('ix_cases_tenant_id'), table_name='cases')
    op.drop_index(op.f('ix_cases_owner_id'), table_name='cases')
    op.drop_index(op.f('ix_cases_customer_id'), table_name='cases')
    op.drop_table('cases')
    op.drop_index(op.f('ix_behavior_snapshots_tenant_id'), table_name='behavior_snapshots')
    op.drop_index(op.f('ix_behavior_snapshots_customer_id'), table_name='behavior_snapshots')
    op.drop_table('behavior_snapshots')
    op.drop_index('ix_alerts_tenant_status_priority', table_name='alerts')
    op.drop_index(op.f('ix_alerts_tenant_id'), table_name='alerts')
    op.drop_index(op.f('ix_alerts_dedup_key'), table_name='alerts')
    op.drop_index(op.f('ix_alerts_customer_id'), table_name='alerts')
    op.drop_index(op.f('ix_alerts_case_id'), table_name='alerts')
    op.drop_table('alerts')
    op.drop_index(op.f('ix_accounts_tenant_id'), table_name='accounts')
    op.drop_index(op.f('ix_accounts_customer_id'), table_name='accounts')
    op.drop_table('accounts')
    op.drop_index(op.f('ix_user_roles_user_id'), table_name='user_roles')
    op.drop_index(op.f('ix_user_roles_tenant_id'), table_name='user_roles')
    op.drop_table('user_roles')
    op.drop_index(op.f('ix_sessions_user_id'), table_name='sessions')
    op.drop_index(op.f('ix_sessions_tenant_id'), table_name='sessions')
    op.drop_table('sessions')
    op.drop_index(op.f('ix_notifications_user_id'), table_name='notifications')
    op.drop_index(op.f('ix_notifications_tenant_id'), table_name='notifications')
    op.drop_table('notifications')
    op.drop_index(op.f('ix_ingestion_batches_tenant_id'), table_name='ingestion_batches')
    op.drop_table('ingestion_batches')
    op.drop_index(op.f('ix_entity_links_tenant_id'), table_name='entity_links')
    op.drop_index(op.f('ix_entity_links_src_entity_id'), table_name='entity_links')
    op.drop_index(op.f('ix_entity_links_dst_entity_id'), table_name='entity_links')
    op.drop_table('entity_links')
    op.drop_index(op.f('ix_entity_aliases_tenant_id'), table_name='entity_aliases')
    op.drop_index(op.f('ix_entity_aliases_skeleton'), table_name='entity_aliases')
    op.drop_index(op.f('ix_entity_aliases_entity_id'), table_name='entity_aliases')
    op.drop_table('entity_aliases')
    op.drop_index(op.f('ix_customers_tenant_id'), table_name='customers')
    op.drop_index(op.f('ix_customers_latest_priority'), table_name='customers')
    op.drop_index(op.f('ix_customers_branch_code'), table_name='customers')
    op.drop_table('customers')
    op.drop_index(op.f('ix_counterparties_tenant_id'), table_name='counterparties')
    op.drop_table('counterparties')
    op.drop_index(op.f('ix_benchmark_results_tenant_id'), table_name='benchmark_results')
    op.drop_index(op.f('ix_benchmark_results_simulation_run_id'), table_name='benchmark_results')
    op.drop_table('benchmark_results')
    op.drop_index(op.f('ix_agent_results_tenant_id'), table_name='agent_results')
    op.drop_index(op.f('ix_agent_results_run_id'), table_name='agent_results')
    op.drop_table('agent_results')
    op.drop_index(op.f('ix_users_tenant_id'), table_name='users')
    op.drop_table('users')
    op.drop_index(op.f('ix_sources_tenant_id'), table_name='sources')
    op.drop_table('sources')
    op.drop_index(op.f('ix_simulation_runs_tenant_id'), table_name='simulation_runs')
    op.drop_table('simulation_runs')
    op.drop_index(op.f('ix_screening_entries_tenant_id'), table_name='screening_entries')
    op.drop_index(op.f('ix_screening_entries_skeleton'), table_name='screening_entries')
    op.drop_table('screening_entries')
    op.drop_index(op.f('ix_policies_tenant_id'), table_name='policies')
    op.drop_table('policies')
    op.drop_index(op.f('ix_model_versions_tenant_id'), table_name='model_versions')
    op.drop_table('model_versions')
    op.drop_index(op.f('ix_jobs_tenant_id'), table_name='jobs')
    op.drop_index('ix_jobs_status_run_after', table_name='jobs')
    op.drop_table('jobs')
    op.drop_index(op.f('ix_identity_candidates_tenant_id'), table_name='identity_candidates')
    op.drop_index(op.f('ix_identity_candidates_entity_b_id'), table_name='identity_candidates')
    op.drop_index(op.f('ix_identity_candidates_entity_a_id'), table_name='identity_candidates')
    op.drop_index(op.f('ix_identity_candidates_customer_b_id'), table_name='identity_candidates')
    op.drop_index(op.f('ix_identity_candidates_customer_a_id'), table_name='identity_candidates')
    op.drop_table('identity_candidates')
    op.drop_index(op.f('ix_idempotency_records_tenant_id'), table_name='idempotency_records')
    op.drop_table('idempotency_records')
    op.drop_index(op.f('ix_exports_tenant_id'), table_name='exports')
    op.drop_table('exports')
    op.drop_index(op.f('ix_evidence_tenant_id'), table_name='evidence')
    op.drop_index('ix_evidence_subject', table_name='evidence')
    op.drop_table('evidence')
    op.drop_index(op.f('ix_entities_tenant_id'), table_name='entities')
    op.drop_index(op.f('ix_entities_registration_ref_hash'), table_name='entities')
    op.drop_table('entities')
    op.drop_index(op.f('ix_documents_tenant_id'), table_name='documents')
    op.drop_index(op.f('ix_documents_checksum'), table_name='documents')
    op.drop_table('documents')
    op.drop_index(op.f('ix_approvals_tenant_id'), table_name='approvals')
    op.drop_index(op.f('ix_approvals_resource_id'), table_name='approvals')
    op.drop_table('approvals')
    op.drop_index('ix_runs_subject', table_name='analysis_runs')
    op.drop_index(op.f('ix_analysis_runs_tenant_id'), table_name='analysis_runs')
    op.drop_index(op.f('ix_analysis_runs_batch_ref'), table_name='analysis_runs')
    op.drop_table('analysis_runs')
    op.drop_table('tenants')
    op.drop_index(op.f('ix_evaluation_scenario_labels_tenant_id'), table_name='scenario_labels', schema='evaluation')
    op.drop_table('scenario_labels', schema='evaluation')
    op.drop_index('ix_audit_tenant_time', table_name='audit_events')
    op.drop_index(op.f('ix_audit_events_tenant_id'), table_name='audit_events')
    op.drop_index(op.f('ix_audit_events_action'), table_name='audit_events')
    op.drop_table('audit_events')
    # ### end Alembic commands ###
    op.execute("DROP SCHEMA IF EXISTS evaluation")
