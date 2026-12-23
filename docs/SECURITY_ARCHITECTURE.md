# VERIDICT — Security Architecture

> **Decision-support demonstration — not a trading or investment instruction.**

## Core Invariant

AI (`packages/core/severity.py`, `agents.py`) may interpret untrusted text and propose a bounded `impact_fraction` in `[0, 1]` (not an event probability). Deterministic application code owns all monetary arithmetic (`Decimal`), policy evaluation, authorization (RBAC/tenant/owner), approvals, and persistent records. The LLM never receives portfolio holdings and never approves its own work.

## Layered Defense-in-Depth

1. **Network & Edge (`services/api/security.py`, `main.py`, `packages/core/net_security.py`)**:
   - Loopback default bind (`127.0.0.1`), exact CORS allowlist (no `*`), CSP (`default-src 'none'`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, `Cache-Control: no-store`, HSTS in production.
   - Pure ASGI `BodySizeLimitMiddleware` (`413`), bounded `RateLimitMiddleware` (`60/min` default, `10/min` `/auth/login`), sanitized `500` handler, `/docs`/`/openapi.json` disabled in production.
   - Outbound HTTP/HTTPS uses `resolve_and_validate_url` + `PinnedIpBackend` (`httpcore`), blocking private, loopback, link-local, multicast, reserved, unspecified, CGNAT (`100.64.0.0/10`), RFC 2544/TEST-NET/`0.0.0.0/8`, IPv4-mapped IPv6, and IPv6 `%` zone IDs. Authenticated POST refuses redirects so bearer tokens never leak.
2. **Identity & Access Control (`packages/core/auth.py`, `services/api/routes.py`)**:
   - Deny-by-default RBAC: `VIEWER < ANALYST < APPROVER < ADMIN`.
   - Passwords hashed with **Argon2id** (`argon2-cffi==25.1.0`, mandatory in production).
   - Sessions store SHA-256 `token_hash` only in Postgres `auth_sessions`; enforce idle timeout (`1800s`), absolute lifetime (`28800s`), concurrent cap (`5`), fixation rotation on login, immediate logout revocation, and CSRF double-submit on cookie mutations (including logout).
   - Object-level isolation: `ADMIN` global; `ANALYST`/`APPROVER` tenant-scoped; `VIEWER` tenant + owner-scoped. Idempotency keys are tenant-namespaced.
3. **AI, RAG & MCP (`packages/core/context.py`, `severity.py`, `llm.py`, `tools.py`, `services/mcp/server.py`)**:
   - Single LLM gateway with `max_tokens`, prompt/response caps, bounded retries/jitter, circuit breaker, rate limit, explicit fallback labeling, and full metadata (`provider`, `model_id`, `prompt_version`, `schema_version`, `request_hash`, `response_hash`).
   - `defusedxml==0.7.1` + `DOCTYPE`/`ENTITY` rejection for RSS feeds.
   - Static `ToolRegistry` forbids shell/SQL/FS/URL/approval/policy/audit/trading tools. Stdio MCP defaults to `viewer`, validates JSON-RPC `id`/method strictly, caps output bytes, and redacts secrets.
4. **Database & Audit (`migrations/0001`–`0005`, `packages/db/`, `packages/core/audit.py`, `checkpoint_export.py`)**:
   - Runtime role `veridict_runtime` (`veridict_app`, non-superuser, no DDL, no audit mutation).
   - Atomic single-transaction bundles for investigations, approvals, and replays.
   - Tamper-evident SHA-256 hash chain + Ed25519 asymmetric checkpoint signing (plus legacy HMAC-SHA256) exported externally.
