-- Agent-run tracing: append-only WORM traces + spans (no TTL in v1;
-- retention deferred to a future partition-drop policy).

CREATE TABLE IF NOT EXISTS traces (
    trace_id            UUID PRIMARY KEY,
    investigation_id    TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
    started_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at         TIMESTAMPTZ,
    total_latency_ms    NUMERIC(12, 3),
    status              TEXT NOT NULL CHECK (status IN ('ok', 'error', 'cancelled')),
    total_tokens_in     BIGINT NOT NULL DEFAULT 0,
    total_tokens_out    BIGINT NOT NULL DEFAULT 0,
    total_cost_usd      NUMERIC(12, 6) NOT NULL DEFAULT 0.0,
    error_message       TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS traces_investigation_idx
    ON traces (investigation_id, started_at DESC);

CREATE TABLE IF NOT EXISTS spans (
    span_id             UUID PRIMARY KEY,
    parent_span_id      UUID,
    trace_id            UUID NOT NULL REFERENCES traces(trace_id) ON DELETE CASCADE,
    name                TEXT NOT NULL,
    kind                TEXT NOT NULL CHECK (kind IN ('node', 'gateway')),
    started_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at         TIMESTAMPTZ,
    latency_ms          NUMERIC(12, 3),
    status              TEXT NOT NULL CHECK (status IN ('ok', 'error', 'skipped')),
    error_message       TEXT,
    tokens_in           BIGINT NOT NULL DEFAULT 0,
    tokens_out          BIGINT NOT NULL DEFAULT 0,
    estimated_cost_usd  NUMERIC(12, 6) NOT NULL DEFAULT 0.0,
    provider            TEXT,
    model               TEXT,
    trigger             TEXT,
    attributes          JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS spans_trace_idx
    ON spans (trace_id, started_at);
CREATE INDEX IF NOT EXISTS spans_parent_idx
    ON spans (parent_span_id) WHERE parent_span_id IS NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_traces_immutable') THEN
        CREATE TRIGGER trg_traces_immutable
        BEFORE UPDATE OR DELETE ON traces
        FOR EACH ROW EXECUTE FUNCTION argus_forbid_mutation();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_spans_immutable') THEN
        CREATE TRIGGER trg_spans_immutable
        BEFORE UPDATE OR DELETE ON spans
        FOR EACH ROW EXECUTE FUNCTION argus_forbid_mutation();
    END IF;
END $$;
