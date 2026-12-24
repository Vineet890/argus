-- 0008_notifications.sql — WORM notification events, per-event read state,
-- per-actor dismissal prefs, and per-tenant issuer watchlist.
-- Append-only event log; no row deletion in v1 (retention deferred to
-- partition-drop, mirroring the traces doctrine in docs/TRACING.md).

CREATE TABLE IF NOT EXISTS notification_events (
    event_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       TEXT NOT NULL,
    actor_id        TEXT,
    event_type      TEXT NOT NULL CHECK (event_type IN (
        'filing', 'market_move', 'approval', 'replay',
        'chain_verify', 'job_recovery'
    )),
    severity        TEXT CHECK (severity IN ('info', 'warning', 'error')),
    title           TEXT NOT NULL,
    body            TEXT,
    data            JSONB NOT NULL DEFAULT '{}'::jsonb,
    audit_chain_seq INTEGER,
    dedupe_key      TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_notifications_tenant_cursor
    ON notification_events (tenant_id, created_at, event_id);
CREATE INDEX IF NOT EXISTS idx_notifications_actor
    ON notification_events (actor_id, created_at DESC) WHERE actor_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_notifications_hourly_cap
    ON notification_events (tenant_id, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_notifications_dedupe
    ON notification_events (tenant_id, dedupe_key);

CREATE OR REPLACE FUNCTION argus_forbid_notification_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'notification_events is append-only';
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_notifications_immutable') THEN
        CREATE TRIGGER trg_notifications_immutable
        BEFORE UPDATE OR DELETE ON notification_events
        FOR EACH ROW EXECUTE FUNCTION argus_forbid_notification_mutation();
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS notification_reads (
    actor_id    TEXT NOT NULL,
    event_id    UUID NOT NULL REFERENCES notification_events(event_id),
    read_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (actor_id, event_id)
);
CREATE INDEX IF NOT EXISTS idx_notification_reads_actor ON notification_reads (actor_id);

CREATE TABLE IF NOT EXISTS notification_prefs (
    actor_id      TEXT NOT NULL,
    tenant_id     TEXT NOT NULL,
    dismissed_at  TIMESTAMPTZ,
    PRIMARY KEY (actor_id, tenant_id)
);

CREATE TABLE IF NOT EXISTS notification_watchlist (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     TEXT NOT NULL,
    actor_id      TEXT NOT NULL,
    issuer_ticker TEXT NOT NULL CHECK (issuer_ticker = upper(issuer_ticker)),
    added_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, issuer_ticker)
);
CREATE INDEX IF NOT EXISTS idx_watchlist_actor ON notification_watchlist (actor_id);

-- Least-privilege grants per table.
GRANT SELECT, INSERT ON notification_events TO argus_app;
GRANT SELECT, INSERT ON notification_reads TO argus_app;
GRANT SELECT, INSERT, UPDATE ON notification_prefs TO argus_app;
GRANT SELECT, INSERT, DELETE ON notification_watchlist TO argus_app;
