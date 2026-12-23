# VERIDICT — Backend Architecture

VERIDICT is a **modular monolith** designed for low idle footprint on a 16 GB RAM Windows 11 laptop (no Redis, Kafka, Elasticsearch, Kubernetes, or local LLM).

## Package Boundaries

| Layer | Path | Responsibility |
|---|---|---|
| Config & Runtime | `packages/core/config.py`, `ml_runtime.py`, `logging_utils.py`, `metrics.py`, `retention.py` | Validated settings, lazy ML thread caps/semaphore, secret-redacting JSON logs, bounded metrics, safe retention. |
| Domain Contracts | `packages/core/contracts.py`, `events.py`, `entities.py`, `portfolio.py`, `policy.py`, `snapshots.py` | Strict Pydantic v2 (`extra="forbid"`), `Decimal` (`ROUND_HALF_EVEN`) math, point-in-time snapshot selection, deterministic entity & policy engines. |
| Security & Auth | `packages/core/auth.py`, `net_security.py`, `tools.py` | Argon2id auth, durable sessions, RBAC/tenant/owner checks, IP-pinned SSRF guard, static allowlisted tool registry. |
| AI & Retrieval | `packages/core/llm.py`, `cassette.py`, `severity.py`, `context.py`, `embeddings.py`, `reranker.py`, `chunking.py`, `retrieve.py` | Single LLM gateway (`max_tokens`, fallback, circuit breaker), delimited untrusted context, lazy `bge-small-en-v1.5` & `ms-marco-MiniLM-L-6-v2`. |
| Orchestration & Service | `packages/core/agents.py`, `investigation.py`, `service.py`, `jobs.py`, `replay.py`, `backtest.py`, `evals.py` | Bounded LangGraph (`Scout → Quant → Critic`), transactional `InvestigationService`, single-worker `JobManager`, replay/backtest/evals. |
| Governance & Audit | `packages/core/audit.py`, `checkpointer.py`, `checkpoint_export.py` | Transactional SHA-256 hash chain, secret-scrubbed checkpointer, Ed25519 + HMAC checkpoint export/verify. |
| Data Adapters | `packages/data/providers.py`, `sec_edgar.py`, `market_data.py`, `news.py` | Narrow provider interfaces, throttled SSRF-safe SEC EDGAR, opt-in delayed Stooq prototype, `defusedxml` RSS reader. |
| Database | `packages/db/connection.py`, `migrate.py`, `repository.py`, `search.py`, `control_plane.py` | Pooled `psycopg` + `pgvector`, idempotent migration runner, hybrid RRF search, atomic control-plane bundles. |
| Interfaces | `services/api/`, `services/mcp/server.py`, `frontend/` | FastAPI HTTP (`/` + `/v1/`), stdio JSON-RPC 2.0 MCP server, React 19 + TypeScript dashboard. |

## Async Job Semantics (`packages/core/jobs.py`)

`POST /investigations/jobs` returns `202 Accepted` with a persistent `job_id`, executed by a single-worker `ThreadPoolExecutor(max_workers=1)` to prevent parallel CPU/RAM spikes on the laptop. Status transitions: `QUEUED → RUNNING → SUCCEEDED | FAILED | CANCELLED`, with bounded retries (`max_attempts <= 3`) and tenant-scoped idempotency.
