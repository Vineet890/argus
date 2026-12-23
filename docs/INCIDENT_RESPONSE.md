# VERIDICT — Incident Response Runbook

> **Decision-support demonstration — not a trading or investment instruction.**

## 1. Suspected Secret / API Key Exposure
1. Immediately revoke and rotate the affected credential (`GROQ_API_KEY`, `LLM_FALLBACK_API_KEY`, `DATABASE_URL` password, `VERIDICT_SESSION_SECRET`, or signing key).
2. For compromised `veridict_runtime` DB credentials: rotate via `MIGRATION_DATABASE_URL` using `ALTER ROLE veridict_runtime WITH PASSWORD '...'`, update `.env` / secret manager, restart API.
3. For compromised session signing/cookie security: `UPDATE auth_sessions SET revoked = TRUE;` forces immediate global re-authentication.
4. Preserve logs and audit records; run `gitleaks` on repository history.

## 2. Audit Chain Verification Failure
1. Freeze further investigation approvals immediately.
2. Call `verify_against_external_file(...)` or `verify_checkpoint_ed25519(...)` using the latest **off-host** checkpoint and public keyring.
3. Record `first_failing_sequence`, `expected_hash`, and `actual_hash`. Do **not** edit or delete rows in `audit_events`.
4. Escalate for forensic DB snapshot inspection and restore verification from known-good backup.

## 3. Compromised LLM Provider / Prompt-Injection Alert
1. Disable fallback or primary route via env config / circuit breaker.
2. Inspect `model_assessments` for unexpected `fallback_used`, `invalid_citations`, or high `abstain` rates.
3. Remember: LLM cannot approve investigations, modify policies, write DB rows, or calculate money — confirm policy gates held via `audit_events`.

## 4. Database Outage / Unhealthy `/ready`
1. Check `GET /health` (liveness) vs `GET /ready` (DB readiness `503`).
2. Check `docker ps` / `docker stats veridict-db` (verify container not OOM-killed under `896 MiB` limit).
3. Restore service without `docker compose down -v`.
