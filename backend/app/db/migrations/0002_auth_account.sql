-- Phase 1: accounts, authentication, sessions, wallet shell, daily state shell.

CREATE TABLE IF NOT EXISTS users (
  id                     INTEGER PRIMARY KEY AUTOINCREMENT,
  email                  TEXT NOT NULL UNIQUE,
  password_hash          TEXT,
  name                   TEXT NOT NULL DEFAULT '',
  avatar                 TEXT NOT NULL DEFAULT '',
  gender                 TEXT NOT NULL DEFAULT '',
  age                    TEXT NOT NULL DEFAULT '',
  introduction           TEXT NOT NULL DEFAULT '',
  language               TEXT NOT NULL DEFAULT 'en',
  login_provider         TEXT NOT NULL DEFAULT 'email', -- email|google|apple|deleted
  profile_setup_required INTEGER NOT NULL DEFAULT 1,
  role                   TEXT NOT NULL DEFAULT 'user',
  email_verified         INTEGER NOT NULL DEFAULT 0,
  deleted_at             TEXT,
  invited_by             INTEGER,
  created_at             TEXT NOT NULL,
  updated_at             TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_identities (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id          INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  provider         TEXT NOT NULL, -- email|google|apple
  provider_user_id TEXT NOT NULL,
  email            TEXT,
  created_at       TEXT NOT NULL,
  UNIQUE (provider, provider_user_id)
);
CREATE INDEX IF NOT EXISTS idx_user_identities_user ON user_identities(user_id);

CREATE TABLE IF NOT EXISTS sessions (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash   TEXT NOT NULL UNIQUE,
  created_at   TEXT NOT NULL,
  expires_at   TEXT NOT NULL,
  revoked_at   TEXT,
  last_seen_at TEXT,
  ip           TEXT NOT NULL DEFAULT '',
  user_agent   TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS email_otps (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  email       TEXT NOT NULL,
  code_hash   TEXT NOT NULL,
  purpose     TEXT NOT NULL DEFAULT 'login', -- login|signup|password_reset
  attempts    INTEGER NOT NULL DEFAULT 0,
  expires_at  TEXT NOT NULL,
  consumed_at TEXT,
  created_at  TEXT NOT NULL,
  request_ip  TEXT NOT NULL DEFAULT '',
  user_agent  TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_email_otps_email_purpose ON email_otps(email, purpose, created_at);

CREATE TABLE IF NOT EXISTS oauth_states (
  state         TEXT PRIMARY KEY,
  provider      TEXT NOT NULL,
  code_verifier TEXT NOT NULL,
  nonce         TEXT NOT NULL,
  redirect_uri  TEXT NOT NULL,
  created_at    TEXT NOT NULL,
  expires_at    TEXT NOT NULL,
  consumed_at   TEXT
);

CREATE TABLE IF NOT EXISTS wallets (
  user_id    INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  red_gems   INTEGER NOT NULL DEFAULT 0 CHECK (red_gems >= 0),
  blue_gems  INTEGER NOT NULL DEFAULT 0 CHECK (blue_gems >= 0),
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS gem_ledger (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  currency        TEXT NOT NULL CHECK (currency IN ('red', 'blue')),
  delta           INTEGER NOT NULL,
  reason          TEXT NOT NULL,
  ref_type        TEXT,
  ref_id          TEXT,
  idempotency_key TEXT UNIQUE,
  expires_at      TEXT,
  created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gem_ledger_user ON gem_ledger(user_id, created_at);

CREATE TABLE IF NOT EXISTS memberships (
  user_id             INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  tier                TEXT NOT NULL DEFAULT 'none', -- none|plus|ultra|expired
  provider            TEXT,
  billing_cycle       TEXT,
  expire_time         INTEGER,
  auto_renew          INTEGER NOT NULL DEFAULT 0,
  last_tier           TEXT,
  last_billing_cycle  TEXT,
  pending_change_json TEXT,
  updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notification_preferences (
  user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  category TEXT NOT NULL, -- product_update|event_promotion|announcements
  enabled  INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (user_id, category)
);

CREATE TABLE IF NOT EXISTS user_free_entitlements (
  user_id                     INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  inspiration_free_remaining  INTEGER NOT NULL DEFAULT 0,
  inspiration_free_total      INTEGER NOT NULL DEFAULT 0,
  inner_thought_free_remaining INTEGER NOT NULL DEFAULT 0,
  inner_thought_free_total    INTEGER NOT NULL DEFAULT 0,
  memory_reel_free_remaining  INTEGER NOT NULL DEFAULT 0,
  memory_reel_free_total      INTEGER NOT NULL DEFAULT 0,
  regenerate_free_remaining   INTEGER NOT NULL DEFAULT 0,
  regenerate_free_total       INTEGER NOT NULL DEFAULT 0,
  reset_day                   TEXT NOT NULL,
  updated_at                  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_checkin_state (
  user_id        INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  current_day    INTEGER NOT NULL DEFAULT 0,
  last_claim_day TEXT,
  cycle_start    TEXT,
  updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_tasks (
  user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  task_id         TEXT NOT NULL,
  day             TEXT NOT NULL,
  metric          TEXT NOT NULL, -- round|level_up|gift_open|purchase
  progress        INTEGER NOT NULL DEFAULT 0,
  target          INTEGER NOT NULL,
  reward_sapphire INTEGER NOT NULL DEFAULT 0,
  status          TEXT NOT NULL DEFAULT 'to_finish', -- to_finish|claim|finished
  jump_target     TEXT NOT NULL DEFAULT 'home',
  PRIMARY KEY (user_id, task_id, day)
);
