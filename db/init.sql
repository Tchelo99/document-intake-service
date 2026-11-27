-- Schema for the document intake service (PRD §4.10.10).
-- Runs once, on the first start of an empty database volume.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE eval_runs (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_name             TEXT NOT NULL,
    started_at           TIMESTAMPTZ NOT NULL,
    finished_at          TIMESTAMPTZ,
    mode                 TEXT NOT NULL CHECK (mode IN ('live', 'replay')),
    model                TEXT NOT NULL,
    prompt_version       TEXT NOT NULL,
    git_sha              TEXT NOT NULL,
    dataset_name         TEXT NOT NULL,
    field_accuracy       JSONB NOT NULL DEFAULT '{}'::jsonb,
    exact_match_rate     NUMERIC(5,4),
    false_accepts        INTEGER NOT NULL DEFAULT 0,
    false_rejects        INTEGER NOT NULL DEFAULT 0,
    cause_matches        INTEGER NOT NULL DEFAULT 0,
    cause_total          INTEGER NOT NULL DEFAULT 0,
    cost_total_usd       NUMERIC(12,6) NOT NULL DEFAULT 0,
    cost_mean_usd        NUMERIC(12,6) NOT NULL DEFAULT 0,
    latency_p50_ms       INTEGER,
    latency_max_ms       INTEGER,
    schema_failures      INTEGER NOT NULL DEFAULT 0,
    repair_retries       INTEGER NOT NULL DEFAULT 0,
    extraction_failures  INTEGER NOT NULL DEFAULT 0,
    langfuse_status      TEXT NOT NULL CHECK (langfuse_status IN ('recorded', 'unreachable')),
    langfuse_run_url     TEXT
);
CREATE INDEX eval_runs_started_idx ON eval_runs (started_at DESC);

CREATE TABLE invoices (
    id                       UUID PRIMARY KEY,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    source                   TEXT NOT NULL CHECK (source IN ('api', 'ui', 'eval')),
    source_name              TEXT,
    eval_run_id              UUID REFERENCES eval_runs (id) ON DELETE SET NULL,
    raw_text                 TEXT NOT NULL,
    text_sha256              CHAR(64) NOT NULL,
    status                   TEXT NOT NULL CHECK (status IN ('accepted', 'rejected', 'failed')),
    supplier_name            TEXT,
    invoice_number           TEXT,
    invoice_date             DATE,
    invoice_date_raw         TEXT,
    currency                 CHAR(3),
    currency_raw             TEXT,
    total                    NUMERIC(18,2),
    tax_amount               NUMERIC(18,2),
    rejection_reasons        JSONB NOT NULL DEFAULT '[]'::jsonb,
    warnings                 JSONB NOT NULL DEFAULT '[]'::jsonb,
    checks                   JSONB NOT NULL DEFAULT '[]'::jsonb,
    raw_llm_outputs          JSONB NOT NULL DEFAULT '[]'::jsonb,
    error_code               TEXT,
    extraction_error         TEXT,
    prompt_version           TEXT NOT NULL,
    model                    TEXT NOT NULL,
    model_returned           TEXT,
    attempts                 SMALLINT NOT NULL DEFAULT 0,
    input_cache_hit_tokens   INTEGER NOT NULL DEFAULT 0,
    input_cache_miss_tokens  INTEGER NOT NULL DEFAULT 0,
    output_tokens            INTEGER NOT NULL DEFAULT 0,
    cost_usd                 NUMERIC(12,6) NOT NULL DEFAULT 0,
    latency_ms               INTEGER NOT NULL,
    llm_latency_ms           INTEGER NOT NULL DEFAULT 0,
    langfuse_trace_id        TEXT
);
CREATE INDEX invoices_created_idx ON invoices (created_at DESC);
CREATE INDEX invoices_status_created_idx ON invoices (status, created_at DESC);
CREATE INDEX invoices_source_idx ON invoices (source);
CREATE INDEX invoices_sha_idx ON invoices (text_sha256);

CREATE TABLE line_items (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id   UUID NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
    position     SMALLINT NOT NULL,
    description  TEXT NOT NULL,
    quantity     NUMERIC(18,4),
    unit_price   NUMERIC(18,2),
    amount       NUMERIC(18,2),
    UNIQUE (invoice_id, position)
);

CREATE TABLE eval_results (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    eval_run_id   UUID NOT NULL REFERENCES eval_runs (id) ON DELETE CASCADE,
    file          TEXT NOT NULL,
    invoice_id    UUID REFERENCES invoices (id) ON DELETE SET NULL,
    expected      JSONB NOT NULL,
    actual        JSONB,
    field_scores  JSONB NOT NULL,
    exact_match   BOOLEAN NOT NULL,
    cause_match   BOOLEAN,
    misses        JSONB NOT NULL DEFAULT '[]'::jsonb,
    cost_usd      NUMERIC(12,6) NOT NULL DEFAULT 0,
    latency_ms    INTEGER,
    UNIQUE (eval_run_id, file)
);
