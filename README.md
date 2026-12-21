# ARGUS — Evidence-First Financial Risk Control Plane

![ARGUS Dashboard](assets/hero.gif)

> **Decision-support demonstration — not a trading or investment instruction.**
> ARGUS is an evidence and control layer for explainable, replayable risk investigations. It does **not** place trades, move money, provide investment advice, or claim regulatory certification (Federal Reserve SR 26-2 is governance context only, not a compliance checklist).

## Core Invariant

AI may interpret untrusted event/evidence text and propose a bounded assessment (`impact_fraction` in `[0, 1]`, not an event probability). Deterministic, tested application code owns all monetary arithmetic (`Decimal`), policy evaluation, authorization (RBAC), human approvals, and persistent records. The LLM never receives portfolio holdings and never approves its own work.

## Architecture Summary

- **Runtime & DB**: Single FastAPI modular monolith + one PostgreSQL 17 (`pgvector`) container.
- **ML & Retrieval**: Lazy, CPU-bounded singletons (`OMP=2`, `MKL=2`, `OPENBLAS=1`, `TOKENIZERS_PARALLELISM=false`, PyTorch intra=2 / inter=1, serialized semaphore) for `BAAI/bge-small-en-v1.5` (384-d) and `cross-encoder/ms-marco-MiniLM-L-6-v2`. Never loaded on API startup or `/health`.
- **LLM Gateway** (`packages/core/llm.py`): Bounded retries with jitter, circuit breaker, sliding-window rate limit, prompt/response caps, explicit fallback labels, and cassette record/replay (`packages/core/cassette.py`).
- **Domain & Policy** (`packages/core/contracts.py`, `portfolio.py`, `policy.py`, `entities.py`, `snapshots.py`): Strict Pydantic v2 (`extra="forbid"`), `Decimal` (`ROUND_HALF_EVEN`), point-in-time price/FX snapshots (zero future leakage), versioned entity mapping with `RESOLVED` / `AMBIGUOUS` / `UNRESOLVED`, and deterministic outcomes (`NO_ESCALATION`, `REVIEW_REQUIRED`, `ABSTAIN`, `REJECTED`, `APPROVED`, `FAILED`). Only authenticated human approvers can emit `APPROVED` or `REJECTED`.
- **Agents & MCP** (`packages/core/agents.py`, `tools.py`, `services/mcp/server.py`): Bounded LangGraph (`Scout → Quant → Critic`), static allowlisted `ToolRegistry` (no shell/SQL/FS/URL/approval/policy/audit-write/trading tools), and local stdio MCP server defaulting to `viewer`.
- **Governance & Audit** (`packages/core/audit.py`, `checkpointer.py`, `service.py`, `replay.py`, `backtest.py`, `evals.py`): Tamper-evident (not "tamper-proof") SHA-256 hash chain with external HMAC checkpoint signing, Postgres transactional row-lock (`audit_chain_head`) + append-only triggers, exact replay vs. re-evaluation, time-aware backtesting, and v2 retrieval/abstention evaluation harness.
- **API & UI** (`services/api/`, `frontend/`): Deny-by-default auth (Argon2id if installed, stdlib `scrypt` fallback), revocable server-side sessions, CSRF protection on cookie mutations, RBAC, body-size & rate limits, security headers, strict CORS, and React/TypeScript dashboard with safe JSX escaping and CSP.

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
docker exec argus-db pg_dump -U argus argus > argus_backup.sql

# Restore into a fresh database
Get-Content argus_backup.sql | docker exec -i argus-db psql -U argus -d argus
```

## Notes on Optional / External Dependencies

- **Database persistence wiring**: `InvestigationService` uses an in-memory store for fast offline tests alongside `PostgresAuditStore`, `PostgresWorkflowCheckpointer`, and additive SQL migrations (`0002_control_plane.sql`, `0003_least_privilege_roles.sql`) for Postgres deployments.
- **Argon2id**: Uses `argon2-cffi` automatically if installed; otherwise falls back to stdlib `hashlib.scrypt`.
- **Market data**: Prototype Stooq delayed adapter is disabled by default (`enabled=False`) pending terms/reliability review.
- **MCP**: Stdio transport only (`uv run python -m services.mcp.server`), defaulting to `viewer`. HTTP MCP with OAuth 2.1 is intentionally deferred.
