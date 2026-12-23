# VERIDICT — Production Hardening Report

> **Decision-support demonstration — not a trading or investment instruction.**
> Date: **2026-12-20** (Windows 11, Intel i5-13500H, 16 GB RAM, 512 GB SSD, Python `3.13.7`, Node `v24.14.0`, Docker `29.10.1`, PostgreSQL 17 + `pgvector 1.0.0`).
> **Not an enterprise production-readiness or regulatory-compliance claim.** Changes are left uncommitted in the working tree so you can review and commit them in logical increments.

---

## 1. P0 — Database Security & Resource Controls

| Requirement | Status | Observed Evidence |
|---|---|---|
| 1. Backup & restore verification | **PASS** | `pg_dump -U veridict -d veridict -Fc` created `veridict_pre_hardening.dump` (`476,062` bytes). Restored cleanly via `pg_restore --no-owner` into temp DB `veridict_restore_test`: `docs=3`, `chunks=158`, `migrations=3`. Temp DB dropped cleanly. |
| 2. Restrict port 5432 to loopback | **PASS** | Recreated `veridict-db` via `docker-compose.yml`; `docker ps` reports `127.0.0.1:5432->5432/tcp` (no `0.0.0.0` or `[::]`). |
| 3. Compose CPU/RAM/PID limits & volume safety | **PASS** | Attached existing external volume `veridict_pgdata` (`external: true`, `name: veridict_pgdata` — prevented Compose from creating an empty prefixed volume). `docker compose down -v` was **never** used. |
| 4. Non-superuser runtime login role | **PASS** | Created `veridict_runtime` (`LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS`) with CSPRNG password, granted `veridict_app`, revoked `CREATE ON SCHEMA public`. `.env` updated in place (`DATABASE_URL` = `veridict_runtime`, `MIGRATION_DATABASE_URL` = `veridict` admin; no secrets printed). `packages/db/migrate.py` prefers `MIGRATION_DATABASE_URL`. |
| 5. Verify runtime identity & denied operations | **PASS** | `session_user=('veridict_runtime',)` / `current_user=('veridict_runtime',)` / flags `(False, False, False, False)`. `READ_OK: docs=3 chunks=158`. Denied with `InsufficientPrivilege`: `CREATE ROLE`, `CREATE TABLE`, `ALTER TABLE`, `DELETE`/`UPDATE`/`TRUNCATE` on `audit_events`, and `DELETE` on `investigations`. |
| 6. Verify Docker limits via inspect & stats | **PASS** | `docker inspect`: `Memory=939524096` (`896 MiB`), `NanoCpus=1000000000` (`1.0` CPU), `PidsLimit=64`, `Restart=no`, `Volume=veridict_pgdata:/var/lib/postgresql/data`. `docker stats`: `0.00%` CPU, `61.38MiB / 896MiB` (`6.85%`), `6` PIDs. |

---

## 2. P1 — Persistence & Security Controls

| Requirement | Status | Implementation & Verification |
|---|---|---|
| 7. Durable PostgreSQL sessions | **PASS** | Added `migrations/0004_sessions.sql` (`auth_sessions`, hashed `token_hash` PK only, expiry index, grants to `veridict_app`), `save_session`/`get_session`/`revoke_session`/`prune_expired_sessions` in `packages/db/control_plane.py`, and `session_store` support in `packages/core/auth.py` wired into `services/api/main.py`. Verified plaintext token is never stored, CSRF verification works, revocation works, and sessions survive real `uvicorn` OS process termination & restart. |
| 8. Enforce Argon2id in production | **PASS** | Added & locked `argon2-cffi==25.1.0` (`pyproject.toml` + `uv.lock`). `AuthService(require_argon2=is_prod)` and `assert_argon2_available()` fail startup closed if `argon2-cffi` is unavailable in production. Verified `$argon2id$` hashes stored in Postgres `users` table during real restart E2E and blocked-import failure in unit test. |
| 9. SSRF DNS-rebinding TOCTOU mitigation | **PASS** | Upgraded `packages/core/net_security.py` with `resolve_and_validate_url(...)` and `PinnedIpBackend` (`httpcore._backends.sync.SyncBackend` subclass connecting TCP strictly to the pre-validated IP while preserving original `Host:` header, TLS SNI, and cert verification). Mixed DNS answers containing any private/reserved IP are rejected entirely; redirects re-resolve and re-pin per hop. |
| 10. Independent external signed checkpoint export | **PASS** | Added `packages/core/checkpoint_export.py` exporting HMAC-SHA256 signed checkpoints to an external append-only JSONL file (private signing key read strictly from `VERIDICT_AUDIT_SIGNING_KEY`, never written to DB or export file) with `verify_against_external_file(...)`. Verified tamper and wrong-key detection in unit tests and against live DB chain during restart E2E. DB-stored checkpoints are explicitly **not** described as externally immutable. |

---

## 3. P2 — Automated Security Verification & Real Restart E2E

### CI Security Integration (`.github/workflows/ci.yml`)
Added pinned CI jobs (zero always-running services installed on the laptop):
- `backend-offline`: `uv sync --frozen`, `compileall`, `pytest -m "not integration"`, migration file checks (including `0004_sessions.sql`).
- `security-scans`: `gitleaks/gitleaks-action`, `uvx ruff check`, `uvx bandit -r packages services -ll`, `uvx pip-audit --strict`.
- `frontend-check`: `npm ci`, `npm run build`, `npm audit --audit-level=high`.
- `container-scan`: `docker build -t veridict-api:ci .` + `aquasecurity/trivy-action` (`HIGH,CRITICAL`, `exit-code: "1"`).

**Unavailable local scanners (reported honestly):** `ruff`, `bandit`, `pip-audit`, `safety`, `trivy`, `gitleaks`, `syft`, `grype`, and `semgrep` are not installed locally on this Windows laptop; CI runs them remotely on GitHub Actions. `frontend/` `npm audit` ran locally earlier with **0 vulnerabilities** (`0` info/low/moderate/high/critical).

### Test Suite Results (Exact Post-Hardening Runs)
| Command | Result |
|---|---|
| `uv run pytest -m "not integration" --ignore=tests/unit/test_api.py --ignore=tests/unit/test_production_hardening.py -v` | **55 passed, 14 deselected in 2.90s** |
| `uv run pytest tests/unit/test_api.py -v` *(outside sandbox due to asyncio self-pipe loopback accept)* | **7 passed in 5.54s** |
| `uv run pytest tests/unit/test_production_hardening.py -v` *(outside sandbox due to `TestClient`)* | **5 passed in 3.55s** |
| `uv run pytest -m integration -v` *(live `veridict-db` running under non-superuser `veridict_runtime` + cached HF models)* | **14 passed, 67 deselected in 56.03s** |
| **Total Python test suite** | **81 / 81 passed** |
| Frontend `npm ci && npm run build` *(verified before doc update; no frontend code changed since)* | **PASS (`dist/assets/index-Bu3MKMMW.js`, 72.65 kB gzip)** |

### Real OS Process Termination & Restart E2E (`scratch/real_restart_e2e.py`)
Executed against isolated temp DB `veridict_restart_e2e` (dropped cleanly after; main `veridict` DB verified intact at `docs=3 chunks=158 audit_events=0 migrations=4`):
- Migrations applied via `MIGRATION_DATABASE_URL`: `['0001_init', '0002_control_plane', '0003_least_privilege_roles', '0004_sessions']`
- Subprocess runtime DB identity (no `MIGRATION_DATABASE_URL` passed to app): `('veridict_runtime', 'veridict_runtime')`
- Seeded users verified in Postgres with `$argon2id$` hashes: `analyst1`, `approver1`, `viewer2`
- **Process #1 (`pid=13712`)**: real HTTP login → real investigation (hybrid search + cached offline HF models with `HF_HUB_OFFLINE=1` + real Groq `openai/gpt-oss-20b`, `31.34s` cold, `outcome=NO_ESCALATION`, `loss=40.00`) → human approval by `approver1` (`APPROVED`) → external signed checkpoint exported (`seq=2`, `key_id=ext-restart-k1`).
- **Terminated Process #1** (`proc.terminate()`, `rc=1`).
- **Process #2 (`pid=23504`, brand-new OS PID)**:
  - `GET /auth/me` using **pre-restart session token** → `200 OK` (`SESSION_SURVIVED_REAL_PROCESS_RESTART: OK`)
  - `GET /investigations/{inv_id}` → `200 OK`, `outcome=APPROVED`, approval preserved
  - `POST /investigations/{inv_id}/replay` (`mode="exact"`) → `exact_match=True`
  - `POST /auth/logout` → `GET /auth/me` returned `401` (`REVOKED_SESSIONS_COUNT: 1`)
  - `verify_against_external_file(...)` → `valid=True count=4 cp_verified=True`

---

## 4. Measured Resource Usage (Windows 11, i5-13500H, 16 GB RAM)

| Metric | Observed Value |
|---|---|
| `veridict-db` container (hardened) | `0.00%` CPU, `61.38 MiB / 896 MiB` (`6.85%`), `6` PIDs (hard cap `64`, `1.0` CPU) |
| Total Windows host RAM during E2E | `13.51–13.55 / 15.7 GB` *(note: Windows OS + desktop apps + Docker/WSL2 + browser/IDE)* |
| FastAPI Python process RSS (in-process measurement, prior E2E) | `90.78 MiB` startup → `98.43 MiB` after `/health` → `737.12 MiB` after both ML models loaded |
| Note on `real_restart_e2e.py` PID RSS readout | `4.11 MiB` reflected the Windows `uv`/`.venv` trampoline launcher PID rather than the child Python server process; use the in-process RSS above for accurate app memory budgeting. |

No local LLM, training process, Redis, Kafka, Elasticsearch, Kubernetes, or unnecessary background containers were added.

---

## 5. Residual Risks & Notes Before Any Real Production Deployment

1. **Git commits**: Changes are intentionally left uncommitted in the working tree so you can review and commit in logical increments (`P0 compose/migrations`, `P1 auth/sessions/ssrf/checkpoints`, `P2 tests/ci/docs`).
2. **External checkpoint storage**: Writing JSONL checkpoints to a local directory on the same laptop demonstrates the protocol, not full independence from a compromised host. In production, ship signed checkpoints to a separate host, append-only object store (WORM), or KMS-signed log.
3. **Asymmetric checkpoint signing**: Current export uses HMAC-SHA256 (`VERIDICT_AUDIT_SIGNING_KEY` outside DB). Consider Ed25519 asymmetric keys if third-party verifiers should verify checkpoints without sharing the signing secret.
4. **Fresh-clone `docker-compose.yml`**: `POSTGRES_PASSWORD` defaults to empty `${POSTGRES_PASSWORD:-}` so existing `veridict_pgdata` restarts cleanly without duplicating secrets; fresh empty-volume installs require `POSTGRES_PASSWORD` to be set in `.env` (documented in `.env.example`).
5. **Local CI-equivalent scanners**: `ruff`, `bandit`, `pip-audit`, `gitleaks`, and `trivy` have not yet been executed locally; trigger `.github/workflows/ci.yml` on GitHub Actions to obtain scan results.
6. **Live market/FX data & evaluation calibration**: Still fixture/prototype-backed as documented in `README.md` and `docs/FINAL_VERIFICATION_REPORT.md`.
7. **Session cleanup**: `PostgresControlPlaneStore.prune_expired_sessions()` exists; schedule periodic cleanup during maintenance without adding an always-on worker.
8. **Within-tenant `VIEWER` scope**: Viewers can read all investigations inside their own tenant (shared risk desk model); tighten per-owner if private books are required.
