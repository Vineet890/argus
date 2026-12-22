# Agent-Run Tracing & Cost Ledger

## Model
- `trace_id` per investigation; spans for each LangGraph node (`scout`, `quant`, `critic`) and each gateway event (`llm.provider_attempt`, `llm.provider_switch`, `llm.provider_skipped`, `llm.chain_budget_exceeded`).
- Span fields: `span_id`, `parent_span_id`, `name`, `kind` (`node`|`gateway`), wall-clock `started_at`/`finished_at`, `latency_ms` (monotonic delta only), `status`, `tokens_in/out`, `estimated_cost_usd` (est.), `provider`, `model`, `trigger`, sanitized `attributes`.
- No secrets or PII: attributes are sanitized at write time (key-like names dropped, secret-looking values redacted).

## Storage
- WORM append-only `traces` + `spans` tables (migration `0007_traces.sql`) with immutability triggers. Chosen over JSONL for indexed joins, tenant-scoped aggregates, and consistency with the existing control plane. No deletion/TTL in v1 — retention deferred to a future partition-drop policy.
- Tracing is fail-open: persistence errors are logged (`trace.persist.failed`) and swallowed; investigation outcomes are unaffected.

## Audit-semantics rule (provider chain)
`llm.provider_switch` audit/span entries are emitted ONLY between two providers that both executed an attempt. A provider skipped for missing configuration emits only `llm.provider_skipped` and never generates a switch entry.

## API & UI
- `GET /investigations/{id}/trace` — viewer-scoped (same ownership predicate as `get_investigation`), returns trace + ordered spans.
- `GET /system/costs` — aggregate scoped by the same predicate as `list_investigations` (admin: all; analyst/approver: tenant; viewer: own only).
- Frontend: Trace view (vertical span tree, latency bars, provider chips, est. cost) and a cost-ledger card in System Status.

## Determinism
- **Structural determinism**: in cassette mode, span sequences (name, kind, status, provider, model, trigger) are identical across runs; this is verified by `test_cassette_span_sequence_deterministic`. Cassette gateway spans record `latency_ms=0.0` and zero tokens/cost.
- **Timings are intentionally non-deterministic**: node-span wall-clock latency varies with load and is excluded from the deterministic signature. Only the structure of the trace (which spans fire, in what order, with what outcomes) is reproducible for CI/offline evals.
- Evals and the regression gate are unaffected by tracing; the deterministic signature is a verification-only invariant.
