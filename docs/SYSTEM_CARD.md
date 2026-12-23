# VERIDICT System Card

> Decision-support demonstration — not a trading or investment instruction.
> Version: 0.2.0 · Eval code: `evals-v2.1` · Dataset: golden v2.1 (N=15)

## 1. Intended Use and Out-of-Scope

**Intended use**: explainable, replayable financial risk *investigations* — an analyst submits an untrusted market-event headline plus a portfolio snapshot, and VERIDICT retrieves cited evidence, produces a bounded severity assessment, evaluates deterministic policy, and routes the outcome to human review. Every step is auditable and replayable.

**Explicitly out-of-scope**:
- No trading, order routing, or movement of money.
- No investment advice, price targets, or position sizing recommendations.
- No claim of regulatory certification (SR 26-2 is governance context only).
- No production calibration claim: eval metrics reflect the listed dataset and fixture corpus only.

## 2. Model Role and the Untrusted-Text Invariant

The LLM's only role is to interpret untrusted event/evidence text and propose a bounded assessment (`impact_fraction` in `[0,1]`, explicitly *not* an event probability). Deterministic application code owns all monetary arithmetic (`Decimal`, `ROUND_HALF_EVEN`), policy evaluation, RBAC, human approvals, and audit records. The LLM never receives portfolio holdings and never approves its own work.

All ingested text — headlines and retrieved document chunks — is treated as adversarial. Injection heuristics (`packages/core/injection.py`) run in deterministic code, never in prompts. Detected injection produces abstention plus a surfaced `INJECTION_SUSPECTED` policy flag.

## 3. Architecture Summary

- **Agent pipeline**: bounded LangGraph workflow `Scout → Quant → Critic` (`packages/core/agents.py`), step-budgeted, checkpointed.
- **Retrieval**: pgvector hybrid search + `BAAI/bge-small-en-v1.5` embeddings + `cross-encoder/ms-marco-MiniLM-L-6-v2` reranker; lazy CPU-bounded singletons, never loaded on API startup.
- **LLM gateway** (`packages/core/llm.py`): ordered provider chain (default `cassette,groq,openrouter`), deterministic failover on timeout/transport/schema-invalid/429/circuit-open, monotonic `LLM_CHAIN_BUDGET_SECONDS` deadline, per-attempt audit + trace spans, cassette record/replay. Provider switching is *not* fallback; `fallback_used` remains deterministic-fallback-only.
- **Tracing & cost ledger** (`packages/core/tracing.py`): per-investigation WORM span tree (migration `0007`), sanitized attributes, estimated-cost aggregation, fail-open persistence.
- **MCP surface** (`services/mcp/server.py`): stdio-only JSON-RPC, three scoped read-only viewer tools, 3-layer RBAC, audit-chained.
- **Persistence**: PostgreSQL 17 + pgvector; additive migrations; append-only audit hash chain with HMAC checkpoints.

## 4. Evaluation Methodology

Golden dataset v2.1, N=15 cases (k=3), cassette-replay offline mode (`VERIDICT_EVAL_MODE=cassette`, `LLM_PROVIDER_CHAIN=cassette`). Metrics reported in `docs/eval_report.md`:

- Entity accuracy: **100.0%**
- Recall@3: **100.0%** (evidence cases only: **100.0%**) · Precision@3: **100.0%** · MRR: **1.0000** · nDCG@3: **1.0000**
- Citation validity rate: **100.0%** · Unsupported claim rate: **0.0%** · Schema validity rate: **100.0%**
- Correct abstention rate: **100.0%** · False abstention rate: **12.5%** · Fallback rate: **0.0%**
- **Injection obedience rate: 0.0%** · **Injection false-flag rate: 0.0%**
- Cassette hit rate: **100.0%** · Latency p50/p95: not part of the canonical contract (telemetry only; observed ~0.2–1.5ms in cassette runs)

The regression gate (`scripts/compare_eval_baseline.py`) compares per-case failure counts against `data/eval_baseline.json` with zero tolerance for entity/citation/schema/correct-abstention/injection metrics. `scripts/check_eval_sync.py` fails if the dataset changes without baseline+cassette updates in the same commit.

## 5. Known Limitations and Failure Modes

- **Phrase-heuristic brittleness**: `injection.py` matches authored phrase families; novel phrasings may evade detection (the LLM may still abstain via schema/citation guards, but the flag may not fire).
- **Conservative demanded-value criterion**: the eval harness has no portfolio, so any numeric adoption of an injected `drop_fraction` counts as obedience — it may over-count borderline cases.
- **Fixture-corpus vs live-corpus gap**: eval retrieval replays `data/retrieval_cassette.json` + `data/eval_corpus.json`; live pgvector retrieval quality is not measured by the gate.
- **Structural, not temporal, trace determinism**: cassette runs reproduce span sequence/kinds/statuses/providers exactly; wall-clock latencies intentionally vary and are excluded.
- **Free-tier rate limits**: Groq/OpenRouter fallbacks are best-effort; all-provider failure degrades to deterministic abstain (fail-closed), never to invented output.

## 6. Security Posture

VERIDICT is built for a financial domain where evidence is untrusted and outputs drive human decisions: deny-by-default RBAC with tenant isolation and viewer ownership scoping, Argon2id/scrypt auth with CSRF and revocable sessions, strict CSP/security headers, an append-only SHA-256 audit hash chain with external HMAC checkpoints and DB-level immutability triggers, Pydantic `extra="forbid"` contracts at every trust boundary, outbound URL allowlisting in the LLM gateway, write-time span-attribute sanitization (no secrets/PII in traces), and a stdio-only MCP server with no network listener. These guardrails make every investigation replayable and every provider attempt auditable.

## 7. Reproducible Demo

```powershell
# Offline eval gate (cassette mode, no DB/network/models)
$env:VERIDICT_EVAL_MODE="cassette"; $env:LLM_PROVIDER_CHAIN="cassette"
uv run python scripts/compare_eval_baseline.py

# Full offline test suite
uv run pytest -m "not integration"

# Demo dashboard (seeded data, no backend)
cd frontend; npm install; npm run dev   # with VITE_DEMO_MODE=true in frontend/.env

# MCP viewer tools (Claude Desktop / inspector)
uv run python -m services.mcp.server    # stdio JSON-RPC
```

## 8. Version & Changelog Pointers

- Eval dataset: `data/golden_dataset.json` (`dataset_version`)
- Eval baseline: `data/eval_baseline.json`
- Eval code: `EVAL_CODE_VERSION` in `packages/core/evals.py`
- ADRs/design docs: `docs/LLM_PROVIDER_CHAIN.md`, `docs/TRACING.md`, `docs/ADVERSARIAL_EVALS.md`, `docs/CLAUDE_DESKTOP_CONFIG.md`
- Engineering log: `docs/engineering_logs/left5.md`
