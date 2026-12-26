-- Additive columns added by feat/flow-clickable schema.sql update.
ALTER TABLE rule_versions ADD COLUMN IF NOT EXISTS finding_id TEXT;
ALTER TABLE rule_versions ADD COLUMN IF NOT EXISTS source_run TEXT;
