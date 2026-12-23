# VERIDICT Technical Architecture & Security Notes

> **Decision-support demonstration — not a trading or investment instruction.**

## 1. Layer Boundaries

1. **Knowledge** (`packages/data/`, `packages/core/chunking.py`, `embeddings.py`, `reranker.py`, `context.py`, `packages/db/search.py`, `repository.py`): Acquires SEC filings and bounded news feeds, hashes raw bytes before transformation, chunks with section/locator metadata, embeds lazily under serialized CPU lock, executes hybrid pgvector + FTS search fused with RRF, excludes `fixture`/`test` in SQL, and wraps chunks in `<untrusted_evidence id="ev_XX">` delimiters.
2. **Judgment** (`packages/core/llm.py`, `cassette.py`, `severity.py`): Single LLM gateway with timeouts, retries/backoff, circuit breaker, rate limit, size caps, and explicit fallback metadata. Strict Pydantic v2 validation (`extra="forbid"`), rejects non-finite constants, verifies cited `evidence_refs` membership, and fails closed to `abstain=True` with `drop_fraction=None`.
3. **Consequence** (`packages/core/portfolio.py`, `snapshots.py`, `policy.py`): Pure `Decimal` arithmetic (`ROUND_HALF_EVEN`), zero future-price leakage (`quote_time <= as_of`), explicit handling of missing/stale prices, FX, short/zero positions, and unsupported instruments. Policy evaluation never emits `APPROVED` automatically.
4. **Governance** (`packages/core/audit.py`, `checkpointer.py`, `service.py`, `auth.py`, `replay.py`, `backtest.py`, `services/mcp/server.py`, `services/api/`): Deny-by-default auth & RBAC, separation of duties on approvals, tamper-evident SHA-256 hash chain with external HMAC checkpoint signing, Postgres row-locked append-only ledger + immutability triggers, exact replay vs. separate re-evaluation.

## 2. Calculation Methodology (`consequence-decimal-v1.0`)

- Monetary values: `Decimal`, quantized to `0.01` with `ROUND_HALF_EVEN`.
- Percentages: `Decimal`, quantized to `0.0001` (`(expected_loss / total_value) * 100`).
- `impact_fraction`: finite decimal in `[0, 1]` representing estimated adverse one-day price impact under supplied evidence (not an event probability).
- Failure modes: missing price/FX, stale quote, fixture price when disallowed, zero/short quantity, or unsupported instrument type populates `data_issues` and forces `ABSTAIN` (never assumes price `0` or FX `1.0`).

## 3. Audit Integrity Threat Model

A SHA-256 hash chain detects accidental edits or single-row tampering, **not** a privileged attacker rewriting the entire database from genesis. External signed checkpoints (`sign_checkpoint` / `verify_checkpoint`) using a key stored outside the writable database provide independent tamper-evidence. Do not describe this as "tamper-proof" or claim it satisfies statutory recordkeeping requirements on its own.

## 4. Security Controls Summary

- **Prompt injection**: Delimited `<untrusted_evidence>` blocks with closing-tag neutralization + hard schema/citation/policy enforcement outside the model.
- **SSRF**: Fixed host allowlists, HTTPS-only, DNS resolution check rejecting private/loopback/link-local/multicast/reserved IPs, disabled blind redirects with per-hop revalidation, hard byte/redirect/time limits.
- **Excessive agency**: Static `ToolRegistry` forbids shell/SQL/FS/URL/approval/policy-write/audit-write/trading tools; every call enforces Pydantic schemas, RBAC, call budget, timeout, and audit logging.
- **API hardening**: Loopback default bind, exact CORS allowlist, CSRF double-submit on cookie mutations, body-size limits (413), per-IP sliding-window rate limits (429), security headers, sanitized 500 handler, disabled OpenAPI docs in production.
- **UI**: Pure JSX escaping (no `dangerouslySetInnerHTML`), `https://`/`http://` link validation, CSP meta policy, persistent demo disclaimer.
