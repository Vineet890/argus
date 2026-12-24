# Notifications ADR (0008/0009)

## Storage
- `notification_events`: append-only WORM log (immutability trigger; no `expires_at`, no row deletion — retention deferred to partition-drop per TRACING.md doctrine). `dedupe_key` + partial `UNIQUE(tenant_id, dedupe_key)` gives durable `INSERT … ON CONFLICT DO NOTHING` dedupe — no Redis/in-memory state.
- `notification_reads(actor_id, event_id, read_at)` per-event read state; `notification_prefs(actor_id, tenant_id, dismissed_at)` for clear/dismiss. Unread = visible ∧ not-read ∧ created_at > dismissed_at.
- `notification_watchlist(tenant_id, issuer_ticker CHECK upper, actor_id)` — viewer read-only; analyst/approver manage own rows; admin any-in-tenant.
- `audit_chain_seq` is a plain integer provenance pointer (no FK to mutable head; chain verified by hash).

## Visibility (single source `_VIS` in packages/db/notifications.py)
- Issuer-level (`filing`, `market_move`) and system (`chain_verify`, `job_recovery`): tenant-wide, all roles.
- Record-level (`approval`, `replay`): join `investigations` — owner match or admin.
- One predicate literal embedded verbatim in all four queries; `test_visibility_predicate_single_source` drift-guards it.

## Transport
- `GET /events/stream`: cookie-only SSE (never token-in-URL), composite `(created_at, event_id)` cursor via `Last-Event-ID`/`since`, heartbeat, client backoff, 30s polling fallback. Fail-open: delivery failure never affects investigations.
- REST: `GET /events`, `GET /events/unread-count`, `POST /events/{id}/read`, `POST /events/read-all`, `DELETE /events/read-state`, watchlist CRUD, `GET /filings/{ticker}` (real cached EDGAR docs with archive URLs).

## Triggers (real events only)
- Filing: `ingest_text` on new `sec_10k` doc → per-tenant digest `filing:<issuer>:<sha256(sorted accessions)>`.
- Market move: `check_watched_market_moves()` — first caller of `emit_market_move`; gated by `VERIDICT_MARKET_ADAPTER_ENABLED` (default false; Stooq delayed prototype only). 30-min per-issuer cooldown via durable last-event query; band dedupe `market:<issuer>:<day>:<2%-band>`.
- Internal: approval/replay/chain_verify in `service.py`, job_recovery in `jobs.py` — all fail-open.
- Hourly cap 100/tenant; cap-warning deduped `cap-<tenant>-<hour>` carries `dropped_count`.

## Redaction & invariants
Write-time sanitization via tracing `_sanitize_value` before INSERT; stored `data` never contains secrets. Notifications never widen RBAC; eval report/gate untouched; offline suite DB-independent.

## Defects caught by integration tests (standing rule: migration features ship DB-backed tests pre-commit)
1. `event_id UUID PRIMARY KEY` lacked `DEFAULT gen_random_uuid()` → NotNullViolation on every emit. Fixed in 0008 + 0009 ALTER for migrated DBs.
2. Fake-store tests cannot see schema defects — integration suite is the only layer that can.
