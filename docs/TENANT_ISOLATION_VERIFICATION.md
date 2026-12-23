# VERIDICT — Tenant Isolation Verification

## Defense-in-Depth Model
1. **Application layer (primary, verified)**:
   - `require_tenant_access()` enforces `ADMIN` (global), `ANALYST`/`APPROVER` (tenant-scoped), and `VIEWER` (tenant + `owner_id`-scoped).
   - Client-supplied `idempotency_key` values are always prefixed with `actor.tenant_id` (investigations, approvals, jobs).
   - Cache key helper `scoped_cache_key(tenant_id, namespace, key)` prevents cross-tenant collisions.
   - `GET /audit/events` and `GET /system/metrics` are restricted to `ADMIN`.
2. **Quota isolation (`packages/core/tenancy.py`)**: `TenantQuotaManager` isolates RPM, daily investigation counts, max portfolio positions, and concurrent job slots per tenant (one tenant exhausting its quota does not affect others).
3. **Database layer (`packages/core/tenancy.py`, `migrations/0001`–`0006`)**:
   - `set_tenant_context(conn, tenant_id)` sets transaction-local `app.tenant_id` (`is_local=true`) so pooled connections never leak tenant context across requests.
   - Non-superuser `veridict_runtime` role verified unable to alter schemas, create roles, or delete audit/investigation/job records.
   - Note: PostgreSQL Row-Level Security (RLS) policies are **not** yet enabled on tables by default so global `ADMIN` chain verification remains simple; enable RLS with `set_tenant_context` if strict DB-enforced multi-tenant isolation is required for SaaS deployment.
4. **Verified test coverage**: `test_idor_across_all_sensitive_routes_and_rate_limit_exhaustion`, `test_cookie_logout_requires_csrf_and_viewer_owner_scoping`, `test_tenant_quotas_and_scoped_cache_keys`.
