-- Phase 3: chats, messages, personas, memory, inspiration, intimacy, LLM logs.

CREATE TABLE IF NOT EXISTS chats (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  character_id    INTEGER NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
  title           TEXT NOT NULL DEFAULT '',
  mode            TEXT NOT NULL DEFAULT 'daily',
  pinned          INTEGER NOT NULL DEFAULT 0,
  persona_id      INTEGER,
  last_message_at TEXT,
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  deleted_at      TEXT
);
CREATE INDEX IF NOT EXISTS idx_chats_user_order
  ON chats(user_id, pinned DESC, last_message_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS messages (
  id                       INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id                  INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  role                     TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
  content                  TEXT NOT NULL DEFAULT '',
  status                   TEXT NOT NULL DEFAULT 'complete', -- streaming|complete|failed|deleted
  is_opening               INTEGER NOT NULL DEFAULT 0,
  msg_type                 TEXT NOT NULL DEFAULT 'text',
  payload_json             TEXT NOT NULL DEFAULT '{}',
  inner_thought            TEXT,
  inner_thought_unlocked_at TEXT,
  client_request_id        TEXT,
  parent_message_id        INTEGER,
  candidate_count          INTEGER NOT NULL DEFAULT 0,
  created_at               TEXT NOT NULL,
  updated_at               TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_chat_id ON messages(chat_id, id);

CREATE TABLE IF NOT EXISTS message_candidates (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  message_id      INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
  candidate_index INTEGER NOT NULL,
  content         TEXT NOT NULL,
  created_at      TEXT NOT NULL,
  UNIQUE (message_id, candidate_index)
);

CREATE TABLE IF NOT EXISTS chat_requests (
  id                INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id           INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  client_request_id TEXT NOT NULL,
  kind              TEXT NOT NULL, -- completion|continue|retry
  request_message_id INTEGER,
  target_message_id INTEGER,
  status            TEXT NOT NULL DEFAULT 'pending', -- pending|complete|failed
  error_code        TEXT,
  error_message     TEXT,
  created_at        TEXT NOT NULL,
  completed_at      TEXT,
  UNIQUE (chat_id, client_request_id)
);

CREATE TABLE IF NOT EXISTS chat_personas (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name       TEXT NOT NULL,
  age        TEXT NOT NULL DEFAULT '',
  gender     TEXT NOT NULL DEFAULT '', -- male|female|non_binary
  about      TEXT NOT NULL DEFAULT '',
  avatar_url TEXT NOT NULL DEFAULT '',
  is_default INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_personas_user ON chat_personas(user_id);

CREATE TABLE IF NOT EXISTS chat_memory_configs (
  chat_id            INTEGER PRIMARY KEY REFERENCES chats(id) ON DELETE CASCADE,
  enabled            INTEGER NOT NULL DEFAULT 1,
  max_tokens         INTEGER NOT NULL DEFAULT 2000,
  global_policy_json TEXT NOT NULL DEFAULT '{}',
  updated_at         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS custom_memories (
  chat_id    INTEGER PRIMARY KEY REFERENCES chats(id) ON DELETE CASCADE,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  content    TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_intimacy (
  chat_id               INTEGER PRIMARY KEY REFERENCES chats(id) ON DELETE CASCADE,
  level                 INTEGER NOT NULL DEFAULT 0,
  exp                   INTEGER NOT NULL DEFAULT 0,
  round_count           INTEGER NOT NULL DEFAULT 0,
  first_user_message_at TEXT,
  updated_at            TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS intimacy_gifts (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id         INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  completed_level INTEGER NOT NULL,
  gift_type       TEXT NOT NULL DEFAULT 'whisper',
  gems_amount     INTEGER NOT NULL DEFAULT 0,
  whisper         TEXT NOT NULL DEFAULT '',
  opened_at       TEXT,
  UNIQUE (chat_id, completed_level)
);

CREATE TABLE IF NOT EXISTS chat_inspiration_batches (
  id                TEXT PRIMARY KEY,
  chat_id           INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  client_request_id TEXT,
  created_at        TEXT NOT NULL,
  UNIQUE (chat_id, client_request_id)
);

CREATE TABLE IF NOT EXISTS chat_inspirations (
  id         TEXT PRIMARY KEY,
  batch_id   TEXT NOT NULL REFERENCES chat_inspiration_batches(id) ON DELETE CASCADE,
  chat_id    INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  position   INTEGER NOT NULL DEFAULT 0,
  content    TEXT NOT NULL,
  created_at TEXT NOT NULL,
  consumed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_chat_inspirations_batch ON chat_inspirations(batch_id);

-- LLM call metadata only. Full raw request/response bodies live in
-- data/requests/<user_id>/<request_id>/{request,response}.json
CREATE TABLE IF NOT EXISTS llm_requests (
  id                     INTEGER PRIMARY KEY AUTOINCREMENT,
  request_id             TEXT NOT NULL UNIQUE,
  user_id                INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  session_id             INTEGER,
  chat_id                INTEGER,
  message_id             INTEGER,
  client_request_id      TEXT,
  kind                   TEXT NOT NULL,
  provider               TEXT NOT NULL,
  base_url               TEXT NOT NULL,
  model                  TEXT NOT NULL,
  stream                 INTEGER NOT NULL DEFAULT 1,
  status                 TEXT NOT NULL DEFAULT 'pending', -- pending|success|error|cancelled
  http_status            INTEGER,
  error_code             TEXT,
  error_message          TEXT,
  prompt_tokens          INTEGER,
  completion_tokens      INTEGER,
  reasoning_tokens       INTEGER,
  total_tokens           INTEGER,
  finish_reason          TEXT,
  latency_ms             INTEGER,
  time_to_first_token_ms INTEGER,
  ip                     TEXT NOT NULL DEFAULT '',
  user_agent             TEXT NOT NULL DEFAULT '',
  cuid                   TEXT NOT NULL DEFAULT '',
  local_language         TEXT NOT NULL DEFAULT '',
  local_timezone         TEXT NOT NULL DEFAULT '',
  request_file           TEXT NOT NULL,
  response_file          TEXT NOT NULL,
  created_at             TEXT NOT NULL,
  completed_at           TEXT
);
CREATE INDEX IF NOT EXISTS idx_llm_requests_user_created
  ON llm_requests(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_llm_requests_chat ON llm_requests(chat_id);
CREATE INDEX IF NOT EXISTS idx_llm_requests_kind ON llm_requests(kind, created_at);
