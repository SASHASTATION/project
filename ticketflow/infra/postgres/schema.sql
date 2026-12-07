CREATE TABLE IF NOT EXISTS model_versions (
    version text PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now(),
    artifact_path text NOT NULL, sha256 text NOT NULL, metrics jsonb NOT NULL,
    active boolean NOT NULL DEFAULT false
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_model ON model_versions(active) WHERE active;
CREATE TABLE IF NOT EXISTS tickets (
    id uuid PRIMARY KEY, idempotency_key text UNIQUE NOT NULL, text text NOT NULL,
    source text NOT NULL CHECK (source IN ('manual','demo','loadtest')),
    created_at timestamptz NOT NULL DEFAULT now(), completed_at timestamptz,
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','done','failed')),
    label text CHECK (label IN ('account','delivery','payment','returns')),
    confidence double precision, needs_review boolean, scores jsonb,
    inference_ms double precision, model_version text REFERENCES model_versions(version),
    true_label text CHECK (true_label IN ('account','delivery','payment','returns')),
    feedback_at timestamptz, error text, processing_attempts integer NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS tickets_time_idx ON tickets(created_at DESC);
CREATE INDEX IF NOT EXISTS tickets_source_status_idx ON tickets(source,status);
CREATE TABLE IF NOT EXISTS training_jobs (
    id uuid PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
    status text NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','running','done','failed','rejected')),
    model_version text REFERENCES model_versions(version), error text, processing_attempts integer NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS outbox (
    id bigserial PRIMARY KEY, aggregate_id uuid NOT NULL, queue text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(), published_at timestamptz,
    attempts integer NOT NULL DEFAULT 0, last_error text,
    UNIQUE (aggregate_id, queue)
);
CREATE INDEX IF NOT EXISTS outbox_pending ON outbox(id) WHERE published_at IS NULL;
CREATE TABLE IF NOT EXISTS service_heartbeats(service text PRIMARY KEY, updated_at timestamptz NOT NULL);
CREATE TABLE IF NOT EXISTS hourly_metrics (
    hour timestamptz NOT NULL, source text NOT NULL, model_version text NOT NULL, label text NOT NULL,
    requests bigint NOT NULL, review_count bigint NOT NULL, labeled_count bigint NOT NULL,
    correct_count bigint NOT NULL, avg_confidence double precision NOT NULL,
    p95_latency_ms double precision NOT NULL, estimated_minutes_saved double precision NOT NULL,
    PRIMARY KEY(hour, source, model_version, label)
);
CREATE TABLE IF NOT EXISTS etl_runs (
    id bigserial PRIMARY KEY, finished_at timestamptz NOT NULL DEFAULT now(),
    rows_written integer NOT NULL, duration_ms double precision NOT NULL
);
