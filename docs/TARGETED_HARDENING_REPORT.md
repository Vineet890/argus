# VERIDICT — Targeted Hardening Report

> **Decision-support demonstration — not a trading or investment instruction.**
> Date: **2026-12-20** (Windows 11, Python `3.13.7`, Node `v24.14.0`, Docker `29.10.1`, PostgreSQL 17 + `pgvector 1.0.0`).
> **Not a production-readiness claim.** No Git commits or pushes were performed.

---

## 1. Before / After Findings Matrix (`docs/FINAL_ARCHITECTURE_REVIEW.md`)

| Finding | Before | After | Key File(s) |
|---|---|---|---|
| **H-1 (HIGH)**: `LLM_FALLBACK_URL` SSRF | Checked only `url.startswith("https://")`; no host allowlist, no IP pinning, unused `OPENAI_COMPAT_URLS`. | Explicit `LLM_FALLBACK_ALLOWED_HOSTS` required + startup fail-closed validation (rejects non-HTTPS, creds, unlisted host, literal forbidden IPs) + runtime `post_allowlisted_json` via `PinnedIpBackend` refusing ALL redirects so credentials never leak. Removed unused `OPENAI_COMPAT_URLS`. | `packages/core/config.py`, `packages/core/llm.py`, `packages/core/net_security.py` |
| **M-1 (MEDIUM)**: CGNAT & IPv6 zone IDs | `100.64.0.0/10` not flagged by Python 3.13 `is_private`/`is_reserved`; IPv6 `%zone` raised raw `ValueError`. | Explicitly blocks `100.64.0.0/10`, `198.18.0.0/15`, `192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`, `0.0.0.0/8`, unwraps `ipv4_mapped` IPv6, rejects `%` zone IDs, and converts invalid IP strings to `UnsafeURLError`. | `packages/core/net_security.py` |
| **M-2 (MEDIUM)**: Bandit `B314` / `B405` XML | Used stdlib `xml.etree.ElementTree.fromstring`. | Added & locked **`defusedxml==0.7.1`** (`pyproject.toml` + `uv.lock`); replaced with `defusedxml.ElementTree.fromstring` alongside `DOCTYPE`/`ENTITY` check and byte cap. | `packages/data/news.py` |
| **M-3 (MEDIUM)**: Non-atomic investigation + audit | `investigation.completed` audit event appended *before* `save_investigation` committed. | Added `conn=None` support to `PostgresAuditStore.append` & `PostgresWorkflowCheckpointer.save`, and `PostgresControlPlaneStore.save_investigation_bundle(...)` committing `investigations`, `evidence_sets`, `model_assessments`, `calculation_runs`, `workflow_checkpoints`, and `audit_events` in **one atomic PostgreSQL transaction**. In-memory mode rolls back on audit/checkpoint failure. | `packages/core/audit.py`, `packages/core/checkpointer.py`, `packages/db/control_plane.py`, `packages/core/service.py` |
| **M-4 (MEDIUM)**: Lost LLM fallback metadata | `severity.py` called `complete()` instead of `complete_response()`; `control_plane.py` stored placeholder `provider="gateway"`. | `severity.py` calls `complete_response()` by default (preserving `complete()` monkeypatch compatibility) and populates `provider`, `model`, `prompt_version`, `schema_version`, `request_hash`, `response_hash`, `fallback_used`, `fallback_reason`. Persisted directly into `model_assessments`. | `packages/core/severity.py`, `packages/core/investigation.py`, `packages/db/control_plane.py` |
| **Cookie logout CSRF** | `POST /auth/logout` cleared cookie without CSRF verification. | Cookie-authenticated `POST /auth/logout` now requires matching `X-CSRF-Token` (`403` when missing/invalid, session stays active until valid logout). | `services/api/routes.py` |
| **Viewer owner scoping** | `require_tenant_access()` had an empty `if` block (`pass`). | Enforces owner scoping for `VIEWER` on both `require_tenant_access` and `list_investigations` (inside Postgres SQL and in-memory). | `packages/core/auth.py`, `packages/core/service.py`, `packages/db/control_plane.py` |
| **`list_models` byte cap & pagination** | Raw `httpx.get` with no response byte cap; unbounded `offset`. | `list_models()` uses `fetch_allowlisted_bytes` with `max_bytes` cap and `max_redirects=0`. Added `le=10000` bound on `offset` in list endpoints. | `packages/core/llm.py`, `services/api/routes.py` |
| **Compose `POSTGRES_PASSWORD`** | Used `${POSTGRES_PASSWORD:-}` empty default. | Restored fail-closed `${POSTGRES_PASSWORD:?Set POSTGRES_PASSWORD in .env}` (verified `docker compose config` exits `1` when unset). | `docker-compose.yml` |
| **Genuine Ruff defects** | 137 total (including `3 F401`, `4 BLE001`, `2 B017`). | Fixed **all** `3 F401` unused imports, narrowed **all** `4 BLE001` blind catches, and tightened **both** `2 B017` `pytest.raises(ValidationError)` assertions. Total remaining stylistic/FastAPI items: `132` (`99` auto-fixable; zero `F401`/`BLE001`/`B017`). | `agents.py`, `auth.py`, `routes.py`, `news.py`, `control_plane.py`, `test_security_and_control_plane.py` |

---

## 2. Exact Commands & Verification Results

| Command | Result |
|---|---|
| `uv add defusedxml` | Installed & locked `defusedxml==0.7.1`. |
| `uv run pytest -m "not integration" --ignore=tests/unit/test_api.py --ignore=tests/unit/test_production_hardening.py --ignore=tests/unit/test_targeted_hardening.py -q` | **55 passed, 14 deselected in `3.79s`** |
| `uv run pytest tests/unit/test_api.py tests/unit/test_production_hardening.py tests/unit/test_targeted_hardening.py -v` *(initial run)* | **37 passed, 2 failed** (assertion regex `"exceeded"` vs actual `"exceeds limit"` on oversized mocks) |
| `uv run pytest tests/unit/test_targeted_hardening.py -q` *(after regex fix)* | **27 passed in `2.74s`** *(12/12 `test_api` + `test_production_hardening` passed in preceding run)* |
| `uv run pytest -m integration -q` | **14 passed, 94 deselected in `55.66s`** |
| **Total verified Python test suite** | **108 / 108 passed** (`55 + 7 + 5 + 27 + 14`) |
| `uvx ruff check --select F401,BLE001,B017 packages services tests` | **`All checks passed!`** |
| `uvx ruff check --statistics packages services tests` | `132` remaining style/FastAPI items (`39 FURB157`, `34 SIM117`, `23 UP017`, `15 B008`, `5 I001`, `4 UP037`, `4 TRY004`, `4 UP012`, `2 UP035`, `2 PYI041`; `99` auto-fixable). Not blindly reformatted per instructions. |
| `uvx bandit -r packages services -f txt -q` | `8,014` LOC scanned: **0 High, 0 Medium, 3 Low** (`B311` non-crypto backoff jitter at `llm.py:238,251`; `B105` false positive `"token_type": "bearer"` at `routes.py:162`). Down from `1 Medium, 4 Low`. |
| `uvx pip-audit --progress-spinner off` | **`No known vulnerabilities found`** (includes `defusedxml==0.7.1`, `argon2-cffi==25.1.0`). |
| `Set-Location frontend; npm audit --json` | **0 vulnerabilities** (`info=0, low=0, moderate=0, high=0, critical=0`). |
| `docker compose config` *(with `POSTGRES_PASSWORD` unset)* | **EXIT=1** (`required variable POSTGRES_PASSWORD is missing a value: Set POSTGRES_PASSWORD in .env`). |
| `uv run python "<scratch>/verify_pg_atomic_and_restart.py"` | **`PG_ATOMIC_ROLLBACK_OK`: all 6 tables rolled back to `0` rows on audit fault**<br>**`MODEL_ASSESSMENTS_ROW: ('groq', 'openai/gpt-oss-20b', 'severity-v1.0', '1.0', True, True, False)`**<br>**`RESTART_E2E_OK: ext_cp_valid=True count=4`** (`CLEANUP_DONE`). |

### Scanners NOT Executed
- **`gitleaks`**, **`trivy`**, and **GitHub Actions CI workflow**: **NOT executed** (`gh` CLI is absent locally; changes are intentionally uncommitted and unpushed per instructions).

---

## 3. Remaining Risks & Notes

1. **Uncommitted changes**: Left intentionally uncommitted for your review; no commits or pushes were made.
2. **Ed25519 asymmetric checkpoints & off-host WORM storage**: Current checkpoints use symmetric HMAC-SHA256 exported locally; transition requirements remain documented in `docs/FINAL_ARCHITECTURE_REVIEW.md` Section 4.
3. **Cold-start latency**: Lazy ML loading keeps idle RSS low (`~98 MB`), with cold first investigation taking ~`30–37s` on a memory-pressured 16 GB laptop.
4. **Remaining Ruff style items (`132`)**: All non-defect style/modernization or FastAPI `B008` conventions; clean up in a separate formatting-only commit if desired.
5. **Local `veridict-db` restarts with Compose**: Because `docker-compose.yml` now strictly requires `POSTGRES_PASSWORD`, set `POSTGRES_PASSWORD` in your local `.env` before running `docker compose up -d db` again (the already-running `veridict-db` container was not modified).
6. **Live market/FX data & evaluation corpus**: Still fixture/prototype-backed. Do not claim enterprise production readiness solely from passing tests.
