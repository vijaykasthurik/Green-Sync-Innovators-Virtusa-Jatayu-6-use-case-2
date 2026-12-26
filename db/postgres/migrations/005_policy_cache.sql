-- Policy parse & form cache so Postgres-backed runs work without local SQLite policy_store.
CREATE TABLE IF NOT EXISTS policy_cache (
    sha256       TEXT PRIMARY KEY REFERENCES policies(sha256) ON DELETE CASCADE,
    record_json  JSONB,
    clauses_json JSONB,
    forms_json   JSONB,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
