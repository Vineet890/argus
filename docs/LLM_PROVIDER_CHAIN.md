# ADR: Ordered LLM Provider Chain with Audited Failover

## Context

The gateway previously supported one primary provider plus an optional
single fallback pair (`llm_fallback_*`). That is brittle: a transient
primary outage with no fallback configured fails the request, and there is
no way to express "cassette for CI, Groq for dev, OpenRouter as backup"
as an ordered, auditable policy.

## Decision

`LLM_PROVIDER_CHAIN` (env, CSV) defines an ordered provider list honored
verbatim — no reordering, no implicit "cassette first". Default:
`cassette,groq,openrouter`.

- `cassette` — replay-only lookup against `data/cassettes.json`. A miss is
  a normal failover trigger, never a live call.
- `groq` — existing Groq OpenAI-compatible endpoint (`GROQ_API_KEY`).
- `openrouter` — generic OpenAI-compatible adapter configured via
  `LLM_PROVIDER_OPENROUTER_URL` / `_API_KEY` / `_ALLOWED_HOSTS` /
  `_MODEL`. The adapter is generic; local endpoints (e.g., Ollama) are
  config-addable through the same env surface but are **not shipped or
  used** by default.
- `fallback_openai_compat` — retained for backward compatibility.

### Failover triggers

Timeout, transport error, schema-invalid envelope, circuit-open,
local rate-limit exhaustion, HTTP 429 (immediate advance, zero retries),
and non-retryable HTTP status. Ordering is strictly sequential; there is
no return to earlier providers within one request.

### Budget

`LLM_CHAIN_BUDGET_SECONDS` (default 60, range 5–300) is a monotonic
deadline checked before every provider attempt. Exceeding it raises
`LLMError`, which callers already treat as the deterministic abstain path.

### Per-provider overrides

`LLM_PROVIDER_<NAME>_TIMEOUT_SECONDS` and `LLM_PROVIDER_<NAME>_MAX_RETRIES`
parsed into `Settings.llm_provider_overrides`.

### Missing configuration

Unknown provider names fail at startup (`load_settings()` validation).
Known providers missing required env keys are **skipped** with an
`llm.provider_skipped` audit entry — they do not fail the request.

### Cassette-only modes

`VERIDICT_EVAL_MODE=cassette` or `VERIDICT_ENV=test` require
`LLM_PROVIDER_CHAIN=cassette` exactly; anything else is a startup error.
Development is never restricted.

## Audit and observability

Every attempt emits `llm.provider_attempt` (provider, model, chain_index,
success, trigger, latency_ms, cassette_hit); every advance emits
`llm.provider_switch` (from/to/trigger); skips emit
`llm.provider_skipped`; budget exhaustion emits
`llm.chain_budget_exceeded`. `InvestigationService` registers a gateway
audit hook so these land in the tamper-evident SHA-256 audit hash chain.
Entries never contain API keys, credentialed URLs, or headers.

## Invariants preserved

- `fallback_used` retains its deterministic-fallback-only meaning; a
  provider switch is **not** a fallback, so eval `fallback_rate` is
  unchanged.
- All providers failing (or budget exhaustion) produces the same
  `LLMError` → deterministic abstain path as before.
- Single-provider and abstain `severity_source` strings are unchanged:
  `llm:<model>`, `fallback:<provider>:<model>`, `fallback:default-v1`,
  `abstain:invalid-citation`, `unknown`. Multi-provider chains emit
  `llm:<providerA>><providerB>` (ASCII `>` chain notation).

## Consequences

- More env surface; mitigated by startup validation and skip-audit.
- Cassette entries remain keyed by `(provider="groq", model, prompt,
  system, prompt_version)`; cassette hits short-circuit before any HTTP.
- The legacy `llm_fallback_*` settings no longer drive routing; the
  chain supersedes them (kept for config compatibility).
