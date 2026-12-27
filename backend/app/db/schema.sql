-- joiara baseline schema (SQLite).
-- Keep SQL portable where practical; repositories isolate dialect details so
-- the database can move to PostgreSQL in the future.

CREATE TABLE IF NOT EXISTS app_config (
  key         TEXT PRIMARY KEY,
  value_json  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id         INTEGER,
  session_id      INTEGER,
  event_type      TEXT NOT NULL,
  ip              TEXT NOT NULL DEFAULT '',
  user_agent      TEXT NOT NULL DEFAULT '',
  request_id      TEXT NOT NULL DEFAULT '',
  method          TEXT NOT NULL DEFAULT '',
  path            TEXT NOT NULL DEFAULT '',
  status_code     INTEGER,
  cuid            TEXT NOT NULL DEFAULT '',
  local_language  TEXT NOT NULL DEFAULT '',
  local_timezone  TEXT NOT NULL DEFAULT '',
  metadata_json   TEXT NOT NULL DEFAULT '{}',
  created_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_events_user_created
  ON audit_events(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_audit_events_type_created
  ON audit_events(event_type, created_at);
CREATE INDEX IF NOT EXISTS idx_audit_events_created
  ON audit_events(created_at);
