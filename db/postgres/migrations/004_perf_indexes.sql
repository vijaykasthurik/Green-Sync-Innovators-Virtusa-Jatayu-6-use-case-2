-- Performance indexes for production API latency (safe to run repeatedly).
CREATE INDEX IF NOT EXISTS idx_runs_created_at_desc ON runs (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_runs_status ON runs (status);
CREATE INDEX IF NOT EXISTS idx_runs_trace_id ON runs (trace_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions (expires);
CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions (user_id);
CREATE INDEX IF NOT EXISTS idx_user_actions_run_seq ON user_actions (run_id, seq);
CREATE INDEX IF NOT EXISTS idx_user_actions_seq ON user_actions (seq);
