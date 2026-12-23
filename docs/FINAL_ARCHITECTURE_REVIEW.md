# VERIDICT — Independent Principal Architecture & Security Review

> **Decision-support demonstration — not a trading or investment instruction.**
> Review date: **2026-12-20** (Windows 11, Intel i5-13500H, 16 GB RAM, 512 GB SSD, Python `3.13.7`, Node `v24.14.0`, Docker `29.10.1`, PostgreSQL 17 + `pgvector 1.0.0`).
> No product features were added, no large refactors were performed, and **no Git commits or pushes were made**.

---

## 1. Release-Readiness Verdict

**Verdict: READY FOR CONTROLLED DEMO / PORTFOLIO SHOWCASE — NOT ENTERPRISE PRODUCTION-READY.**

VERIDICT cleanly enforces its core invariant (LLM interprets untrusted text; deterministic `Decimal` code owns math, policy, RBAC, approvals, and append-only audit records) and passes all 81 automated tests, live non-superuser DB denials, fresh backup/restore, and real OS process restart E2E. However, **1 High** and **6 Medium** architecture/security findings plus unexecuted remote CI scanners (`gitleaks`, `trivy`) and external immutable checkpoint hosting remain before any real production deployment.

---

## 2. Severity-Ranked Findings (Source-Code Verified)

| ID | Severity | Location | Finding & Evidence | Recommended Fix |
|---|---|---|---|---|
| **H-1** | **HIGH** | `packages/core/llm.py:143–149` | `LLM_FALLBACK_URL` only checks `url.startswith("https://")`. Unlike `net_security.fetch_allowlisted_bytes`, it has **no host allowlist and no IP-pinned DNS validation**, allowing SSRF if `LLM_FALLBACK_URL` is misconfigured or attacker-influenced. | Enforce explicit `LLM_FALLBACK_ALLOWED_HOSTS` allowlist + `resolve_and_validate_url` + `PinnedIpBackend` inside `_post_with_retries`. |
| **M-1** | **MEDIUM** | `packages/core/net_security.py:22–31, 78` | Empirical Python 3.13 check proved **CGNAT `100.64.0.1` returns `priv=False, loop=False, ll=False, res=False`**, so `100.64.0.0/10` (RFC 6598) is not blocked. Also, IPv6 zone-ID strings (e.g., `fe80::1%eth0`) raise unhandled `ValueError` instead of `UnsafeURLError`. *(Confirmed `::ffff:127.0.0.1`, `::ffff:169.254.169.254`, `::ffff:10.0.0.1`, `::ffff:192.168.1.1`, `fc00::1`, `fe80::1`, and `0.0.0.0` ARE blocked.)* | Explicitly add `ipaddress.ip_network("100.64.0.0/10")` check, strip/reject IPv6 zone IDs, and convert `ValueError` to `UnsafeURLError`. |
| **M-2** | **MEDIUM** | `packages/data/news.py:5, 59` | Bandit **`B314` (Medium, CWE-20)** & **`B405` (Low)**: uses `xml.etree.ElementTree.fromstring` on external RSS XML. Partially mitigated by rejecting `<!ENTITY`/`<!DOCTYPE`, but stdlib XML is still discouraged for untrusted input. | Replace with `defusedxml.ElementTree.fromstring`. |
| **M-3** | **MEDIUM** | `packages/core/service.py:209–276` | **Non-atomic cross-store write**: `run_investigation(...)` appends `investigation.completed` to `PostgresAuditStore` *before* `store.save_investigation(...)` and `checkpointer.save(...)`. A failure in `save_investigation` leaves an orphaned audit event with no investigation row. | Wrap `save_investigation` + `audit_log.append(..., conn=conn)` in one PostgreSQL transaction (or use an outbox/compensating `investigation.failed` event). |
| **M-4** | **MEDIUM** | `packages/core/severity.py:161`, `packages/db/control_plane.py:282–297` | `severity.py` calls legacy `complete()` rather than `complete_response()`, losing actual fallback provider/model/usage metadata. `control_plane.py` writes placeholder `provider="gateway"` and `model_id=severity_source`, omitting `request_hash`, `response_hash`, and `cassette_key`. | Switch `severity.py` to `complete_response()` and persist real provider, model, hashes, and fallback metadata in `model_assessments`. |
| **M-5** | **MEDIUM** | `packages/core/audit.py`, `packages/core/checkpoint_export.py` | Signed checkpoints currently use **symmetric HMAC-SHA256** (`VERIDICT_AUDIT_SIGNING_KEY`), meaning any verifier needs the same secret that can forge checkpoints, and local JSONL export sits on the same host. | Transition to **Ed25519 asymmetric signing** with external private-key management and WORM off-host storage (see Section 4). |
| **M-6** | **MEDIUM** | Cold-start path (`embeddings.py`, `reranker.py`, `agents.py`) | Real cold `POST /investigations` timed out once at `60s` when host RAM was `13.01/15.7 GB` and succeeded on re-run in **`36.9s`**. Lazy loading saves idle RAM (`97.71 MB`) but creates noticeable first-request latency under laptop memory pressure. | Keep lazy loading on laptops; in server deployments warm models once at deploy time or set explicit client timeouts / async job polling if cold latency violates UX SLOs. |
| **L-1** | **LOW** | `services/api/routes.py:169–175, 408–418` | `POST /auth/logout` clears the session cookie without CSRF validation (minor logout-CSRF DoS). `GET /audit/verify` triggers a full streaming chain scan per call (mitigated by `60/min` rate limit). | Validate CSRF header on cookie-authenticated logout; cache latest verified head + incremental tail verification for large audit logs. |
| **L-2** | **LOW** | `packages/core/llm.py:30, 376` | `list_models()` uses raw `httpx.get(GROQ_MODELS_URL, ...)` without a response byte cap. `OPENAI_COMPAT_URLS` is unused. | Stream and cap response bytes in `list_models()`; remove `OPENAI_COMPAT_URLS`. |
| **L-3** | **LOW** | `packages/core/auth.py:249–254`, `docker-compose.yml:10` | `require_tenant_access()` has an empty `if` block (`pass`) for `VIEWER` owner scoping (within-tenant viewers see all tenant investigations). `docker-compose.yml` uses `${POSTGRES_PASSWORD:-}` so existing `veridict_pgdata` restarts without duplication; fresh volumes require a password in `.env`. | Tighten owner check if private books are needed; use a separate `docker-compose.prod.yml` requiring `POSTGRES_PASSWORD:?`. |
| **L-4** | **LOW** | Repo-wide (Ruff) | Ruff reported **137 errors** (`96` auto-fixable): `39 FURB157`, `33 SIM117`, `21 UP017`, `15 B008` (FastAPI `Depends`/`Query` defaults), `4 BLE001`, `4 UP037`, `4 TRY004`, `4 UP012`, `4 I001`, `3 F401` (`news.py:datetime`, `control_plane.py:json`, `test_security_and_control_plane.py:AuthService`), `2 B017`, `2 UP035`, `2 PYI041`. | Clean up the 3 unused imports, narrow the 4 `BLE001` catches (`agents.py:128`, `auth.py:74,84`, `routes.py:403`), and run `ruff check --fix` in a dedicated formatting commit. |
| **I-1** | **INFO** | `packages/core/knowledge.py`, `packages/core/retrieval.py` | Deprecated in-memory prototypes remain solely for `tests/unit/test_retrieval.py`. | Remove once prototype test is retired or moved. |
| **I-2** | **INFO** | `tests/unit/` + `services/api/security.py` | In `packages/core/net_security.py`, passing a custom `httpx.Client` (test-injection path) bypasses `PinnedIpBackend`. All production callers pass `client=None`. | Keep production callers on `client=None` and document test-only parameter. |

---

## 3. Outbound HTTP & Security Boundary Verification

| Callsite | Implementation | Redirects | TLS Verify | IP Pinning | Status |
|---|---|---|---|---|---|
| `packages/data/sec_edgar.py` | `net_security.fetch_allowlisted_bytes` | Per-hop re-validation, max 3 | `ssl.create_default_context()` | `PinnedIpBackend` | **PASS** *(add CGNAT `100.64.0.0/10` + zone-ID guard)* |
| `packages/data/market_data.py` | `net_security.fetch_allowlisted_bytes` (disabled by default) | Per-hop re-validation, max 2 | `ssl.create_default_context()` | `PinnedIpBackend` | **PASS** |
| `packages/data/news.py` | `net_security.fetch_allowlisted_bytes` | Per-hop re-validation, max 2 | `ssl.create_default_context()` | `PinnedIpBackend` | **PASS** *(upgrade XML parser to `defusedxml`)* |
| `packages/core/llm.py` (`groq`) | Fixed `GROQ_URL` via `httpx.Client` | `follow_redirects=False` | Default TLS verify | Fixed vendor hostname | **PASS** |
| `packages/core/llm.py` (`fallback_openai_compat`) | Env `LLM_FALLBACK_URL` via `httpx.Client` | `follow_redirects=False` | Default TLS verify | **NONE** | **FAIL — see H-1** |
| `packages/core/llm.py` (`list_models`) | Fixed `GROQ_MODELS_URL` via `httpx.get` | `follow_redirects=False` | Default TLS verify | Fixed vendor hostname | **PARTIAL — no byte cap (L-2)** |

**RBAC / Tenant / Session / CSRF / Password / MCP review:**
- **Tenant isolation & IDOR**: All investigation endpoints (`/investigations/{id}`, `/evidence`, `/notes`, `/approvals`, `/replay`) enforce `require_tenant_access` (`403` cross-tenant verified). Client `idempotency_key` values are tenant-namespaced. `GET /audit/events` is `ADMIN`-only.
- **Sessions & CSRF**: Hashed SHA-256 tokens stored in Postgres `auth_sessions`; plaintext never persisted. Revocation verified across OS restart. Cookie flags: `HttpOnly; Max-Age=3600; Path=/; SameSite=lax` (`Secure` enabled when `VERIDICT_ENV=production`). Cookie-authenticated mutations require `X-CSRF-Token`.
- **Passwords**: `argon2-cffi==25.1.0` locked in `uv.lock`; `$argon2id$` verified in Postgres; production fails startup closed if `argon2-cffi` is absent.
- **MCP**: Stdio-only JSON-RPC 2.0, defaults to `viewer`, reuses `ToolRegistry` RBAC + Pydantic `extra="forbid"`, blocks forbidden tool names (`execute_sql`, `run_shell`, `approve_decision`, `mutate_policy`, `place_order`, etc.).

---

## 4. HMAC → Ed25519 Checkpoint Transition Requirements

Current design uses **HMAC-SHA256** (`VERIDICT_AUDIT_SIGNING_KEY` read from env, appended to local JSONL). Because HMAC is symmetric, any verifier holding the key can also forge checkpoints.

**Production transition requirements:**
1. **Asymmetric algorithm**: Replace HMAC-SHA256 with **Ed25519** (`cryptography` library or KMS asymmetric signing) signing canonical payload `f"{version}|{sequence}|{record_hash}|{key_id}|{occurred_at_utc}"`.
2. **External private-key custody**: Keep the Ed25519 private key exclusively in a KMS/HSM or dedicated signing service (never on the API host or inside Postgres). Expose only a `sign(digest)` RPC to the checkpoint job.
3. **Public-key distribution & rotation**: Publish versioned public keys (`key_id -> ed25519_pub`) in a read-only keyring/Git-signed manifest so independent auditors verify checkpoints **without any signing privilege**. Retain old public keys indefinitely to verify historical checkpoints.
4. **External immutable storage**: Ship exported checkpoints to an append-only off-host store (e.g., S3 Object Lock Compliance Mode, separate WORM log host, or transparency log). **A checkpoint row inside Postgres is never externally immutable.**
5. **Re-anchoring & alerting**: Run scheduled checkpoint exports (e.g., every 100 events or hourly) and page on missing checkpoint, sequence regression, or signature mismatch.

---

## 5. Actual Scanner Execution Results

| Tool | Executed? | Actual Result |
|---|---|---|
| `uvx ruff check --statistics packages services tests` | **YES (local)** | **137 errors** (`96` auto-fixable); breakdown in L-4. |
| `uvx bandit -r packages services -f txt -q` | **YES (local)** | `7,640` LOC scanned: **0 High, 1 Medium** (`B314` `news.py:59`), **4 Low** (`B405` `news.py:5`, 2× `B311` jitter `llm.py:204,217`, 1× `B105` false positive `"token_type": "bearer"` `routes.py:162`). |
| `uvx pip-audit --progress-spinner off` | **YES (local)** | **`No known vulnerabilities found`**. |
| `npm audit --json` *(prior step, lockfile unchanged)* | **YES (local)** | **0 vulnerabilities** (`info=0, low=0, moderate=0, high=0, critical=0`). |
| `gitleaks` / GitHub Actions workflow | **NO** | `gh` CLI is not installed locally and working tree is uncommitted/unpushed; **not pushed without permission**. |
| `trivy` container image scan | **NO** | Not installed locally; runs in `.github/workflows/ci.yml` once pushed. |

---

## 6. Post-Migration Backup, Runtime Role, Load Metrics & Test Runs

### Fresh Post-Migration Backup & Clean Restore (`0001`–`0004`)
- Backup: `veridict_post_mig_0004.dump` (`477,932` bytes via `pg_dump -Fc`).
- Clean restore into `veridict_post_restore_test`: **`tables=22, docs=3, chunks=158, migrations=4`** (temp DB dropped cleanly).

### Live Runtime DB Role Verification (`veridict_runtime` on main `veridict` DB)
- `IDENTITY`: `('veridict_runtime', 'veridict_runtime')`
- `PRIV_FLAGS`: `(False, False, False, False)` (`rolsuper`, `rolcreatedb`, `rolcreaterole`, `rolbypassrls`)
- `READ_MAIN_DB`: `docs=3 chunks=158`
- **All 9 prohibited operations returned `InsufficientPrivilege`**: `CREATE_ROLE`, `CREATE_TABLE`, `ALTER_TABLE`, `DELETE_AUDIT`, `UPDATE_AUDIT`, `TRUNCATE_AUDIT`, `DELETE_INV`, `UPDATE_POLICY`, `DELETE_APPROVAL`.

### Combined App Tree (`worker_pid=28060`) + `veridict-db` Measurements (16 GB RAM Laptop)

| Stage | App Tree RSS | App CPU | `veridict-db` CPU / Mem / PIDs | Host RAM | Notes |
|---|---:|---:|---|---|---|
| Idle (after `/health`, no ML) | `97.71 MB` | `2.55 s` | `0.00%` / `75.46 MiB / 896 MiB` / `7` | `13.05 / 15.7 GB` | Zero models loaded |
| After cold full investigation | `736.97 MB` | `16.72 s` | `0.06%` / `76.14 MiB / 896 MiB` / `7` | `13.13 / 15.7 GB` | `36.9s` cold (`NO_ESCALATION`, loss `$40.00`) |
| Bounded concurrent load (4×16) | `738.25 MB` | `16.89 s` | `0.20%` / `83.05 MiB / 896 MiB` / `11` | `13.20 / 15.7 GB` | `4,849.2 ms`, all 16 HTTP `200 OK` |

### Complete Test Suite Re-Run
- `uv run pytest -m "not integration" --ignore=tests/unit/test_api.py --ignore=tests/unit/test_production_hardening.py -q` → **55 passed, 14 deselected in `2.89s`**
- `uv run pytest tests/unit/test_api.py tests/unit/test_production_hardening.py -q` → **12 passed in `6.79s`**
- `uv run pytest -m integration -q` → **14 passed, 67 deselected in `55.40s`**
- Real OS process restart E2E (`review_measure.py`) → **`session_survived=True approval_survived=True replay_exact=True logout_revoked=True ext_cp_valid=True count=4`**
- **Total Python tests verified: 81 / 81 passed.**

---

## 7. Proposed Logical Git Commit Plan (Do NOT Commit/Push Without Approval)

1. **`P0` — Database hardening, migrations & least privilege**
   - `migrations/0001_init.sql`, `0002_control_plane.sql`, `0003_least_privilege_roles.sql`, `0004_sessions.sql`
   - `docker-compose.yml`, `Dockerfile`, `.env.example`, `.gitignore`
   - `packages/db/connection.py`, `migrate.py`, `repository.py`, `search.py`, `control_plane.py`
2. **`P1` — Trust boundaries, contracts, auth, sessions, LLM gateway & SSRF**
   - `pyproject.toml`, `uv.lock`
   - `packages/core/config.py`, `contracts.py`, `events.py`, `portfolio.py`, `policy.py`, `severity.py`, `context.py`, `entities.py`, `ml_runtime.py`, `embeddings.py`, `reranker.py`, `chunking.py`, `ingest.py`, `retrieve.py`, `logging_utils.py`
   - `packages/core/llm.py`, `cassette.py`, `net_security.py`, `auth.py`, `audit.py`, `checkpoint_export.py`, `checkpointer.py`, `service.py`, `agents.py`, `investigation.py`, `tools.py`, `replay.py`, `backtest.py`, `evals.py`, `main.py`
   - `packages/data/providers.py`, `market_data.py`, `news.py`, `sec_edgar.py`
   - `services/api/security.py`, `routes.py`, `main.py`, `services/mcp/`
3. **`P2` — Frontend dashboard, CI, tests & documentation**
   - `frontend/`
   - `.github/workflows/ci.yml`
   - `data/golden_dataset.json`, `tests/unit/*`
   - `README.md`, `docs/architecture.md`, `docs/FINAL_VERIFICATION_REPORT.md`, `docs/PRODUCTION_HARDENING_REPORT.md`, `docs/FINAL_ARCHITECTURE_REVIEW.md`
