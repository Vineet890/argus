# VERIDICT — Database Architecture

- **Engine:** PostgreSQL 17 + `pgvector 1.0.0` (single container `veridict-db`, `127.0.0.1:5432`, `mem_limit: 896m`, `cpus: 1.0`, `pids_limit: 64`, `max_connections=20`, `shared_buffers=256MB`, `work_mem=4MB`, `maintenance_work_mem=64MB`).
- **Volume:** External named volume `veridict_pgdata` (`docker compose down -v` must never be run).
- **Connection pool:** Bounded thread-safe `LifoQueue` (`max_size=4`, `statement_timeout=5000ms`, `connect_timeout=5s`).
- **Roles:**
  - `veridict` (owner/superuser): used **only** via `MIGRATION_DATABASE_URL` for migrations/admin.
  - `veridict_app` (non-login group role): minimal grants; `UPDATE/DELETE/TRUNCATE` revoked on append-only tables; `DELETE/TRUNCATE` revoked on `investigations`, `audit_chain_head`, `investigation_jobs`.
  - `veridict_runtime` (login, `NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS`, inherits `veridict_app`): used by runtime `DATABASE_URL`.

## Additive Migration History

1. `0001_init.sql`: `CREATE EXTENSION IF NOT EXISTS vector`, `documents`, `chunks` (`vector(384)` HNSW cosine, generated `tsvector` + GIN, metadata GIN).
2. `0002_control_plane.sql`: `users`, `market_events`, `entity_mappings`, `portfolio_snapshots`, `portfolio_positions`, `price_snapshots`, `fx_snapshots`, `policy_versions`, `investigations`, `evidence_sets`, `model_assessments`, `calculation_runs`, `approval_actions`, `replay_runs`, `workflow_checkpoints`, `audit_chain_head`, `audit_events`, `audit_checkpoints`, plus `veridict_forbid_mutation()` append-only triggers.
3. `0003_least_privilege_roles.sql`: Creates `veridict_app`, grants least privileges, revokes mutation rights on immutable tables.
4. `0004_sessions.sql`: `auth_sessions` (hashed `token_hash` PK, expiry index).
5. `0005_security_hardening.sql`: `auth_sessions.last_seen_at`, `auth_sessions.max_expires_at`, `audit_checkpoints.algorithm`, `investigation_jobs` (durable single-worker async jobs, no `DELETE` for `veridict_app`).

## Data Retention Rules (`packages/core/retention.py`)

| Data Category | Retention Behavior |
|---|---|
| `auth_sessions` | Expired/revoked rows pruned safely via `prune_expired_sessions()`. |
| `workflow_checkpoints` | Obsolete checkpoints pruned after configured window (default `30` days). |
| `audit_events`, `audit_checkpoints`, `approval_actions`, `policy_versions`, `calculation_runs` | **Never deleted by routine retention**; preserve indefinitely with off-host signed checkpoints and encrypted backups. |
| User deletion | Deactivate (`is_active=false`) and revoke sessions rather than deleting historical audit/approval rows. |
