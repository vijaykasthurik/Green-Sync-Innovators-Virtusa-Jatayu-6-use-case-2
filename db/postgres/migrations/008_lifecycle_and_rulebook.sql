-- Lifecycle ledger (signatures, scorings, shadow evaluations, served decisions)
-- and external Rulebook store tables on Postgres.
-- Mirrors src/rollout/ledger.py and src/rulebook/store.py exactly.
-- Note: issues, issues_chain, and audit_events already exist in schema.sql.

CREATE TABLE IF NOT EXISTS scorings (
  id         BIGSERIAL PRIMARY KEY,
  rule_id    TEXT    NOT NULL,
  version    INTEGER NOT NULL,
  body       TEXT    NOT NULL,
  actor      TEXT    NOT NULL,
  created_at TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_scorings_rule ON scorings(rule_id, version, id);

DROP TRIGGER IF EXISTS scorings_no_update ON scorings;
CREATE TRIGGER scorings_no_update
BEFORE UPDATE ON scorings
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

DROP TRIGGER IF EXISTS scorings_no_delete ON scorings;
CREATE TRIGGER scorings_no_delete
BEFORE DELETE ON scorings
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

CREATE TABLE IF NOT EXISTS gate2_signatures (
  id          BIGSERIAL PRIMARY KEY,
  rule_id     TEXT    NOT NULL,
  version     INTEGER NOT NULL,
  leg         TEXT    NOT NULL CHECK (leg IN ('compliance','risk','it')),
  decision    TEXT    NOT NULL CHECK (decision IN ('approve','reject')),
  reason      TEXT    NOT NULL,
  destination TEXT    CHECK (destination IS NULL OR destination IN ('authoring','extraction','closed')),
  actor       TEXT    NOT NULL,
  actor_name  TEXT    NOT NULL,
  signed_at   TEXT    NOT NULL,
  UNIQUE (rule_id, version, leg),
  UNIQUE (rule_id, version, actor)
);
CREATE INDEX IF NOT EXISTS idx_gate2_signatures_rule ON gate2_signatures(rule_id, version, id);

DROP TRIGGER IF EXISTS gate2_signatures_no_update ON gate2_signatures;
CREATE TRIGGER gate2_signatures_no_update
BEFORE UPDATE ON gate2_signatures
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

DROP TRIGGER IF EXISTS gate2_signatures_no_delete ON gate2_signatures;
CREATE TRIGGER gate2_signatures_no_delete
BEFORE DELETE ON gate2_signatures
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

CREATE TABLE IF NOT EXISTS shadow_evaluations (
  id             BIGSERIAL PRIMARY KEY,
  rule_id        TEXT    NOT NULL,
  version        INTEGER NOT NULL,
  live_version   INTEGER NOT NULL,
  application_id TEXT    NOT NULL,
  live_effect    TEXT    NOT NULL,
  shadow_effect  TEXT    NOT NULL,
  reason         TEXT    NOT NULL,
  in_band        INTEGER NOT NULL,
  application    TEXT    NOT NULL,
  evaluated_at   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_shadow_evaluations_rule ON shadow_evaluations(rule_id, version, live_version);

DROP TRIGGER IF EXISTS shadow_evaluations_no_update ON shadow_evaluations;
CREATE TRIGGER shadow_evaluations_no_update
BEFORE UPDATE ON shadow_evaluations
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

DROP TRIGGER IF EXISTS shadow_evaluations_no_delete ON shadow_evaluations;
CREATE TRIGGER shadow_evaluations_no_delete
BEFORE DELETE ON shadow_evaluations
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

CREATE TABLE IF NOT EXISTS served_decisions (
  id            BIGSERIAL PRIMARY KEY,
  rule_id       TEXT    NOT NULL,
  version       INTEGER NOT NULL,
  live_version  INTEGER NOT NULL,
  subject       TEXT    NOT NULL,
  outcome       TEXT    NOT NULL,
  effect        TEXT    NOT NULL,
  other_version INTEGER,
  other_effect  TEXT,
  application   TEXT    NOT NULL,
  decided_at    TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_served_decisions_rule ON served_decisions(rule_id, version, live_version);

DROP TRIGGER IF EXISTS served_decisions_no_update ON served_decisions;
CREATE TRIGGER served_decisions_no_update
BEFORE UPDATE ON served_decisions
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

DROP TRIGGER IF EXISTS served_decisions_no_delete ON served_decisions;
CREATE TRIGGER served_decisions_no_delete
BEFORE DELETE ON served_decisions
FOR EACH ROW EXECUTE FUNCTION forbid_append_only_mutation();

CREATE TABLE IF NOT EXISTS rulebook_entries (
  entry_id        TEXT PRIMARY KEY,
  rule_id         TEXT             NOT NULL,
  revision        INTEGER          NOT NULL,
  subject         TEXT             NOT NULL,
  condition_field TEXT             NOT NULL,
  condition_op    TEXT             NOT NULL,
  threshold_value DOUBLE PRECISION NOT NULL,
  threshold_unit  TEXT             NOT NULL,
  action          TEXT             NOT NULL,
  effective_from  TEXT             NOT NULL,
  source_ref      TEXT             NOT NULL,
  source_quote    TEXT             NOT NULL,
  fetched_at      TEXT             NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rulebook_entries_rule ON rulebook_entries(rule_id, revision DESC);

CREATE TABLE IF NOT EXISTS rulebook_updates (
  update_id       TEXT PRIMARY KEY,
  entry_id        TEXT    NOT NULL,
  rule_id         TEXT    NOT NULL,
  from_revision   INTEGER,
  to_revision     INTEGER NOT NULL,
  diff            TEXT    NOT NULL,
  detected_at     TEXT    NOT NULL,
  decision        TEXT    NOT NULL CHECK (decision IN ('pending','approved','rejected')),
  decided_by      TEXT,
  decided_at      TEXT,
  decision_reason TEXT
);
CREATE INDEX IF NOT EXISTS idx_rulebook_updates_decision ON rulebook_updates(decision, detected_at DESC);
