#!/usr/bin/env bash
# Creates the three database roles RASD uses. Run once as a PostgreSQL superuser
# (the official postgres image runs this automatically from /docker-entrypoint-initdb.d).
#   rasd_owner : owns schema objects; used only for migrations, seed and dataset generation
#   rasd_app   : runtime API/worker role; subject to row-level security; no evaluation access
#   rasd_eval  : benchmark scorer; reads only the evaluation schema
set -euo pipefail
: "${RASD_DB_NAME:=rasd}"
: "${RASD_OWNER_PASSWORD:?RASD_OWNER_PASSWORD must be set}"
: "${RASD_APP_PASSWORD:?RASD_APP_PASSWORD must be set}"
: "${RASD_EVAL_PASSWORD:?RASD_EVAL_PASSWORD must be set}"

psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER:-postgres}" \
  -v owner_pw="$RASD_OWNER_PASSWORD" -v app_pw="$RASD_APP_PASSWORD" -v eval_pw="$RASD_EVAL_PASSWORD" \
  -v dbname="$RASD_DB_NAME" <<'SQL'
SELECT format('CREATE ROLE rasd_owner LOGIN PASSWORD %L', :'owner_pw') WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='rasd_owner') \gexec
SELECT format('CREATE ROLE rasd_app LOGIN NOBYPASSRLS PASSWORD %L', :'app_pw') WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='rasd_app') \gexec
SELECT format('CREATE ROLE rasd_eval LOGIN NOBYPASSRLS PASSWORD %L', :'eval_pw') WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='rasd_eval') \gexec
SELECT format('CREATE DATABASE %I OWNER rasd_owner', :'dbname') WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'dbname') \gexec
\connect :dbname
CREATE EXTENSION IF NOT EXISTS pg_trgm;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO rasd_owner;
SQL
echo "RASD roles and database ready"
