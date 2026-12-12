"""Security: least-privilege grants, row-level security, append-only hash-chained audit log,
SECURITY DEFINER helpers for authentication and the job queue, evaluation schema isolation.

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# Tables whose rows are history and must never be deleted by the runtime role.
NO_DELETE = {
    "transactions", "customer_profiles", "evidence", "case_events", "approvals", "exports", "agent_results",
    "risk_assessments", "analysis_runs", "report_versions", "committee_decisions", "verification_responses",
    "ingestion_batches", "ingestion_errors", "behavior_snapshots", "policies", "model_versions", "customers",
    "accounts", "cases", "alerts", "case_alerts", "documents", "trade_records", "digital_asset_events",
    "data_quality_issues", "verification_requests", "reports", "users", "entities", "entity_aliases",
    "entity_links", "counterparties", "trade_payments", "context_events", "sources", "identity_candidates",
}


def _tenant_tables(conn) -> list[str]:
    rows = conn.exec_driver_sql(
        """SELECT c.table_name FROM information_schema.columns c
           JOIN information_schema.tables t ON t.table_name=c.table_name AND t.table_schema=c.table_schema
           WHERE c.table_schema='public' AND c.column_name='tenant_id' AND t.table_type='BASE TABLE'
           ORDER BY 1"""
    ).fetchall()
    return [r[0] for r in rows]


def upgrade() -> None:
    conn = op.get_bind()
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE INDEX IF NOT EXISTS ix_entity_aliases_skeleton_trgm ON entity_aliases USING gin (skeleton gin_trgm_ops)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_customers_display_trgm ON customers USING gin (lower(display_name) gin_trgm_ops)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_customers_display_ar_trgm ON customers USING gin (display_name_ar gin_trgm_ops)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_screening_skeleton_trgm ON screening_entries USING gin (skeleton gin_trgm_ops)")

    # ------------------------------------------------------------------ tenant context helper
    op.execute(
        """
        CREATE OR REPLACE FUNCTION rasd_current_tenant() RETURNS uuid
        LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.tenant_id', true), '')::uuid $$;
        """
    )

    # ------------------------------------------------------------------ grants (deny by default)
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA public TO rasd_app")
    tables = _tenant_tables(conn)
    for t in tables:
        if t == "audit_events":
            op.execute("GRANT SELECT, INSERT ON audit_events TO rasd_app")
            continue
        privs = "SELECT, INSERT, UPDATE" + ("" if t in NO_DELETE else ", DELETE")
        op.execute(f"GRANT {privs} ON {t} TO rasd_app")
    op.execute("GRANT SELECT ON tenants TO rasd_app")
    op.execute("GRANT UPDATE (settings, policy_version, updated_at) ON tenants TO rasd_app")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO rasd_app")

    # ------------------------------------------------------------------ row-level security
    for t in tables:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {t} USING (tenant_id = rasd_current_tenant()) "
            f"WITH CHECK (tenant_id = rasd_current_tenant())"
        )
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenant_self ON tenants USING (id = rasd_current_tenant())")

    # ------------------------------------------------------------------ evaluation schema isolation
    op.execute("REVOKE ALL ON SCHEMA evaluation FROM PUBLIC")
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA evaluation FROM rasd_app")
    op.execute("GRANT USAGE ON SCHEMA evaluation TO rasd_eval")
    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA evaluation TO rasd_eval")

    # ------------------------------------------------------------------ append-only, hash-chained audit
    op.execute(
        """
        CREATE OR REPLACE FUNCTION rasd_audit_hash(prev text, e audit_events) RETURNS text
        LANGUAGE sql IMMUTABLE AS $$
          SELECT encode(sha256(convert_to(concat_ws('|', coalesce(prev, 'GENESIS'), e.tenant_id::text,
                 to_char(e.occurred_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US'), coalesce(e.actor_id::text, '-'),
                 e.action, e.resource_type, coalesce(e.resource_id, '-'), e.outcome, coalesce(e.reason, '-'),
                 e.change_summary::text), 'UTF8')), 'hex')
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION rasd_audit_before_insert() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE last_hash text;
        BEGIN
          PERFORM pg_advisory_xact_lock(hashtext('audit:' || NEW.tenant_id::text));
          NEW.occurred_at := clock_timestamp();
          SELECT hash INTO last_hash FROM audit_events WHERE tenant_id = NEW.tenant_id ORDER BY id DESC LIMIT 1;
          NEW.prev_hash := last_hash;
          NEW.hash := rasd_audit_hash(last_hash, NEW);
          RETURN NEW;
        END $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION rasd_audit_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'audit_events is append-only' USING ERRCODE = 'insufficient_privilege'; END $$;
        """
    )
    op.execute(
        "CREATE TRIGGER audit_chain BEFORE INSERT ON audit_events FOR EACH ROW EXECUTE FUNCTION rasd_audit_before_insert()"
    )
    op.execute(
        "CREATE TRIGGER audit_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_events "
        "FOR EACH STATEMENT EXECUTE FUNCTION rasd_audit_immutable()"
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION rasd_verify_audit_chain() RETURNS TABLE(checked bigint, first_broken_id bigint)
        LANGUAGE plpgsql STABLE AS $$
        DECLARE r audit_events; prev text := NULL; n bigint := 0;
        BEGIN
          FOR r IN SELECT * FROM audit_events WHERE tenant_id = rasd_current_tenant() ORDER BY id LOOP
            n := n + 1;
            IF r.prev_hash IS DISTINCT FROM prev OR r.hash <> rasd_audit_hash(prev, r) THEN
              checked := n; first_broken_id := r.id; RETURN NEXT; RETURN;
            END IF;
            prev := r.hash;
          END LOOP;
          checked := n; first_broken_id := NULL; RETURN NEXT;
        END $$;
        """
    )

    # ------------------------------------------------------------------ SECURITY DEFINER helpers
    op.execute(
        """
        CREATE OR REPLACE FUNCTION rasd_auth_user(p_username text)
        RETURNS TABLE(id uuid, tenant_id uuid, password_hash text, active boolean, locked_until timestamptz,
                      mfa_enabled boolean, tenant_status text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
          SELECT u.id, u.tenant_id, u.password_hash, u.active, u.locked_until, u.mfa_enabled, t.status
          FROM users u JOIN tenants t ON t.id = u.tenant_id WHERE u.username = lower(p_username)
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION rasd_auth_session(p_token_hash text)
        RETURNS TABLE(id uuid, tenant_id uuid, user_id uuid, csrf_hash text, mfa_passed boolean,
                      expires_at timestamptz, last_seen_at timestamptz, revoked_at timestamptz)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
          SELECT s.id, s.tenant_id, s.user_id, s.csrf_hash, s.mfa_passed, s.expires_at, s.last_seen_at, s.revoked_at
          FROM sessions s WHERE s.token_hash = p_token_hash
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION rasd_claim_job(p_worker text, p_stale_minutes int DEFAULT 30)
        RETURNS TABLE(id uuid, tenant_id uuid)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
        BEGIN
          -- Recover jobs whose worker died mid-flight.
          UPDATE jobs SET status = 'queued', locked_by = NULL, locked_at = NULL,
                 last_error = coalesce(last_error, '') || ' [requeued after stale lock]'
          WHERE status = 'running' AND locked_at < now() - make_interval(mins => p_stale_minutes);
          RETURN QUERY
          WITH next AS (
            SELECT j.id FROM jobs j WHERE j.status = 'queued' AND j.run_after <= now()
            ORDER BY j.priority, j.created_at FOR UPDATE SKIP LOCKED LIMIT 1
          )
          UPDATE jobs j SET status = 'running', attempts = j.attempts + 1, locked_by = p_worker,
                 locked_at = now(), started_at = now(), updated_at = now()
          FROM next WHERE j.id = next.id RETURNING j.id, j.tenant_id;
        END $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION rasd_system_stats()
        RETURNS TABLE(metric text, label text, value numeric)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
          SELECT 'jobs', status || ':' || kind, count(*)::numeric FROM jobs GROUP BY status, kind
          UNION ALL SELECT 'oldest_queued_seconds', 'all',
                 coalesce(extract(epoch FROM now() - min(created_at)), 0)::numeric FROM jobs WHERE status = 'queued'
          UNION ALL SELECT 'tenants', status, count(*)::numeric FROM tenants GROUP BY status
          UNION ALL SELECT 'source_staleness_hours', s.kind,
                 coalesce(max(extract(epoch FROM now() - s.last_received_at) / 3600), -1)::numeric FROM sources s GROUP BY s.kind
          UNION ALL SELECT 'active_sessions', 'all', count(*)::numeric FROM sessions WHERE revoked_at IS NULL AND expires_at > now()
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION rasd_active_tenants() RETURNS TABLE(id uuid, is_synthetic boolean)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
          SELECT t.id, t.is_synthetic FROM tenants t WHERE t.status = 'active' AND NOT t.is_platform
        $$;
        """
    )
    for fn in (
        "rasd_auth_user(text)", "rasd_auth_session(text)", "rasd_claim_job(text, int)", "rasd_system_stats()",
        "rasd_active_tenants()", "rasd_verify_audit_chain()", "rasd_current_tenant()",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO rasd_app")


def downgrade() -> None:
    conn = op.get_bind()
    for t in _tenant_tables(conn):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
        op.execute(f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS tenant_self ON tenants")
    op.execute("ALTER TABLE tenants DISABLE ROW LEVEL SECURITY")
    op.execute("DROP TRIGGER IF EXISTS audit_chain ON audit_events")
    op.execute("DROP TRIGGER IF EXISTS audit_immutable ON audit_events")
    for fn in (
        "rasd_auth_user(text)", "rasd_auth_session(text)", "rasd_claim_job(text, int)", "rasd_system_stats()",
        "rasd_active_tenants()", "rasd_verify_audit_chain()", "rasd_audit_before_insert()",
        "rasd_audit_immutable()", "rasd_audit_hash(text, audit_events)",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {fn}")
