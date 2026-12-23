# VERIDICT — Threat Model (STRIDE)

> **Decision-support demonstration — not a trading or investment instruction.**
> Last verified: **2026-12-20** against VERIDICT v0.2.0 (`migrations/0001`–`0005`).

## 1. Protected Assets & Data Classification

| Asset | Classification | Primary Storage / Boundary |
|---|---|---|
| API keys, DB passwords, signing keys (`GROQ_API_KEY`, `DATABASE_URL`, `VERIDICT_AUDIT_SIGNING_KEY`, Ed25519 private key) | **Secret** | Environment / external KMS (never committed, never in DB, never in logs/checkpoints). |
| User credentials & session tokens | **Confidential** | `users` (`$argon2id$`), `auth_sessions` (SHA-256 `token_hash` only). |
| Portfolio positions & calculated exposures | **Confidential** | Inline request / snapshots / `calculation_runs` (never sent to LLM). |
| Investigations, notes, approvals, policy versions | **Internal / Governance** | PostgreSQL (`tenant_id` / `owner_id` scoped). |
| Audit hash chain & signed checkpoints | **Integrity-Critical** | `audit_events` (append-only triggers + `veridict_app`), external JSONL/WORM export. |
| SEC 10-K filings & news headlines | **Public / Untrusted** | `documents`, `chunks` (treated strictly as untrusted data). |

## 2. Trust Boundaries & Data Flows

1. **Client / Browser → FastAPI (`127.0.0.1:8000`)**: Untrusted HTTP boundary; guarded by body limits (`413`), rate limits (`429`, stricter on `/auth/login`), CORS allowlist, CSRF double-submit, auth/RBAC, Pydantic v2 (`extra="forbid"`).
2. **FastAPI / Service → PostgreSQL (`127.0.0.1:5432`)**: Runtime connects as non-superuser `veridict_runtime` (`veridict_app` role, `statement_timeout=5000ms`, pool cap `4`). Migration/admin role `veridict` kept strictly separate.
3. **Agent / Quant → External LLM Gateway**: Only untrusted event + `<untrusted_evidence>` passages leave the host; portfolio holdings, secrets, and DB credentials are excluded. Validated against strict schema + `max_tokens` + byte cap + `PinnedIpBackend`.
4. **Ingestion → External SEC / RSS / Market Hosts**: Fixed allowlists, HTTPS-only, IP-pinned TCP (CGNAT, loopback, private, link-local, reserved, IPv4-mapped IPv6, zone-IDs blocked), redirect validation, `defusedxml`.
5. **Local MCP Client → `services/mcp/server.py` (stdio)**: Defaults to `viewer`, reuses `ToolRegistry` allowlist + RBAC + output byte cap + secret redaction.

## 3. STRIDE Analysis

| Category | Threat Actor / Scenario | Preventive Controls | Detective / Recovery Controls |
|---|---|---|---|
| **Spoofing** | External attacker brute-forcing logins or hijacking sessions. | Argon2id (`argon2-cffi`), generic `"Invalid credentials"` + dummy hash verify, `10/min` login rate limit, session fixation rotation, hashed tokens, `HttpOnly`/`SameSite=lax`/`Secure` (prod), idle + absolute + concurrent session caps. | `auth.login_failed` audit events, `auth_sessions` revocation, session pruning. |
| **Tampering** | Malicious insider/DB user altering audit history, policies, or approvals. | `veridict_runtime` non-superuser role (`UPDATE/DELETE/TRUNCATE` revoked), DB immutability triggers, atomic single-transaction bundles, canonical SHA-256 chain + row-lock `audit_chain_head`. | Ed25519 asymmetric / HMAC external checkpoint export & verifier (`verify_against_external_file` / `verify_checkpoint_ed25519`); verified backups. |
| **Repudiation** | Approver denying a decision or analyst self-approving. | Mandatory authenticated actor, separation of duties (`owner_id != actor_id`), mandatory reason, append-only `approval_actions` + `audit_events`. | `verify_detailed()` chain check, `approval.denied` audit record, exact replay. |
| **Information Disclosure** | Cross-tenant IDOR, error leaks, secrets in logs/prompts/MCP. | Tenant + `VIEWER` owner scoping, tenant-namespaced idempotency keys, `ADMIN`-only `/audit/events` & `/system/metrics`, sanitized `500` handler, docs disabled in prod, log/MCP redaction, checkpointer secret-key guard. | Secret scanning (`gitleaks` in CI), regression IDOR suite. |
| **Denial of Service** | Oversized payloads, XML bombs, random-path rate-limit OOM, LLM/CPU exhaustion. | Pure ASGI body limiter (`413`), bounded rate-limit buckets (`2048`), `defusedxml` + byte caps, `max_tokens`, `offset <= 10000`, ML inference semaphore + thread caps, single-worker `JobManager`, Postgres `mem_limit: 896m`, `cpus: 1.0`, `pids_limit: 64`. | `METRICS` counters/latencies, `/health` & `/ready`, circuit breaker. |
| **Elevation of Privilege** | Indirect prompt injection in SEC filing/news or compromised MCP client calling privileged tools. | Delimited `<untrusted_evidence>` + tag neutralization, strict Pydantic validation, citation membership check, fail-closed `ABSTAIN`, static `ToolRegistry` forbidding SQL/shell/FS/approval/policy/audit/trading tools, deterministic code owns money/policy/DB. | `tool.denied` audit events, prompt-injection regression matrix (8 scenarios). |

*Note:* Database triggers do **not** defend against a compromised PostgreSQL superuser; off-host immutable Ed25519 checkpoints and external backups are required for that threat model.
