-- Enforce append-only triggers on decisions, reviews, and user_actions
-- (tables already exist in schema.sql) and add durable blob storage for raw PDFs.

DROP TRIGGER IF EXISTS decisions_no_update ON decisions;
CREATE TRIGGER decisions_no_update
BEFORE UPDATE ON decisions
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

DROP TRIGGER IF EXISTS decisions_no_delete ON decisions;
CREATE TRIGGER decisions_no_delete
BEFORE DELETE ON decisions
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

DROP TRIGGER IF EXISTS reviews_no_update ON reviews;
CREATE TRIGGER reviews_no_update
BEFORE UPDATE ON reviews
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

DROP TRIGGER IF EXISTS reviews_no_delete ON reviews;
CREATE TRIGGER reviews_no_delete
BEFORE DELETE ON reviews
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

DROP TRIGGER IF EXISTS user_actions_no_update ON user_actions;
CREATE TRIGGER user_actions_no_update
BEFORE UPDATE ON user_actions
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

DROP TRIGGER IF EXISTS user_actions_no_delete ON user_actions;
CREATE TRIGGER user_actions_no_delete
BEFORE DELETE ON user_actions
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

CREATE TABLE IF NOT EXISTS blob_objects (
  object_key   TEXT PRIMARY KEY,
  sha256       TEXT   NOT NULL,
  content_type TEXT   NOT NULL,
  size_bytes   BIGINT NOT NULL,
  data         BYTEA  NOT NULL,
  created_at   TEXT   NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_blob_objects_sha ON blob_objects(sha256);
