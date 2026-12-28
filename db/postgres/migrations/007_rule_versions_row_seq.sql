-- The order rule versions were created in. SQLite gave this for free as rowid.
ALTER TABLE rule_versions ADD COLUMN IF NOT EXISTS row_seq BIGSERIAL;
