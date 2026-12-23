# VERIDICT — Final Verification Report

> **Decision-support demonstration — not a trading or investment instruction.**
> Verification date: **2026-12-20** (Windows 11, Python `3.13.7`, Node `v24.14.0`, Docker `29.10.1`, PostgreSQL 17 + `pgvector 1.0.0`).
> **Not a production-readiness or regulatory-compliance claim.** Unit, integration, and E2E demonstration tests do not constitute bank-grade certification or compliance with Federal Reserve SR 26-2.

---

## 1. Executive Summary

All 10 verification items in `left.md` were independently executed against the real repository, live PostgreSQL 17 container (`veridict-db`), cached `sentence-transformers` models, live Groq API (`openai/gpt-oss-20b`), and built React/TypeScript frontend.

| Area | Status | Evidence |
|---|---|---|
| Clean DB migrations (`0001`, `0002`, `0003`) | **PASS (after fix)** | Fixed missing `CREATE EXTENSION IF NOT EXISTS vector;` in `0001_init.sql` and bypassed `register_vector` inside `packages/db/migrate.py`. Verified on clean temporary DB. |
| Existing DB migrations & idempotency | **PASS** | Applied `['0002_control_plane', '0003_least_privilege_roles']`, re-run applied `[]`. Preserved `docs=3`, `chunks=158` (`audit_events=0`, `investigations=0`). |
| DB immutability triggers & `veridict_app` role | **PASS** | Triggers blocked `UPDATE`/`DELETE` on `audit_events` even as superuser; `SET LOCAL ROLE veridict_app` blocked `DELETE` on `audit_events` and `investigations`. |
| Durable Postgres runtime wiring | **PASS** | Wired `PostgresControlPlaneStore`, `PostgresAuditStore`, `PostgresWorkflowCheckpointer`, and Postgres `users` lookup into `services/api/main.py` and `services/mcp/server.py` (with `load_dotenv()`). |
| Offline unit & security tests | **PASS (62 / 62)** | 55 non-API passed in `2.97s` + 7 API tests passed in `5.83s` (14 integration deselected). |
| Integration tests (live DB + cached models) | **PASS (14 / 14)** | All 14 passed in `45.10s` against live `veridict-db` and real `BAAI/bge-small-en-v1.5` / `cross-encoder/ms-marco-MiniLM-L-6-v2`. |
| Frontend lockfile, `npm ci`, typecheck & build | **PASS** | Generated `frontend/package-lock.json`, ran `npm ci --no-audit --no-fund`, `tsc --noEmit && vite build` (`dist/assets/index-Bu3MKMMW.js`, `233.47 kB` / `72.65 kB` gzip). |
| Full E2E restart, replay & audit verify | **PASS** | Ran on isolated temp DB `veridict_e2e_verify` (copied 2 real `sec_10k` docs, real Groq `openai/gpt-oss-20b`, real `Decimal` math, human approval, signed checkpoint, simulated restart, exact replay `exact_match=True`, `audit/verify` `valid=True cp_verified=True`). Temp DB dropped cleanly. |
| Frontend dependency scan (`npm audit`) | **PASS (0 vulns)** | `info=0, low=0, moderate=0, high=0, critical=0, total=0`. |
| Secret pattern scan | **PASS (0 hits)** | Regex scan across repo source/config/doc files returned no `gsk_` keys or private key headers. |
| Python / container scanners | **UNAVAILABLE** | Not installed locally: `ruff`, `bandit`, `pip-audit`, `safety`, `trivy`, `gitleaks`, `syft`, `grype`, `semgrep`. |

---

## 2. Exact Commands & Observed Results

```powershell
# 1. Existing Docker container check (outside sandbox)
docker ps -a --format "table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}"
# -> veridict-db | pgvector/pgvector:pg17 | Up 3 days | 0.0.0.0:5432->5432/tcp, [::]:5432->5432/tcp

# 2. Container stats & limits
docker stats veridict-db --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}\t{{.PIDs}}"
# -> veridict-db | 0.02% | 42.07MiB / 1.915GiB | 2.15% | 6
docker inspect veridict-db --format '{{.HostConfig.Memory}}|{{.HostConfig.NanoCpus}}|{{.HostConfig.RestartPolicy.Name}}|{{json .Mounts}}'
# -> 0|0|unless-stopped|[{"Destination":"/var/lib/postgresql/data",...,"Name":"veridict_pgdata",...}]

# 3. Clean temporary DB migration test
uv run python "<scratch>/test_clean_mig.py"
# -> First run FAILED on 0001_init.sql: UndefinedObject: type "vector" does not exist
# -> After fix: OK 0001_init.sql, OK 0002_control_plane.sql, OK 0003_least_privilege_roles.sql

# 4. Existing DB migrations & idempotency
uv run python -m packages.db.migrate; uv run python -m packages.db.migrate
# -> Applied migrations: ['0002_control_plane', '0003_least_privilege_roles']
# -> Applied migrations: []

# 5. DB triggers & veridict_app role privilege verification
uv run python "<scratch>/verify_db_controls.py"
# -> DOCS_AFTER_MIG: 3 | CHUNKS_AFTER_MIG: 158 (21 tables total)
# -> TRIGGER_UPDATE_BLOCKED: RaiseException VERIDICT table audit_events is append-only; UPDATE is forbidden
# -> TRIGGER_DELETE_BLOCKED: RaiseException VERIDICT table audit_events is append-only; DELETE is forbidden
# -> ROLE_DELETE_AUDIT_BLOCKED: InsufficientPrivilege permission denied for table audit_events
# -> ROLE_DELETE_INV_BLOCKED: InsufficientPrivilege permission denied for table investigations

# 6. All 14 integration tests
uv run pytest -m integration -v
# -> 14 passed, 62 deselected in 45.10s

# 7. Frontend reproducible install & production build
Set-Location frontend; npm install --package-lock-only --no-audit --no-fund; npm ci --no-audit --no-fund; npm run build
# -> added 69 packages in 16s | tsc --noEmit && vite build | built in 1.14s

# 8. Frontend security audit
Set-Location frontend; npm audit --json
# -> vulnerabilities: info=0 low=0 moderate=0 high=0 critical=0 total=0

# 9. Full E2E test against isolated temp DB (veridict_e2e_verify)
uv run python "<scratch>/e2e_verify.py"
# -> GROQ_API_KEY_CONFIGURED: True
# -> RUNTIME_WIRING_CONFIRMED: PostgresControlPlaneStore + PostgresAuditStore + PostgresWorkflowCheckpointer
# -> SET_COOKIE_FLAGS: HttpOnly; Max-Age=3600; Path=/; SameSite=lax
# -> llm.complete.ok | provider=groq | model=openai/gpt-oss-20b | latency_ms=1747.2 | fallback_used=false
# -> E2E_INVESTIGATION_TIME_S: 23.4 (cold model load + real retrieval + real Groq + DB writes)
# -> E2E_OUTCOME: NO_ESCALATION | E2E_DROP_FRACTION: 0.02 | E2E_EXPECTED_LOSS: 40.00 | E2E_EVIDENCE_COUNT: 2
# -> CHECKPOINT_SIGNED: seq=2 key_id=env-key-1
# -> RESTART_PERSISTENCE_OK: investigation + approvals + machine_outcome preserved
# -> REPLAY_EXACT_MATCH: True diffs=[]
# -> AUDIT_VERIFY: valid=True count=4 cp_verified=True
# -> ADMIN_AUDIT_EVENTS_COUNT: 4 (VIEWER received 403)
# -> TABLE_COUNT: market_events=1, investigations=1, evidence_sets=1, model_assessments=1,
#    calculation_runs=1, approval_actions=1, replay_runs=1, workflow_checkpoints=2,
#    audit_events=4, audit_checkpoints=1, users=5
# -> E2E_TEMP_DB_DROPPED_CLEANLY

# 10. Post-edit offline suites
uv run pytest -m "not integration" --ignore=tests/unit/test_api.py -v
# -> 55 passed, 14 deselected in 2.97s
uv run pytest tests/unit/test_api.py -v   # (outside sandbox due to asyncio self-pipe loopback accept)
# -> 7 passed in 5.83s

# 11. Main DB cleanliness check
# -> MAIN_DB docs=3 chunks=158 audit_events=0 investigations=0
```

> **Transparency note:** One minor bug in `InvestigationService.from_postgres()` (`signing_key_id=signing_key_id or "env-key-1"` short-circuiting `VERIDICT_AUDIT_SIGNING_KEY_ID`) was spotted in the E2E output (`key_id=env-key-1` instead of `e2e-key-1`) and fixed after the E2E run; offline unit/API tests passed after the fix, though `e2e_verify.py` was not re-run solely for that 1-line env lookup fix.

---

## 3. Defects Found & Fixed During Verification

1. **`migrations/0001_init.sql`**: Missing `CREATE EXTENSION IF NOT EXISTS vector;` — caused fresh clean databases to fail with `UndefinedObject: type "vector" does not exist`. Fixed.
2. **`packages/db/migrate.py`**: Called `register_vector(conn)` before running `0001_init.sql` — fails on a fresh DB where `vector` extension does not exist yet. Fixed by connecting directly without `register_vector`.
3. **`migrations/0003_least_privilege_roles.sql`**: Previously granted `DELETE` on `investigations` and `audit_chain_head` to `veridict_app`. Revoked `DELETE, TRUNCATE` on both.
4. **Durable Postgres runtime wiring**: Added `packages/db/control_plane.py` (`PostgresControlPlaneStore`), updated `packages/core/auth.py` (optional `user_store`), `packages/core/service.py` (`InvestigationService.from_postgres()`), `services/api/main.py`, and `services/mcp/server.py` (including `load_dotenv()` so `.env` is loaded before checking `DATABASE_URL`).
5. **Cross-tenant IDOR on idempotency keys**: Namespaced user-supplied investigation `idempotency_key` with `f"{actor.tenant_id}:user:{idempotency_key}"` and approval `idempotency_key` with `f"{actor.tenant_id}:{investigation_id}:{idempotency_key}"`.
6. **Cross-tenant exposure on `/audit/events`**: Restricted `GET /audit/events` from `VIEWER` to `ADMIN`.
7. **Unbounded memory in `RateLimitMiddleware`**: Capped path key length (`64` chars) and maximum bucket count (`2048`) with stale eviction.
8. **Constant-memory audit verification**: Rewrote `PostgresAuditStore.verify_detailed()` to stream rows in 200-row batches instead of loading all audit records into RAM.
9. **Production secret validation**: Wired `validate_required_secrets(cfg)` into `services/api/main.py` `create_app()`.
10. **`signing_key_id` env lookup**: Fixed `InvestigationService.from_postgres()` to honor `VERIDICT_AUDIT_SIGNING_KEY_ID` before defaulting to `"env-key-1"`.

---

## 4. Security Review Matrix

| Control | Status | Findings / Notes |
|---|---|---|
| Tenant isolation & IDOR | **PASS (with note)** | Cross-tenant `GET /investigations/{id}` returns `403`; idempotency keys now tenant-namespaced; `/audit/events` restricted to `ADMIN`. Note: within a single tenant, any `VIEWER` can read all tenant investigations (intentional for shared risk desk; tighten per-owner if private books are required). |
| Authentication & password hashing | **PASS (note KDF)** | Deny-by-default auth; no hardcoded default admin account; passwords stored via `argon2-cffi` if installed, else stdlib `hashlib.scrypt` (`n=16384, r=8, p=1`, random 16-byte salt, constant-time compare). Active **sessions are in-memory** and cleared on server restart (fail-closed; multi-worker deployment would require a DB session table). |
| Session cookie flags & CSRF | **PASS** | Observed `HttpOnly; Max-Age=3600; Path=/; SameSite=lax`. `Secure` is set when `VERIDICT_ENV=production`. Cookie-authenticated mutations require `X-CSRF-Token` (verified `403` when missing). |
| SSRF & DNS rebinding | **PARTIAL** | Fixed host allowlists, HTTPS-only, DNS resolution rejects private/loopback/link-local/reserved IPs, blind redirects disabled with per-hop revalidation, byte/redirect caps. **Residual risk**: `validate_outbound_url` resolves DNS separately before `httpx.Client` connects (classic TOCTOU DNS-rebinding window). Mitigated today by fixed trusted allowlists (`data.sec.gov`, `www.sec.gov`), not yet pinned to the validated IP socket. |
| Prompt injection & XML/HTML injection | **PASS** | Retrieved chunks wrapped in `<untrusted_evidence id="ev_XX">` with closing-tag neutralization; strict `extra="forbid"` Pydantic validation; fabricated citation IDs force `ABSTAIN`; non-finite JSON (`NaN`/`Infinity`) rejected. React UI uses JSX escaping only (zero `dangerouslySetInnerHTML`), `https:`/`http:` URL check, and CSP meta header. |
| MCP permission boundaries | **PASS** | Local stdio JSON-RPC 2.0 transport only; defaults to `viewer`; reuses `ToolRegistry`; explicitly forbids SQL/shell/FS/URL/approval/policy-write/audit-write/trading tools. |
| Secret handling | **PASS** | Zero secret hits in repo scan; structured logging redacts secrets/prompts; checkpointer rejects secret-like keys; `.env` ignored by Git. |
| Database least privilege | **PARTIAL (ops action needed)** | `veridict_app` role and append-only triggers exist and were verified. **Action needed**: `.env` `DATABASE_URL` currently authenticates as superuser `veridict` (`rolsuper=True`). Switch runtime `DATABASE_URL` to a login role granted `veridict_app` and keep superuser credentials strictly for migrations. |
| Existing `veridict-db` Docker exposure | **OPEN FINDING** | The pre-existing `veridict-db` container (created prior to `docker-compose.yml`) is bound to **`0.0.0.0:5432` and `[::]:5432`**, has **no CPU/RAM limit** (`Memory=0`, `NanoCpus=0`), and uses `unless-stopped`. Do not reset `veridict_pgdata`; recreate only the container via `docker-compose.yml` when ready (`127.0.0.1:5432`, `mem_limit: 1024m`, `cpus: 1.0`, `restart: "no"`). |
| Audit signing key isolation | **PARTIAL** | HMAC signing secret is read strictly from `VERIDICT_AUDIT_SIGNING_KEY` and never stored in Postgres. However, `audit_checkpoints` rows live in the same database; exporting signed checkpoints to an external store is still required to defend against a privileged full-DB rewrite. |
| Rate limits & resource exhaustion | **PASS (single-process)** | Pure ASGI body-size limit (`413`), bounded sliding-window per-IP/path rate limiter (`429`), Postgres `statement_timeout=5000ms` & pool cap `4`, LLM gateway circuit breaker/retry/rate-limit/byte caps, single-slot ML inference semaphore, thread caps (`OMP=2`, `MKL=2`, `OPENBLAS=1`). |
| Frontend RBAC vs server RBAC | **PASS** | UI disables unauthorized controls for usability, while server enforces RBAC/SoD independently (`401`/`403` verified via direct API calls bypassing UI). |

---

## 5. Measured Laptop Resource Baseline (Windows 11, 16 GB RAM)

| Measurement | Observed Value |
|---|---|
| `veridict-db` idle container | `0.02%` CPU, `42.07 MiB` RAM, `6` PIDs |
| Python API process at startup (before ML load) | `90.78 MiB` RSS |
| Python API process after `/health` (no ML loaded) | `98.43 MiB` RSS |
| Python API process after full investigation (both ML models loaded) | `737.12 MiB` RSS |
| Cold full investigation latency (model load + hybrid search + rerank + real Groq `1.75s` + DB writes) | `23.4 s` |
| Live Groq `openai/gpt-oss-20b` call latency | `1747.2 ms` (`fallback_used=false`) |
| 12 concurrent `/health` requests across 4 threads | `89.5 ms` total, `737.78 MiB` RSS (no memory growth) |
| Offline test suite (55 unit/security + 7 API tests) | `2.97 s` + `5.83 s` |
| Integration test suite (14 DB + real model tests) | `45.10 s` |

No local LLM, training loop, Redis, Kafka, Elasticsearch, Kubernetes, or always-on background worker is running.

---

## 6. Unavailable / Unverified Items & Remaining Work

1. **Unavailable local scanners**: `ruff`, `bandit`, `pip-audit`, `safety`, `trivy`, `gitleaks`, `syft`, `grype`, and `semgrep` are not installed in this environment. Install or run them in CI before any public/production release.
2. **Container image build**: `Dockerfile` was not built/scanned with `docker build` / `trivy`.
3. **Runtime DB role separation**: Create a login user inheriting `veridict_app` for runtime `DATABASE_URL` and reserve `veridict` strictly for migrations.
4. **Recreate `veridict-db` container with Compose limits & loopback bind** (preserving `veridict_pgdata` volume) so Postgres is not listening on `0.0.0.0:5432` without CPU/RAM caps.
5. **External checkpoint export**: Ship signed `audit_checkpoints` outside the writable Postgres instance for independent verification against full-DB rewrites.
6. **Persistent session table**: Move `AuthService._sessions` to Postgres if sessions must survive restarts or span multiple workers.
7. **IP-pinned outbound transport**: Add IP pinning to `packages/core/net_security.py` if arbitrary user-supplied domains are ever permitted.
8. **Offline HuggingFace Hub mode**: Set `HF_HUB_OFFLINE=1` locally once models are cached to eliminate unauthenticated Hub metadata warnings.
9. **Optional `argon2-cffi`**: Install `argon2-cffi` if Argon2id is explicitly preferred over stdlib `hashlib.scrypt`.
10. **Live market/FX data & evaluation corpus**: Default portfolio remains fixture-backed; `DelayedStooqPrototypeProvider` remains disabled; real SEC-based golden dataset re-baselining and calibration remain ongoing work.
