# VERIDICT — Security Requirements Matrix

> Status definitions: **PASS** (implemented & locally verified), **PARTIAL** (implemented with documented limitation), **BLOCKED** (requires external environment/key/CI).

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| SEC-01 | Argon2id enforced in production; no default admin | **PASS** | `packages/core/auth.py`, `argon2-cffi==25.1.0`, `test_argon2id_hashing_and_production_enforcement`. |
| SEC-02 | Durable sessions (idle, absolute, concurrent cap, fixation, CSRF incl. logout) | **PASS** | `migrations/0004_sessions.sql`, `0005_security_hardening.sql`, `test_auth_session_lifecycle_*`, `test_cookie_logout_*`. |
| SEC-03 | MFA (TOTP/WebAuthn) for enterprise admins | **PARTIAL** | Architectural requirement documented; not implemented for single-user demo scope. |
| SEC-04 | Deny-by-default RBAC, tenant isolation, viewer owner scoping, SoD | **PASS** | `test_api.py`, `test_production_hardening.py`, `test_targeted_hardening.py`. |
| SEC-05 | PostgreSQL Row-Level Security (RLS) | **PARTIAL** | App-layer tenant/owner checks + non-superuser `veridict_runtime` verified; RLS deferred to avoid pool tenant-leak complexity. |
| SEC-06 | SSRF, CGNAT, IPv6 zone-ID, IPv4-mapped IPv6, DNS rebinding, LLM fallback | **PASS** | `packages/core/net_security.py`, `llm.py`, `test_targeted_hardening.py` (16 address cases + redirect + fallback). |
| SEC-07 | XXE / DTD / entity expansion & oversized XML | **PASS** | `defusedxml==0.7.1` in `packages/data/news.py`, Bandit `0 High / 0 Medium`. |
| SEC-08 | Prompt injection, delimiter escape, fabricated citations, `extra="forbid"` | **PASS** | `test_prompt_injection_matrix_*` (8 scenarios), `test_severity.py`. |
| SEC-09 | Single LLM gateway, `max_tokens`, fallback metadata, circuit breaker | **PASS** | `packages/core/llm.py`, `severity.py`, `MODEL_ASSESSMENTS_ROW` verified in Postgres. |
| SEC-10 | Static least-privilege `ToolRegistry` & hardened stdio MCP | **PASS** | `packages/core/tools.py`, `services/mcp/server.py`, `test_mcp_strict_*`. |
| SEC-11 | Atomic investigation/approval/replay + audit transactions | **PASS** | `save_investigation_bundle`, `save_approval_bundle`, `save_replay_bundle`, `PG_ATOMIC_ROLLBACK_OK`. |
| SEC-12 | Ed25519 asymmetric checkpoints & public-key verification | **PASS (local)** | `packages/core/checkpoint_export.py`, `test_ed25519_*`. Off-host KMS/WORM storage remains **PARTIAL** (deployment prerequisite). |
| SEC-13 | Non-superuser DB runtime role & Docker loopback/limits | **PASS** | `veridict_runtime` `(F,F,F,F)`, 9 denials, `127.0.0.1:5432`, `896MiB`/`1.0 CPU`/`64 PIDs`. |
| SEC-14 | Scanners: Ruff defect rules, Bandit, `pip-audit`, `npm audit` | **PASS** | Ruff `F401,BLE001,B017` clean; Bandit `0H/0M/3L`; `pip-audit` `0` vulns; `npm audit` `0` vulns. |
| SEC-15 | Remote CI (`gitleaks`, `trivy`, SBOM, DAST/ZAP) | **BLOCKED** | Not run locally (`gh` absent; changes uncommitted/unpushed; ZAP not installed). Configured in `.github/workflows/ci.yml`. |
| SEC-16 | Encryption at rest (TDE / volume encryption) | **PARTIAL** | Transport is HTTPS for external providers; disk/volume encryption depends on host OS/BitLocker or cloud KMS. |
