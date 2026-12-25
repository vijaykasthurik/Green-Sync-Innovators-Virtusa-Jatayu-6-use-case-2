-- VINCARA OS Postgres schema.
-- Direct port of the existing SQLite schemas plus structured tables for users,
-- runs (JSONB artifact), and the six .jsonl logs.
-- See docs/adr/0007-postgres-storage-placement.md.

-- ---------------------------------------------------------------------------
-- 1. Rule Store (ported from src/store/rules.py)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS rule_versions (
  rule_id              TEXT    NOT NULL,
  version              INTEGER NOT NULL,
  status               TEXT    NOT NULL
                       CHECK (status IN ('draft','shadow','live','retired')),
  description          TEXT    NOT NULL DEFAULT '',
  dsl                  TEXT    NOT NULL,
  action               TEXT,
  subject              TEXT,
  document_id          TEXT,
  keywords             TEXT,
  threshold_json       TEXT,
  exceptions           TEXT,
  linked_policy_clause TEXT,
  effective_date       TEXT,
  last_changed         TEXT,
  parent_version       INTEGER,
  share                INTEGER CHECK (share IS NULL OR share BETWEEN 0 AND 100),
  change_intent        TEXT,
  obligation           TEXT,
  source_circular      TEXT,
  source_quote         TEXT,
  finding_id           TEXT,
  source_run           TEXT,
  created_at           TEXT    NOT NULL,
  created_by           TEXT    NOT NULL,
  PRIMARY KEY (rule_id, version)
);

CREATE OR REPLACE FUNCTION forbid_rule_versions_update()
RETURNS TRIGGER AS $$
BEGIN
  RAISE EXCEPTION 'rule_versions is append-only: UPDATE forbidden';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS rule_versions_no_update ON rule_versions;
CREATE TRIGGER rule_versions_no_update
BEFORE UPDATE OF rule_id, version, parent_version, dsl, threshold_json,
                 subject, action, exceptions, effective_date, change_intent,
                 obligation, source_circular, source_quote, finding_id,
                 source_run, created_at, created_by
ON rule_versions
FOR EACH ROW EXECUTE FUNCTION forbid_rule_versions_update();

CREATE OR REPLACE FUNCTION forbid_rule_versions_delete()
RETURNS TRIGGER AS $$
BEGIN
  RAISE EXCEPTION 'rule_versions is append-only: DELETE forbidden';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS rule_versions_no_delete ON rule_versions;
CREATE TRIGGER rule_versions_no_delete
BEFORE DELETE ON rule_versions
FOR EACH ROW EXECUTE FUNCTION forbid_rule_versions_delete();

CREATE UNIQUE INDEX IF NOT EXISTS rule_versions_one_live
  ON rule_versions(rule_id) WHERE status = 'live';

CREATE TABLE IF NOT EXISTS rule_audit (
  seq       BIGSERIAL PRIMARY KEY,
  ts        TEXT    NOT NULL,
  action    TEXT    NOT NULL,
  rule_id   TEXT    NOT NULL,
  version   INTEGER NOT NULL,
  actor     TEXT    NOT NULL,
  role      TEXT    NOT NULL,
  detail    TEXT    NOT NULL,
  prev_hash TEXT    NOT NULL,
  hash      TEXT    NOT NULL
);

CREATE OR REPLACE FUNCTION forbid_append_only_mutation()
RETURNS TRIGGER AS $$
BEGIN
  RAISE EXCEPTION '% is append-only: % forbidden', TG_TABLE_NAME, TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS rule_audit_no_update ON rule_audit;
CREATE TRIGGER rule_audit_no_update
BEFORE UPDATE ON rule_audit
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

DROP TRIGGER IF EXISTS rule_audit_no_delete ON rule_audit;
CREATE TRIGGER rule_audit_no_delete
BEFORE DELETE ON rule_audit
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

-- ---------------------------------------------------------------------------
-- 2. Per-run C6 Audit Log (ported from src/audit/c6.py)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_events (
  seq             BIGSERIAL PRIMARY KEY,
  trace_id        TEXT NOT NULL,
  span_id         TEXT,
  actor           TEXT NOT NULL,
  action          TEXT NOT NULL,
  outcome         TEXT NOT NULL,
  payload_json    TEXT NOT NULL,
  created_at      TEXT NOT NULL,
  prev_event_hash TEXT NOT NULL,
  event_hash      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_events_trace ON audit_events(trace_id, seq);

DROP TRIGGER IF EXISTS audit_events_no_update ON audit_events;
CREATE TRIGGER audit_events_no_update
BEFORE UPDATE ON audit_events
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

DROP TRIGGER IF EXISTS audit_events_no_delete ON audit_events;
CREATE TRIGGER audit_events_no_delete
BEFORE DELETE ON audit_events
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

-- ---------------------------------------------------------------------------
-- 3. Auth Users & Sessions (replaces users.json + sessions.sqlite3)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
  id            TEXT PRIMARY KEY,
  email         TEXT UNIQUE NOT NULL,
  name          TEXT NOT NULL,
  role          TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  created_at    TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
  sid_hash TEXT PRIMARY KEY,
  user_id  TEXT NOT NULL,
  csrf     TEXT NOT NULL,
  created  DOUBLE PRECISION NOT NULL,
  expires  DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS demo_users (
  user_id     TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  customer_id TEXT NOT NULL UNIQUE,
  segment     TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- 4. Issues & Append-Only Hash Chain (issues.db + issues_chain.jsonl)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS issues (
  issue_id      TEXT PRIMARY KEY,
  user_id       TEXT NOT NULL,
  rule_id       TEXT NOT NULL,
  rule_version  INTEGER NOT NULL,
  stage         INTEGER NOT NULL,
  severity      TEXT NOT NULL CHECK (severity IN ('low','medium','high','critical')),
  description   TEXT NOT NULL,
  status        TEXT NOT NULL
                CHECK (status IN ('open','acknowledged','held','resolved','rolled_back')),
  reported_at   TEXT NOT NULL,
  actioned_by   TEXT,
  actioned_at   TEXT,
  action_reason TEXT
);

CREATE INDEX IF NOT EXISTS idx_issues_rule ON issues(rule_id, rule_version, status);

CREATE TABLE IF NOT EXISTS issues_chain (
  seq       BIGSERIAL PRIMARY KEY,
  ts        TEXT NOT NULL,
  payload   JSONB NOT NULL,
  prev_hash TEXT NOT NULL,
  hash      TEXT NOT NULL
);

DROP TRIGGER IF EXISTS issues_chain_no_update ON issues_chain;
CREATE TRIGGER issues_chain_no_update
BEFORE UPDATE ON issues_chain
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

DROP TRIGGER IF EXISTS issues_chain_no_delete ON issues_chain;
CREATE TRIGGER issues_chain_no_delete
BEFORE DELETE ON issues_chain
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

-- ---------------------------------------------------------------------------
-- 5. Runs (artifact.json -> JSONB) & Object Storage References
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS runs (
  run_id          TEXT PRIMARY KEY,
  trace_id        TEXT,
  display_name    TEXT,
  status          TEXT,
  pdf_object_key  TEXT,
  pdf_sha256      TEXT,
  policy_sha256   TEXT,
  created_at      TEXT,
  finished_at     TEXT,
  job_meta        JSONB,
  artifact        JSONB
);

CREATE INDEX IF NOT EXISTS idx_runs_policy_sha ON runs(policy_sha256);
CREATE INDEX IF NOT EXISTS idx_runs_artifact_gin ON runs USING GIN (artifact);

-- ---------------------------------------------------------------------------
-- 6. Remaining JSONL Logs (decisions, events, obligations, reviews, user_actions)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS decisions (
  seq     BIGSERIAL PRIMARY KEY,
  run_id  TEXT,
  ts      TEXT,
  payload JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
  seq     BIGSERIAL PRIMARY KEY,
  run_id  TEXT NOT NULL,
  ts      TEXT,
  payload JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_run_seq ON events(run_id, seq);

CREATE TABLE IF NOT EXISTS obligations (
  seq     BIGSERIAL PRIMARY KEY,
  run_id  TEXT,
  ts      TEXT,
  payload JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS reviews (
  seq     BIGSERIAL PRIMARY KEY,
  run_id  TEXT,
  ts      TEXT,
  payload JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS user_actions (
  seq     BIGSERIAL PRIMARY KEY,
  run_id  TEXT,
  ts      TEXT,
  payload JSONB NOT NULL
);

-- ---------------------------------------------------------------------------
-- 7. Versioned Bank Policy Metadata (binary PDF lives in object storage)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS policies (
  sha256            TEXT PRIMARY KEY,
  short_sha         TEXT NOT NULL,
  name              TEXT NOT NULL,
  filename          TEXT NOT NULL,
  version           INTEGER NOT NULL,
  status            TEXT NOT NULL,
  uploaded_at       TEXT NOT NULL,
  uploaded_by       TEXT NOT NULL,
  page_count        INTEGER,
  clause_count      INTEGER,
  parsed_at         TEXT,
  embedding_backend TEXT,
  object_key        TEXT,
  error             TEXT
);
