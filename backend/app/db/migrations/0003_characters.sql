-- Phase 2: characters, drafts, favorites, reports, search sessions.

CREATE TABLE IF NOT EXISTS characters (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  owner_id        INTEGER REFERENCES users(id) ON DELETE SET NULL,
  name            TEXT NOT NULL,
  gender          TEXT NOT NULL DEFAULT '', -- male|female|non_binary|other
  age             TEXT NOT NULL DEFAULT '',
  height          TEXT NOT NULL DEFAULT '',
  identity        TEXT NOT NULL DEFAULT '',
  custom_identity TEXT NOT NULL DEFAULT '',
  profile         TEXT NOT NULL DEFAULT '',
  opening_message TEXT NOT NULL DEFAULT '',
  background      TEXT NOT NULL DEFAULT '',
  tags_json       TEXT NOT NULL DEFAULT '[]',
  image_url       TEXT NOT NULL DEFAULT '',
  visibility      TEXT NOT NULL DEFAULT 'public', -- public|private
  status          TEXT NOT NULL DEFAULT 'active', -- active|pending|offline|down|deleted
  language        TEXT NOT NULL DEFAULT 'en',
  heat            INTEGER NOT NULL DEFAULT 0,
  favorited_count INTEGER NOT NULL DEFAULT 0,
  deleted_at      TEXT,
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_characters_feed
  ON characters(status, visibility, deleted_at, heat DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_characters_owner ON characters(owner_id);

CREATE TABLE IF NOT EXISTS character_drafts (
  user_id      INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  payload_json TEXT NOT NULL,
  updated_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS character_favorites (
  user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  character_id INTEGER NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
  created_at   TEXT NOT NULL,
  PRIMARY KEY (user_id, character_id)
);
CREATE INDEX IF NOT EXISTS idx_character_favorites_character
  ON character_favorites(character_id);

CREATE TABLE IF NOT EXISTS content_reports (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  reporter_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  target_type TEXT NOT NULL, -- character|message|whisper|user
  target_id   TEXT NOT NULL,
  reason      TEXT NOT NULL,
  detail      TEXT NOT NULL DEFAULT '',
  status      TEXT NOT NULL DEFAULT 'open', -- open|reviewed|dismissed
  created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_content_reports_status ON content_reports(status, created_at);

CREATE TABLE IF NOT EXISTS search_sessions (
  id         TEXT PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  query      TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_search_sessions_user ON search_sessions(user_id);
