# VERIDICT — Backend & Security Gap Analysis (Phase 0)

> **Date:** 2026-12-20 | **Scope:** Full repository reconnaissance against `tests/left4.md` Parts A–I.
> **Note:** `PROJECT_STATUS.md` does not exist in this repository; status is derived directly from live source files and prior verification reports.

---

## 1. FastAPI Route Inventory (`services/api/routes.py` & `main.py`)

| Method & Path | Auth | Min Role | Tenant / Owner Check | Current Gaps |
|---|---|---|---|---|
| `GET /health` | None | Public | N/A | Liveness exists; **missing separate `GET /ready`** (DB readiness check). |
| `POST /auth/login` | None | Public | N/A | **No dedicated stricter login rate limit**; **no dummy hash verify** for unknown user (timing side-channel); **no session fixation rotation** of pre-existing cookie. |
| `POST /auth/logout` | Optional Bearer / Cookie | Public / Auth | Session owner | Cookie logout CSRF fixed in prior pass. |
| `GET /auth/me` | Required | Any auth | Self | OK. |
| `POST /events` | Required | `ANALYST` | Tenant-scoped | OK. |
| `POST /investigations` | Required | `ANALYST` | Tenant-namespaced idempotency | **Synchronous only** — long cold runs (`~30–37s`) hold HTTP socket open; add bounded durable async job option. |
| `GET /investigations` | Required | `VIEWER` | Admin: all / Analyst,Approver: tenant / Viewer: owner | OK. |
| `GET /investigations/{id}` | Required | `VIEWER` | `require_tenant_access` | OK. |
| `GET /investigations/{id}/evidence` | Required | `VIEWER` | `require_tenant_access` | OK. |
| `POST /investigations/{id}/notes` | Required | `ANALYST` | `require_tenant_access` | OK. |
| `POST /investigations/{id}/approvals` | Required | `APPROVER` | `require_tenant_access` + SoD | **Approval + checkpoint + audit not wrapped in one Postgres transaction**. |
| `POST /investigations/{id}/replay` | Required | `ANALYST` | `require_tenant_access` | **Replay + audit not wrapped in one Postgres transaction**. |
| `GET /evidence/search` | Required | `VIEWER` | Global public `sec_10k` corpus (`fixture`/`test` excluded in SQL) | OK. |
| `GET /audit/verify` | Required | `VIEWER` | Aggregate status only | Returns full-chain result; fine for demo, add rate/metrics visibility. |
| `GET /audit/events` | Required | `ADMIN` | Global admin | OK. |
| `GET /policies` | Required | `VIEWER` | Global read | OK. |
| `POST /policies` | Required | `ADMIN` | Global admin | OK. |
| `GET /system/status` | Required | `VIEWER` | Non-secret status | **Missing `ADMIN`-only `GET /system/metrics`** and `/v1` API versioning prefix. |

---

## 2. Database Ownership & Migration Map

| Migration | Tables / Objects | Runtime Role (`veridict_runtime` via `veridict_app`) |
|---|---|---|
| `0001_init.sql` | `vector` ext, `documents`, `chunks` (HNSW + GIN) | `SELECT, INSERT, UPDATE, DELETE` |
| `0002_control_plane.sql` | `users`, `market_events`, `entity_mappings`, `portfolio_snapshots`, `portfolio_positions`, `price_snapshots`, `fx_snapshots`, `policy_versions`, `investigations`, `evidence_sets`, `model_assessments`, `calculation_runs`, `approval_actions`, `replay_runs`, `workflow_checkpoints`, `audit_chain_head`, `audit_events`, `audit_checkpoints`, immutability triggers | Append-only (`SELECT, INSERT`) on audit/governance tables; `UPDATE/DELETE/TRUNCATE` revoked + triggers. `SELECT, INSERT, UPDATE` on `investigations`, `audit_chain_head`. |
| `0003_least_privilege_roles.sql` | `veridict_app` role & grants | Enforced; runtime login role `veridict_runtime` has `(False, False, False, False)` flags. |
| `0004_sessions.sql` | `auth_sessions` | `SELECT, INSERT, UPDATE, DELETE` |
| *Needed (`0005_security_hardening.sql`)* | `auth_sessions.last_seen_at`, `auth_sessions.max_expires_at`, `investigation_jobs`, `audit_checkpoints.algorithm` | Minimal grants (`SELECT, INSERT, UPDATE` on `investigation_jobs`). |

---

## 3. Severity-Ranked Gaps Remaining Before Phase 1–9 Implementation

| ID | Severity | Area | Gap |
|---|---|---|---|
| **G-1** | **HIGH** | Audit / Crypto | Checkpoints use **symmetric HMAC-SHA256** only; no **Ed25519 asymmetric signing** or public-key-only independent verifier. |
| **G-2** | **HIGH** | Transactions | `record_approval` and `replay_investigation` commit state, checkpoint, and audit event in separate connections instead of one atomic Postgres transaction. |
| **G-3** | **MEDIUM** | Auth Lifecycle | Missing idle session timeout, absolute session lifetime enforcement, concurrent session limit, dedicated stricter login rate limit, dummy Argon2id timing check on unknown username, and pre-login cookie revocation (session fixation guard). |
| **G-4** | **MEDIUM** | LLM Gateway | `max_tokens` is not explicitly capped on outbound LLM completion payloads; `LLM` latency/failure telemetry is logged only, not tracked in metrics. |
| **G-5** | **MEDIUM** | MCP Server | Tool output JSON size is uncapped; JSON-RPC `id` type validation is loose; error messages are not passed through secret redaction. |
| **G-6** | **MEDIUM** | API / Reliability | Missing `GET /ready` endpoint, `/v1` API versioning prefix, `Permissions-Policy`/HSTS headers, `ADMIN` `GET /system/metrics`, and durable bounded async investigation jobs (no Redis). |
| **G-7** | **MEDIUM** | Testing | Missing fuzz/property-based tests, concurrency tests for duplicate events & simultaneous approvals, full 8-scenario prompt-injection matrix, and Ed25519 / job / idle-timeout tests. |
| **G-8** | **LOW** | Retention & Docs | Missing explicit retention pruning helper (`packages/core/retention.py`) and complete 12-document operational/security pack (Part J). |
| **G-9** | **LOW** | Production Guard | `create_app()` does not expose a helper verifying non-superuser runtime DB identity in production/readiness. |
| **G-10** | **LOW** | Container / CI | `Dockerfile` lacks `HEALTHCHECK` and CI lacks SBOM export step. |
