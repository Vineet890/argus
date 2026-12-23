# VERIDICT — API Security Matrix

All application routes are mounted at both `/` (compatibility) and `/v1/` (versioned).

| Method | Path (also `/v1/...`) | Auth | Min Role | Tenant / Owner | CSRF (Cookie) | Rate Limit | Request / Pagination Bounds |
|---|---|---|---|---|---|---|---|
| `GET` | `/health` | None | Public | N/A | N/A | Exempt | Zero DB / zero ML |
| `GET` | `/ready` | None | Public | N/A | N/A | `60/min` | DB `SELECT 1` only; zero ML |
| `POST` | `/auth/login` | None | Public | N/A | N/A (rotates cookie) | **`10/min`** | `LoginRequest` (`extra="forbid"`, body `<= 64KB`) |
| `POST` | `/auth/logout` | Cookie / Bearer | Any | Session owner | **Required** | `60/min` | Revokes token in Postgres |
| `GET` | `/auth/me` | Required | Any | Self | N/A | `60/min` | Safe actor projection |
| `POST` | `/events` | Required | `ANALYST` | Tenant-scoped | **Required** | `60/min` | `headline <= 500`, `extra="forbid"` |
| `POST` | `/investigations` | Required | `ANALYST` | Tenant-scoped idempotency | **Required** | `60/min` | `positions <= 200`, `extra="forbid"` |
| `POST` | `/investigations/jobs` | Required | `ANALYST` | Tenant-scoped idempotency | **Required** | `60/min` | `202 Accepted`, single-worker bounded queue |
| `GET` | `/investigations/jobs/{job_id}` | Required | `VIEWER` | Tenant + Viewer owner | N/A | `60/min` | `403` cross-tenant/owner |
| `POST` | `/investigations/jobs/{job_id}/cancel` | Required | `ANALYST` | Tenant-scoped | **Required** | `60/min` | Cooperative cancellation flag |
| `GET` | `/investigations` | Required | `VIEWER` | Admin:all / Tenant / Viewer:owner | N/A | `60/min` | `offset <= 10000`, `limit <= 100` |
| `GET` | `/investigations/{id}` | Required | `VIEWER` | Tenant + Viewer owner | N/A | `60/min` | `403` cross-tenant/owner |
| `GET` | `/investigations/{id}/evidence` | Required | `VIEWER` | Tenant + Viewer owner | N/A | `60/min` | Exact cited provenance |
| `POST` | `/investigations/{id}/notes` | Required | `ANALYST` | Tenant-scoped | **Required** | `60/min` | `text <= 2000` |
| `POST` | `/investigations/{id}/approvals` | Required | `APPROVER` | Tenant + SoD (`owner != actor`) | **Required** | `60/min` | `reason` 3..1000, atomic bundle |
| `POST` | `/investigations/{id}/replay` | Required | `ANALYST` | Tenant-scoped | **Required** | `60/min` | `exact` \| `re_evaluate`, atomic bundle |
| `GET` | `/evidence/search` | Required | `VIEWER` | Excludes `fixture`/`test` in SQL | N/A | `60/min` | `query <= 300`, `top_k <= 10` |
| `GET` | `/audit/verify` | Required | `VIEWER` | Aggregate status only | N/A | `60/min` | Streaming 200-row batches |
| `GET` | `/audit/events` | Required | **`ADMIN`** | Global admin | N/A | `60/min` | `offset <= 10000`, `limit <= 200` |
| `GET` | `/policies` | Required | `VIEWER` | Global read | N/A | `60/min` | Immutable versions |
| `POST` | `/policies` | Required | **`ADMIN`** | Global admin | **Required** | `60/min` | Audited immutable version |
| `GET` | `/system/status` | Required | `VIEWER` | Non-secret status | N/A | `60/min` | Zero secrets / zero paths |
| `GET` | `/system/metrics` | Required | **`ADMIN`** | Global admin | N/A | `60/min` | Bounded in-process counters/latencies |
