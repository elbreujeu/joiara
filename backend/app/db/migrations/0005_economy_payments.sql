-- Phase 4: products, payment orders/events, membership billing support.

CREATE TABLE IF NOT EXISTS products (
  id                  TEXT PRIMARY KEY,
  kind                TEXT NOT NULL CHECK (kind IN ('gems', 'subscription')),
  platform            TEXT NOT NULL DEFAULT 'any', -- any|web|android|ios
  name                TEXT NOT NULL,
  title               TEXT NOT NULL DEFAULT '',
  description         TEXT NOT NULL DEFAULT '',
  image_url           TEXT NOT NULL DEFAULT '',
  base_gems           INTEGER NOT NULL DEFAULT 0,
  bonus_gems          INTEGER NOT NULL DEFAULT 0,
  price_cents         INTEGER NOT NULL DEFAULT 0,
  original_price_cents INTEGER,
  currency            TEXT NOT NULL DEFAULT 'usd',
  tier                TEXT, -- plus|ultra for subscriptions
  billing_cycle       TEXT, -- monthly|yearly
  monthly_gem_amount  INTEGER NOT NULL DEFAULT 0,
  platform_product_id TEXT NOT NULL DEFAULT '',
  active              INTEGER NOT NULL DEFAULT 1,
  sort                INTEGER NOT NULL DEFAULT 0,
  metadata_json       TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_products_kind ON products(kind, active, sort);

CREATE TABLE IF NOT EXISTS payment_orders (
  id                 TEXT PRIMARY KEY,
  user_id            INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  product_id         TEXT NOT NULL REFERENCES products(id),
  kind               TEXT NOT NULL DEFAULT 'gems', -- gems|subscription
  client_request_id  TEXT,
  country_code       TEXT NOT NULL DEFAULT '',
  amount_cents       INTEGER NOT NULL DEFAULT 0,
  currency           TEXT NOT NULL DEFAULT 'usd',
  status             TEXT NOT NULL DEFAULT 'pending',
  order_status       TEXT NOT NULL DEFAULT 'pending',
  pay_channel        TEXT NOT NULL DEFAULT 'mock', -- stripe|mock
  external_order_id  TEXT,
  checkout_url       TEXT NOT NULL DEFAULT '',
  return_url         TEXT NOT NULL DEFAULT '',
  fail_url           TEXT NOT NULL DEFAULT '',
  payload_json       TEXT NOT NULL DEFAULT '{}',
  paid_at            TEXT,
  created_at         TEXT NOT NULL,
  updated_at         TEXT NOT NULL,
  UNIQUE (user_id, client_request_id)
);
CREATE INDEX IF NOT EXISTS idx_payment_orders_user ON payment_orders(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_payment_orders_external ON payment_orders(external_order_id);

CREATE TABLE IF NOT EXISTS payment_events (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  provider     TEXT NOT NULL,
  event_id     TEXT UNIQUE,
  payload_json TEXT NOT NULL,
  processed_at TEXT,
  created_at   TEXT NOT NULL
);
