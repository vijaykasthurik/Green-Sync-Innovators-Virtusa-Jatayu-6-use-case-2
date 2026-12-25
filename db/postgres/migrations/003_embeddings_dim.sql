-- Migration 003: record vector dimension explicitly on embeddings table.
-- Both embed_primary and embed_secondary natively produce 1024-dim vectors (no padding/truncation).
-- Run as a separate command (never at app startup).

ALTER TABLE embeddings
  ADD COLUMN IF NOT EXISTS dim INTEGER NOT NULL DEFAULT 1024;
