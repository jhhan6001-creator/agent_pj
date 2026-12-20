CREATE TABLE IF NOT EXISTS copilot_impressions (
  impression_id TEXT PRIMARY KEY,
  user_email TEXT NOT NULL,
  request_id TEXT NOT NULL,
  ts TEXT NOT NULL,
  surface TEXT NOT NULL,
  position INTEGER NOT NULL,
  candidate_key TEXT NOT NULL,
  cand_type TEXT NOT NULL,
  project_id TEXT NOT NULL DEFAULT '',
  ranker TEXT NOT NULL,
  ranker_version TEXT NOT NULL,
  propensity REAL NOT NULL,
  swapped INTEGER NOT NULL DEFAULT 0,
  explored INTEGER NOT NULL DEFAULT 0,
  features_json TEXT NOT NULL,
  p_accept REAL, value REAL, eu REAL, c_int REAL,
  context_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_copilot_imp_user_ts ON copilot_impressions(user_email, ts);

CREATE TABLE IF NOT EXISTS copilot_outcomes (
  impression_id TEXT NOT NULL,
  ts TEXT NOT NULL,
  outcome TEXT NOT NULL,
  latency_s REAL,
  PRIMARY KEY (impression_id, outcome)
);

CREATE TABLE IF NOT EXISTS copilot_model_params (
  model_id TEXT NOT NULL,
  scope TEXT NOT NULL,
  owner TEXT NOT NULL DEFAULT '',
  version INTEGER NOT NULL,
  params_json TEXT NOT NULL,
  metrics_json TEXT NOT NULL DEFAULT '{}',
  trained_at TEXT NOT NULL,
  PRIMARY KEY (model_id, scope, owner, version)
);
