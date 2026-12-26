-- Additive column added by feat/flow-clickable schema.sql update.
ALTER TABLE rule_versions ADD COLUMN IF NOT EXISTS finding_id TEXT;
