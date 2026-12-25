-- Migration 002: pgvector embeddings table + audit_events uniqueness constraints.
-- Run as a separate command (never at app startup).

CREATE EXTENSION IF NOT EXISTS vector;

-- Ensure per-chain sequence column exists on audit_events
ALTER TABLE audit_events
  ADD COLUMN IF NOT EXISTS chain_seq INTEGER;

-- Backfill chain_seq per trace_id where NULL (strictly ordered by seq)
WITH numbered AS (
  SELECT seq, ROW_NUMBER() OVER (PARTITION BY trace_id ORDER BY seq ASC) AS rn
  FROM audit_events
  WHERE chain_seq IS NULL
)
UPDATE audit_events a
SET chain_seq = n.rn
FROM numbered n
WHERE a.seq = n.seq;

-- Prevent duplicate chain links (fork protection) and duplicate chain_seq per trace_id
-- Note: audit_events has immutability triggers; unique indexes apply to all future inserts.
CREATE UNIQUE INDEX IF NOT EXISTS audit_events_unique_prev_per_trace
  ON audit_events (trace_id, prev_event_hash);

CREATE UNIQUE INDEX IF NOT EXISTS audit_events_unique_chain_seq_per_trace
  ON audit_events (trace_id, chain_seq);

-- pgvector embeddings cache (neutral model_alias only, never provider names)
-- Dimension 1024 matches the configured [embed] backend in config/models.toml.
CREATE TABLE IF NOT EXISTS embeddings (
  id          BIGSERIAL PRIMARY KEY,
  source_type TEXT NOT NULL CHECK (source_type IN ('policy', 'rule', 'obligation')),
  source_id   TEXT NOT NULL,
  text_hash   TEXT NOT NULL,
  embedding   vector(1024) NOT NULL,
  model_alias TEXT NOT NULL,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (source_type, source_id, text_hash, model_alias)
);

CREATE INDEX IF NOT EXISTS idx_embeddings_lookup
  ON embeddings (text_hash, model_alias);

CREATE INDEX IF NOT EXISTS idx_embeddings_hnsw_cosine
  ON embeddings USING hnsw (embedding vector_cosine_ops);
