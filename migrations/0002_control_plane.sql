-- Additive control-plane migration (preserves existing documents and chunks tables).

CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('viewer', 'analyst', 'approver', 'admin')),
    tenant_id     TEXT NOT NULL DEFAULT 'default',
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS market_events (
    event_id                TEXT PRIMARY KEY,
    source_id               TEXT NOT NULL,
    idempotency_key         TEXT NOT NULL UNIQUE,
    headline                TEXT NOT NULL,
    asset_class             TEXT NOT NULL,
    sentiment_score         DOUBLE PRECISION NOT NULL CHECK (sentiment_score >= -1.0 AND sentiment_score <= 1.0),
    source_type             TEXT NOT NULL,
    source_url              TEXT,
    event_time              TIMESTAMPTZ NOT NULL,
    observed_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    raw_content_hash        TEXT NOT NULL,
    normalized_content_hash TEXT NOT NULL,
    is_fixture              BOOLEAN NOT NULL DEFAULT FALSE,
    data_origin             TEXT NOT NULL DEFAULT 'manual',
    raw_payload             JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS entity_mappings (
    mapping_id   TEXT PRIMARY KEY,
    alias        TEXT NOT NULL,
    ticker       TEXT NOT NULL,
    company_name TEXT NOT NULL,
    cik          TEXT,
    source       TEXT NOT NULL,
    version      TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('RESOLVED', 'AMBIGUOUS', 'UNRESOLVED')),
    reviewer     TEXT,
    valid_from   TIMESTAMPTZ NOT NULL DEFAULT now(),
    valid_to     TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS portfolio_snapshots (
    snapshot_id    TEXT PRIMARY KEY,
    portfolio_name TEXT NOT NULL,
    base_currency  TEXT NOT NULL,
    as_of          TIMESTAMPTZ NOT NULL,
    source         TEXT NOT NULL,
    content_hash   TEXT NOT NULL,
    is_fixture     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS portfolio_positions (
    id              BIGSERIAL PRIMARY KEY,
    snapshot_id     TEXT NOT NULL REFERENCES portfolio_snapshots(snapshot_id) ON DELETE RESTRICT,
    position_id     TEXT NOT NULL,
    ticker          TEXT NOT NULL,
    quantity        NUMERIC(20, 6) NOT NULL,
    unit_price      NUMERIC(20, 6),
    currency        TEXT NOT NULL,
    instrument_type TEXT NOT NULL DEFAULT 'equity'
);

CREATE TABLE IF NOT EXISTS price_snapshots (
    snapshot_id       TEXT PRIMARY KEY,
    ticker            TEXT NOT NULL,
    price             NUMERIC(20, 6) NOT NULL CHECK (price > 0),
    currency          TEXT NOT NULL,
    provider          TEXT NOT NULL,
    quote_time        TIMESTAMPTZ NOT NULL,
    observed_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    adjustment_status TEXT NOT NULL DEFAULT 'unadjusted',
    data_quality      TEXT NOT NULL,
    is_fixture        BOOLEAN NOT NULL DEFAULT FALSE,
    is_delayed        BOOLEAN NOT NULL DEFAULT FALSE,
    raw_response_hash TEXT
);
CREATE INDEX IF NOT EXISTS price_snapshots_lookup_idx
    ON price_snapshots (ticker, quote_time DESC);

CREATE TABLE IF NOT EXISTS fx_snapshots (
    snapshot_id       TEXT PRIMARY KEY,
    base_currency     TEXT NOT NULL,
    quote_currency    TEXT NOT NULL,
    rate              NUMERIC(20, 8) NOT NULL CHECK (rate > 0),
    provider          TEXT NOT NULL,
    quote_time        TIMESTAMPTZ NOT NULL,
    observed_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    data_quality      TEXT NOT NULL,
    is_fixture        BOOLEAN NOT NULL DEFAULT FALSE,
    raw_response_hash TEXT
);
CREATE INDEX IF NOT EXISTS fx_snapshots_lookup_idx
    ON fx_snapshots (base_currency, quote_currency, quote_time DESC);

CREATE TABLE IF NOT EXISTS policy_versions (
    version      TEXT PRIMARY KEY,
    config_json  JSONB NOT NULL,
    content_hash TEXT NOT NULL,
    author       TEXT NOT NULL,
    effective_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS investigations (
    investigation_id TEXT PRIMARY KEY,
    event_id         TEXT NOT NULL REFERENCES market_events(event_id),
    idempotency_key  TEXT NOT NULL UNIQUE,
    owner_id         TEXT NOT NULL,
    tenant_id        TEXT NOT NULL DEFAULT 'default',
    status           TEXT NOT NULL,
    outcome          TEXT NOT NULL,
    graph_version    TEXT NOT NULL,
    schema_version   TEXT NOT NULL DEFAULT '1.0',
    policy_version   TEXT NOT NULL,
    state_json       JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS investigations_tenant_created_idx
    ON investigations (tenant_id, created_at DESC);

CREATE TABLE IF NOT EXISTS evidence_sets (
    id               BIGSERIAL PRIMARY KEY,
    investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id),
    items_json       JSONB NOT NULL,
    retrieval_config JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS model_assessments (
    id               BIGSERIAL PRIMARY KEY,
    investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id),
    provider         TEXT NOT NULL,
    model_id         TEXT NOT NULL,
    prompt_version   TEXT NOT NULL,
    schema_version   TEXT NOT NULL,
    request_hash     TEXT,
    response_hash    TEXT,
    output_json      JSONB NOT NULL,
    cassette_key     TEXT,
    fallback_used    BOOLEAN NOT NULL DEFAULT FALSE,
    fallback_reason  TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS calculation_runs (
    calculation_id        TEXT PRIMARY KEY,
    investigation_id      TEXT NOT NULL REFERENCES investigations(investigation_id),
    formula_version       TEXT NOT NULL,
    rounding_mode         TEXT NOT NULL,
    portfolio_snapshot_id TEXT,
    result_json           JSONB NOT NULL,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS approval_actions (
    action_id         TEXT PRIMARY KEY,
    investigation_id  TEXT NOT NULL REFERENCES investigations(investigation_id),
    actor_id          TEXT NOT NULL,
    actor_role        TEXT NOT NULL,
    decision          TEXT NOT NULL CHECK (decision IN ('approve', 'reject', 'request_more_evidence')),
    reason            TEXT NOT NULL,
    prior_outcome     TEXT NOT NULL,
    resulting_outcome TEXT NOT NULL,
    idempotency_key   TEXT NOT NULL UNIQUE,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS replay_runs (
    replay_id                 TEXT PRIMARY KEY,
    original_investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id),
    mode                      TEXT NOT NULL CHECK (mode IN ('exact', 're_evaluate')),
    exact_match               BOOLEAN NOT NULL,
    versions_json             JSONB NOT NULL,
    comparison_json           JSONB NOT NULL,
    created_at                TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS workflow_checkpoints (
    thread_id     TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    parent_id     TEXT,
    graph_version TEXT NOT NULL,
    state_hash    TEXT NOT NULL,
    payload_json  JSONB NOT NULL,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
);

CREATE TABLE IF NOT EXISTS audit_chain_head (
    id            INTEGER PRIMARY KEY CHECK (id = 1),
    last_sequence BIGINT NOT NULL,
    last_hash     TEXT NOT NULL,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO audit_chain_head (id, last_sequence, last_hash)
VALUES (1, -1, repeat('0', 64))
ON CONFLICT (id) DO NOTHING;

CREATE TABLE IF NOT EXISTS audit_events (
    sequence_number  BIGINT PRIMARY KEY,
    event_id         UUID NOT NULL UNIQUE,
    occurred_at      TIMESTAMPTZ NOT NULL,
    actor_type       TEXT NOT NULL,
    actor_id         TEXT NOT NULL,
    investigation_id TEXT,
    correlation_id   TEXT,
    event_type       TEXT NOT NULL,
    schema_version   TEXT NOT NULL,
    payload_json     JSONB NOT NULL,
    payload_hash     TEXT NOT NULL,
    previous_hash    TEXT NOT NULL,
    event_hash       TEXT NOT NULL,
    key_id           TEXT,
    signature        TEXT
);

CREATE TABLE IF NOT EXISTS audit_checkpoints (
    checkpoint_id   TEXT PRIMARY KEY,
    sequence_number BIGINT NOT NULL,
    event_hash      TEXT NOT NULL,
    key_id          TEXT NOT NULL,
    signature       TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Defense-in-depth immutability trigger on append-only tables.
CREATE OR REPLACE FUNCTION argus_forbid_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'ARGUS table % is append-only; % is forbidden', TG_TABLE_NAME, TG_OP;
END;
$$ LANGUAGE plpgsql;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_audit_events_immutable') THEN
        CREATE TRIGGER trg_audit_events_immutable
        BEFORE UPDATE OR DELETE ON audit_events
        FOR EACH ROW EXECUTE FUNCTION argus_forbid_mutation();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_approval_actions_immutable') THEN
        CREATE TRIGGER trg_approval_actions_immutable
        BEFORE UPDATE OR DELETE ON approval_actions
        FOR EACH ROW EXECUTE FUNCTION argus_forbid_mutation();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_policy_versions_immutable') THEN
        CREATE TRIGGER trg_policy_versions_immutable
        BEFORE UPDATE OR DELETE ON policy_versions
        FOR EACH ROW EXECUTE FUNCTION argus_forbid_mutation();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_calculation_runs_immutable') THEN
        CREATE TRIGGER trg_calculation_runs_immutable
        BEFORE UPDATE OR DELETE ON calculation_runs
        FOR EACH ROW EXECUTE FUNCTION argus_forbid_mutation();
    END IF;
END $$;
