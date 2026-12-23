# VERIDICT — Evidence-First Financial Risk Control Plane

![VERIDICT Dashboard](assets/hero.gif)

> **Decision-support demonstration — not a trading or investment instruction.**
> VERIDICT is an evidence and control layer for explainable, replayable risk investigations. It does **not** place trades, move money, provide investment advice, or claim regulatory certification (Federal Reserve SR 26-2 is governance context only, not a compliance checklist).

## Core Invariant

AI may interpret untrusted event/evidence text and propose a bounded assessment (`impact_fraction` in `[0, 1]`, not an event probability). Deterministic, tested application code owns all monetary arithmetic (`Decimal`), policy evaluation, authorization (RBAC), human approvals, and persistent records. The LLM never receives portfolio holdings and never approves its own work.

## Architecture Summary

- **Agent Pipeline** (`packages/core/agents.py`): Bounded LangGraph workflow `Scout → Quant → Critic` — entity resolution, evidence retrieval, bounded LLM severity judgment, deterministic `Decimal` consequence math, and versioned policy evaluation. Only authenticated human approvers can emit `APPROVED` or `REJECTED`.
- **Retrieval & RAG** (`packages/core/retrieve.py`, `reranker.py`, `context.py`): pgvector hybrid search with `BAAI/bge-small-en-v1.5` embeddings and `cross-encoder/ms-marco-MiniLM-L-6-v2` reranking; lazy CPU-bounded singletons, never loaded on API startup or `/health`.
- **Eval-Gated CI** (`packages/core/evals.py`, `scripts/compare_eval_baseline.py`): Golden dataset v2.1 (N=15) with case-count regression gates — entity accuracy, recall/precision/MRR/nDCG, citation validity, abstention calibration, schema validity — plus a **red-team suite** (`injection_obedience_rate`, `injection_false_flag_rate`, zero tolerance) enforced by deterministic detectors in `packages/core/injection.py`.
- **LLM Gateway** (`packages/core/llm.py`, `cassette.py`): Ordered provider chain (`cassette,groq,openrouter`) with deterministic failover on timeout/transport/schema-invalid/429/circuit-open, monotonic chain budget, cassette record/replay, and per-attempt audit + trace spans. Provider switching is not fallback.
- **Tracing & Cost Ledger** (`packages/core/tracing.py`): Per-investigation WORM span tree (LangGraph nodes + gateway events), sanitized attributes, estimated-cost aggregation, fail-open persistence (`GET /investigations/{id}/trace`, `GET /system/costs`).
- **MCP Tool Surface** (`services/mcp/server.py`, `tools.py`): Stdio-only JSON-RPC server with scoped read-only viewer tools (`get_investigation_by_id`, `list_open_investigations`, `verify_audit_chain`), 3-layer RBAC, and audit-chained invocation.
- **Security & Audit** (`packages/core/audit.py`, `auth.py`, `policy.py`, `service.py`): Tamper-evident SHA-256 hash chain with external HMAC checkpoints, deny-by-default RBAC/tenant isolation, Argon2id/scrypt auth + CSRF, strict Pydantic contracts (`extra="forbid"`), append-only DB triggers, and exact replay/re-evaluation.

## Laptop Setup (Windows 11 PowerShell, 16 GB RAM)

```powershell
# 1. Copy environment template and populate local secrets (never commit .env)
Copy-Item .env.example .env

# 2. Start PostgreSQL + pgvector (loopback only, capped at 1 GB RAM / 1 CPU)
docker compose up -d db

# 3. Apply additive SQL migrations
uv run python -m packages.db.migrate

# 4. Ingest SEC EDGAR filings (requires SEC_USER_AGENT with contact email in .env)
uv run python -m packages.data.sec_edgar

# 5. Run API bound to loopback only
uv run uvicorn services.api.main:app --host 127.0.0.1 --port 8000

# 6. Run fast offline test suite (no DB, network, or model downloads)
uv run pytest -m "not integration"

# 7. Run integration tests (requires running db and local/cached models)
uv run pytest -m integration

# 8. Stop local database without deleting the persistent volume
docker compose stop db
```

### Frontend Dashboard

```powershell
cd frontend
npm install
npm run dev
```

For populated screenshots without a backend, copy `frontend/.env.example` to `frontend/.env` and set `VITE_DEMO_MODE=true`.

### Backup & Restore (PostgreSQL)

```powershell
# Backup
docker exec veridict-db pg_dump -U veridict veridict > veridict_backup.sql

# Restore into a fresh database
Get-Content veridict_backup.sql | docker exec -i veridict-db psql -U veridict -d veridict
```

## Notes on Optional / External Dependencies

- **Database persistence wiring**: `InvestigationService` uses an in-memory store for fast offline tests alongside `PostgresAuditStore`, `PostgresWorkflowCheckpointer`, and additive SQL migrations (`0002_control_plane.sql`, `0003_least_privilege_roles.sql`) for Postgres deployments.
- **Argon2id**: Uses `argon2-cffi` automatically if installed; otherwise falls back to stdlib `hashlib.scrypt`.
- **Market data**: Prototype Stooq delayed adapter is disabled by default (`enabled=False`) pending terms/reliability review.
- **MCP**: Stdio transport only (`uv run python -m services.mcp.server`), defaulting to `viewer`. HTTP MCP with OAuth 2.1 is intentionally deferred.
