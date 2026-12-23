# VERIDICT — Enterprise Requirements Matrix

> Mapped against published **OWASP ASVS 5.0.0** (Level 2 baseline + high-assurance Level 3 financial items), **OWASP API Security Top 10 (2023)**, **OWASP GenAI Security Project**, **NIST SSDF SP 800-218 / 800-218A**, **NIST AI RMF GenAI Profile**, **NIST SP 800-207 (Zero Trust)**, and **SLSA 1.2**.
> **Status definitions:** `PASS` (implemented & locally verified), `PARTIAL` (interface/local adapter built; external infra needed), `BLOCKED` (requires external cloud/IdP/CI/pentest). **No compliance certification is claimed.**

## A. OWASP ASVS 5.0.0 (L2 Baseline + Applicable L3 Financial Controls)

| ID | Control Area | Current Implementation | Verification | Status |
|---|---|---|---|---|
| V2 / V6 (Auth & Passwords) | Argon2id, generic errors, timing equalization, lockout, MFA/TOTP, step-up | `auth.py`, `enterprise_iam.py`, `argon2-cffi==25.1.0` | `test_argon2id_*`, `test_totp_mfa_*` | **PASS** (enterprise IdP wiring **PARTIAL**) |
| V3 / V7 (Sessions) | Hashed tokens, idle (`1800s`), absolute (`28800s`), concurrent cap (`5`), fixation rotation, logout CSRF | `0004_sessions.sql`, `0005_security_hardening.sql`, `auth.py`, `routes.py` | `test_auth_session_lifecycle_*`, restart E2E | **PASS** |
| V4 / V8 (Access Control) | Deny-by-default RBAC, tenant + `VIEWER` owner scoping, SoD, dual-control policy | `auth.py`, `service.py`, `enterprise_iam.py` | `test_idor_*`, `test_totp_mfa_*` | **PASS** |
| V5 / V1 (Validation & Injection) | Strict Pydantic v2 (`extra="forbid"`), parameterized SQL, `defusedxml==0.7.1`, CRLF/log redaction | `contracts.py`, `control_plane.py`, `news.py`, `logging_utils.py` | `bandit` `0H/0M`, `test_targeted_hardening.py` | **PASS** |
| V11 / V6 (Crypto & Keys) | Ed25519 asymmetric checkpoints, AES-256-GCM envelope encryption, key rotation/revocation | `kms.py`, `checkpoint_export.py`, `cryptography==51.0.1` | `test_kms_*`, `test_ed25519_*` | **PARTIAL** (HSM/KMS external adapter `BLOCKED` pending cloud creds) |
| V13 (API Security) | Rate limits (stricter login), body limits, CSP/HSTS/`Permissions-Policy`, `/v1`, `/health` vs `/ready` | `security.py`, `main.py`, `routes.py` | `test_api_v1_*`, `test_oversized_*` | **PASS** |
| V14 / V16 (Audit & Logging) | Atomic SHA-256 chain, non-superuser role, triggers, Ed25519 export, secret-redacting JSON logs | `audit.py`, `checkpoint_export.py`, `worm_storage.py` | `PG_ATOMIC_ROLLBACK_OK`, `ED25519_AND_RESTART_OK` | **PASS** (off-host WORM **BLOCKED** pending bucket) |
| L3 (External IdP / HSM / Pentest) | OIDC/SAML live IdP, HSM-backed keys, independent pen test | Interfaces implemented (`OidcIdentityProvider`, `UnconfiguredSamlProvider`, `ExternalKmsProvider`) | Unit tests only; live integrations external | **BLOCKED** |

## B. OWASP API Security Top 10 (2023)

| ID | Risk | Status | Evidence / Gap |
|---|---|---|---|
| API1 | Broken Object Level Authorization (IDOR) | **PASS** | Tenant + `VIEWER` owner scoping + namespaced idempotency keys verified (`403`). |
| API2 | Broken Authentication | **PASS** | Argon2id, hashed DB sessions, fixation rotation, lockout tracker, CSRF. |
| API3 | Broken Object Property Level Auth | **PASS** | Strict `extra="forbid"` Pydantic request/response contracts. |
| API4 | Unrestricted Resource Consumption | **PASS** | Body cap (`413`), rate limits (`429`), bounded buckets/pagination/`max_tokens`, ML semaphore. |
| API5 | Broken Function Level Authorization | **PASS** | `ADMIN`-only `/audit/events`, `/policies`, `/system/metrics`; `APPROVER`-only approvals. |
| API6 | Unrestricted Access to Sensitive Flows | **PASS** | SoD, dual-control policy workflow, login rate limit, human-only approvals. |
| API7 | SSRF | **PASS** | Allowlists, `PinnedIpBackend`, CGNAT/IPv6/zone-ID blocking, no POST redirects. |
| API8 | Security Misconfiguration | **PASS** | Fail-closed prod config, docs disabled in prod, `127.0.0.1` DB bind, `veridict_runtime`. |
| API9 | Improper Inventory Management | **PASS** | Full route inventory in `docs/API_SECURITY_MATRIX.md`, `/v1` versioning. |
| API10 | Unsafe Consumption of APIs | **PASS** | Schema validation, byte caps, `defusedxml`, fallback metadata & circuit breaker. |

## C. OWASP GenAI, NIST & SLSA Mapping

| Framework | Scope | Status | Evidence / Remaining External Action |
|---|---|---|---|
| **OWASP GenAI Top 10** | Prompt injection, output validation, excessive agency, supply chain, vector isolation, unbounded consumption | **PASS (local)** | 8-scenario adversarial matrix, `ToolRegistry`, `embedding_model` filter, `max_tokens`. |
| **NIST SSDF SP 800-218 / 218A** | Secure dev, locked deps, SAST/SCA, AI model input/output checks | **PARTIAL** | Local `ruff`/`bandit`/`pip-audit`/`npm audit` passed; remote CI **BLOCKED** pending push. |
| **NIST AI RMF GenAI Profile** | Governance, abstention, human oversight, provenance, fallback visibility | **PASS (local)** | Deterministic `Decimal` math, human-only `APPROVED`, provenance hashes. |
| **NIST SP 800-207 (Zero Trust)** | Explicit authz per call, least privilege, no implicit trust in network/documents/MCP | **PARTIAL** | Enforced inside API/MCP/DB; mTLS/service-mesh for multi-host deployment deferred. |
| **SLSA 1.2** | Pinned Actions SHAs, locked dependencies, CycloneDX SBOM | **PARTIAL** | Configured in `.github/workflows/ci.yml`; signed provenance attestation requires remote CI run. |
