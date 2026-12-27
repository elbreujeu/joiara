# Back-End Rebuild Blueprint

This document is a **clean-room implementation guide** for a server that is wire-compatible with the Whispy AI v1.7.11 client. The original back end's internals are **not observable** from the APK; everything marked `must` comes from client behaviour in `20-backend/api-overview.md` / `endpoint-index.md` / `data-models.md`, while architecture, database schema, service splits and algorithms below are **recommendations** (`[design]`). Do not confuse them with facts about the original server.

---

## 1. Goals and non-goals

**Goals**

- Pass every client flow end-to-end without modifying the APK: startup/gate, login, home feed, character creation, chat (SSE), memory features, wallet, paywall/membership, invitations, notifications, surveys, feedback.
- Honour the observed envelope, auth-cookie session model, common params, error codes (`4001`, `2031`), form/JSON/multipart encodings, cursor pagination, and SSE framing.
- Provide the public static assets the client expects (`cdn.whispy.ai` language bundles, icon/image URLs).

**Non-goals**

- Reproducing the original vendor's proprietary AI prompts, moderation model, or fraud engine (not in the APK; `[unknown]`).
- Bypassing Google/Apple/Stripe billing or licensing.
- Android host/PairIP behaviour (out of scope of the Dart-only pass).

---

## 2. Recommended architecture `[design]`

Start with a **modular monolith** plus a few workers; split later when scale demands it. Any stack that fits the team is fine (TypeScript/NestJS or Fastify, Go, Kotlin/Spring, Python/FastAPI, etc.). The reference choices below use Postgres + Redis + object storage + CDN.

```mermaid
flowchart TB
    CF[Cloudflare / TLS] --> GW[API Gateway / Edge]
    GW --> API["API service (modular monolith)<br/>/api/*"]
    GW --> PASS["Passport service<br/>/session/*"]

    PASS --> PG[(PostgreSQL)]
    API --> PG
    API --> REDIS[(Redis<br/>cache, rate limits, SSE pub/sub, locks)]
    API --> OBJ[(S3-compatible object storage)]
    OBJ --> CDN[CDN: cdn.whispy.ai]
    API --> CDN

    API --> AIQ[AI chat worker / LLM orchestrator]
    AIQ --> LLM[LLM provider(s)]
    AIQ --> REDIS

    API --> PAY[Payments module]
    PAY --> STRIPE[Stripe]
    PAY --> GOOGLE[Google Play Developer API]
    PAY --> APPLE[App Store Server API]

    API --> PUSH[Push dispatcher]
    PUSH --> FCM[FCM]
    PUSH --> APNS[APNs]

    API --> MAIL[Email OTP provider]
    API --> TRACK["Attribution endpoint<br/>/api/track/report"]
    ANALYTICS["Internal analytics ingest<br/>autotrack.whispy.ai (optional)"] --> WH[(ClickHouse/Postgres)]
    TRACK --> PG
```

**Modules inside the API service** (bounded contexts): `auth/passport`, `users`, `config`, `characters`, `chat`, `messages`, `personas`, `memory`, `wallet`, `payments`, `membership`, `notifications`, `push`, `invitations`, `surveys`, `feedback`, `reports`, `media`, `attribution`, `analytics`.

**Infrastructure recommendations**

| Need | Recommendation |
|---|---|
| Primary DB | PostgreSQL 15+ (JSONB for flexible snapshots/analytics, `citext` emails, `pgcrypto`/`uuid-ossp`). |
| Cache / locks / queues | Redis (idempotency keys, SSE fan-out, rate limits, OTP throttles, job queue e.g. BullMQ/Celery/Asynq). |
| Object storage + CDN | S3-compatible bucket behind CDN (`cdn.whispy.ai`); SHA-256-addressed immutable assets (matches i18n URL pattern). |
| SSE | Plain HTTP streaming from API instances; publish AI tokens from workers through Redis Streams/pub-sub keyed by chat/request id. |
| Async jobs | Chat completion, memory reels, push dispatch, receipt reconciliation, analytics export, image processing. |
| Secrets | KMS/Secrets Manager; never bake server secrets into client. |

---

## 3. Global API contract layer (must)

### 3.1 Envelope and errors

Every JSON response:

```json
{ "errNo": 0, "errMsg": "succ", "data": { } }
```

- Success `errNo = 0`, `errMsg = "succ"`.
- Errors: non-zero `errNo`, descriptive `errMsg`, `data` can carry structured fields (e.g. login conflict). Prefer HTTP 200 for business errors like `4001`/`2031` to mirror observed behaviour; also acceptable to use proper HTTP status if the body still carries the envelope (client maps non-2xx too). `[probed]` `[code]`
- `4001` = unauthenticated / invalid session (used by client to clear cached session on startup and during API calls).
- `2031` = login method conflict (see §4.3).
- Add `request-id` HTTP response header (gateway trace). `[probed]`
- Do not include stack traces / SQL errors in `errMsg`.

### 3.2 Common params middleware

For every request (query for GET, JSON/form body fields for POST, form fields for multipart), extract and validate:

`appId` (expect `whispy`), `os` (`android`), `vc` (int), `av` (semver), `cuid` (32 hex), `channel` (`default`), `localLanguage`, `localTimezone`, `requestId` (UUID).

- Log them with the request; use `vc` for soft/hard client-version gating (e.g. startup `forceUpgrade`).
- Do **not** reject public endpoints when optional params are missing unless you control all clients; tolerating omissions is safer. `[design]`
- Strip/ignore extra unknown fields gracefully in bodies.

### 3.3 Session auth middleware

- Read token from `Cookie: session=<token>` (primary) or `X-Session: <token>` (hybrid parity). `[design]`
- Look up hashed token in `sessions` (store SHA-256 of token, never plaintext); check not revoked and not expired.
- On missing/invalid/expired → envelope `errNo=4001`, `errMsg="unauthorized"`, `data={}` (HTTP 200 observed).
- Attach `user_id` to the request context.
- Public routes: `/api/app/startup`, `/api/common/v1/config`, `/session/submit/{sendemailcode,emaillogin,oauthlogin}` (logout may accept either valid or invalid token; always return success), `/api/track/report` (optional auth), and static CDN files. All other `/api/*` require session. `[inferred]`

### 3.4 Pagination

- Cursor = opaque base64url string encoding sort key + id (e.g. `(pinned desc, updated_at desc, id desc)` for chats; `(rank, id)` for search).
- Request params: `cursor?`, `pageSize?` (clamp to e.g. 1..50; client sends explicit pageSize on several endpoints).
- Responses: `list` (or feature-specific array name where client expects it — see endpoint index), `cursor` (next cursor or `""`/null), `hasMore` (bool); search adds `sid`, `total`, `empty`; character lists add `total`. Always include fields the client validates (`hasMore` must be bool, `total` non-negative int, etc.). `[code]`

### 3.5 Content types and uploads

- JSON default; `/session/submit/*` must accept `application/x-www-form-urlencoded` (also accept JSON defensively). `[code]`
- Multipart field names must match client expectations: `fileName` for `/api/userprofile/uploadimg`, `/api/character/uploadimg`, `/api/chat/persona/upload-image`; `file` for `/api/upload/image`. `[code]`
- Upload response `data.imageUrl` (absolute CDN URL) and optional `as` moderation status (`pass` | `pending` | `reject` | `error`). `[code]`

### 3.6 SSE streams

- Client posts JSON to 5 endpoints and expects streamed frames; the client's parser accepts standard SSE `id:`, `event:`, `data:` lines separated by blank lines (LF or CRLF). The complete set of chat event types/payloads is documented in Batch 2 `realtime-and-streaming.md`; until then, design the stream so each event is an SSE frame with a JSON object in `data:` and include a final completion event (`type: message_stream_complete` appears in client logging). `[code]`
- On validation/auth/business error before streaming starts, return a normal JSON envelope instead of SSE; the client detects JSON prefix and raises the business error (see networking doc §5.4). `[code]`
- Set headers: `Content-Type: text/event-stream; charset=utf-8`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`, and flush after each frame.
- Send heartbeats (`: ping\n\n`) periodically; stop on client disconnect; cancel AI job when client aborts. `[design]`

---

## 4. Passport service (`passport.whispy.ai`, `/session/*`)

### 4.1 Endpoints and semantics

| Endpoint | Input (form) | Behaviour |
|---|---|---|
| `POST /session/submit/sendemailcode` | `email`, `division="1"`, `loginNotice`, `validate` | Normalise email (trim, lowercase). If the account exists and was created with a different login method (Google/Apple), return `errNo=2031` with conflict `data` (same as login). Otherwise generate a 6-digit OTP, store hashed OTP with TTL (e.g. 10 min), per-email/per-IP rate limit & resend cooldown, send via email provider. Return `errNo=0` with `{}`/generic data. `validate` is a client-supplied flag; accept and ignore or use for validation. `[inferred]` |
| `POST /session/submit/emaillogin` | `email`, `code`, `invitation?` | Verify OTP (constant-time, attempt limit, single-use). Find or create user. If new user and `invitation` provided, validate/redeem invite code (store `invited_by`). Create session. Return `data:{session, isNewUser}`. `[inferred]` |
| `POST /session/submit/oauthlogin` | `code` (ID token), `oauthType` (`google`\|`apple`), `redirect_uri=""`, `loginNotice`, `country?` | Verify ID token with Google/Apple public keys; check `aud`/`iss`/`exp`/`nonce` per provider. Map `(provider, provider_user_id)` to account; if email belongs to an account with a different provider → `errNo=2031` conflict payload. Create session; return `data:{session, isNewUser}`. `[inferred]` |
| `POST /session/submit/logout` | none | Revoke current session if present; return success envelope regardless. `[inferred]` |

**Login conflict `2031` payload** (client reads these keys) `[code]`:

```json
{"errNo":2031,"errMsg":"login method conflict","data":{"loginNotice":"...","email":"user@example.com","lastLoginMethod":"google"}}
```

`lastLoginMethod` wire values: `email`, `google`, `apple`.

### 4.2 Session issuance and storage

- Generate a 256-bit random opaque token (base64url). Return it in `data.session`. Optionally also set `Set-Cookie: session=<token>; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=<ttl>`. `[design]`
- Store `sessions(id, user_id, token_hash, created_at, expires_at, revoked_at, device_info, ip, last_seen_at)`.
- Suggested TTL: 30–90 days sliding (client has no refresh endpoint; expiration returns `4001` and forces login). `[design]`
- Do **not** use `Authorization: Bearer` for the native client; it relies on the session cookie. Supporting it additionally is harmless. `[design]`

### 4.3 Account/user creation

- New account: create `users` row (`profile_setup_required = true`), `wallets` row (initial gem balances per economy rules), default `push_preferences` (all false or defaults), free entitlements; optional invite redemption.
- OAuth linking rules must be explicit: e.g. if email exists with another provider, return `2031` rather than auto-merging (client has specific conflict UI). `[code]` (conflict exists) / `[design]` (policy)
- Email verification is assumed done by OTP; OAuth emails trusted from provider.

---

## 5. Database schema (recommended DDL sketch)

Postgres. Use `BIGINT GENERATED ALWAYS AS IDENTITY` or UUIDs depending on what the client can carry; the client handles IDs as opaque values and boxes `uid` as int, so integer users and integer domain IDs are the safest choice for parity. `[design]`

```sql
-- USERS & AUTH
CREATE TABLE users (
  id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  email             CITEXT UNIQUE,
  name              TEXT NOT NULL DEFAULT '',
  avatar            TEXT NOT NULL DEFAULT '',
  gender            TEXT NOT NULL DEFAULT '',
  age               TEXT NOT NULL DEFAULT '',
  introduction      TEXT NOT NULL DEFAULT '',
  language          TEXT NOT NULL DEFAULT 'en',
  login_provider    TEXT NOT NULL DEFAULT 'email',   -- email|google|apple
  profile_setup_required BOOLEAN NOT NULL DEFAULT TRUE,
  deleted_at        TIMESTAMPTZ,
  invited_by        BIGINT REFERENCES users(id),
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE user_identities (
  id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id           BIGINT NOT NULL REFERENCES users(id),
  provider          TEXT NOT NULL,          -- google|apple|email
  provider_user_id  TEXT NOT NULL,          -- sub / email
  email             TEXT,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (provider, provider_user_id)
);

CREATE TABLE sessions (
  id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id           BIGINT NOT NULL REFERENCES users(id),
  token_hash        BYTEA NOT NULL UNIQUE,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at        TIMESTAMPTZ NOT NULL,
  revoked_at        TIMESTAMPTZ,
  last_seen_at      TIMESTAMPTZ,
  ip                INET,
  user_agent        TEXT
);

CREATE TABLE email_otps (
  id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  email             CITEXT NOT NULL,
  code_hash         BYTEA NOT NULL,
  attempts          INT NOT NULL DEFAULT 0,
  expires_at        TIMESTAMPTZ NOT NULL,
  consumed_at       TIMESTAMPTZ,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- WALLET (balances denormalised on users view or wallets table)
CREATE TABLE wallets (
  user_id           BIGINT PRIMARY KEY REFERENCES users(id),
  red_gems          BIGINT NOT NULL DEFAULT 0 CHECK (red_gems >= 0),
  blue_gems         BIGINT NOT NULL DEFAULT 0 CHECK (blue_gems >= 0),
  free_assets       BIGINT NOT NULL DEFAULT 0,
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE gem_ledger (
  id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id           BIGINT NOT NULL REFERENCES users(id),
  currency          TEXT NOT NULL CHECK (currency IN ('red','blue','free_asset')),
  delta             BIGINT NOT NULL,
  reason            TEXT NOT NULL,           -- chat_message, inspiration, inner_thought, memory_reel, iap_purchase, daily_checkin, daily_task, membership_grant, refund, admin
  ref_type          TEXT,
  ref_id            TEXT,
  idempotency_key   TEXT UNIQUE,
  expires_at        TIMESTAMPTZ,             -- for blue gems expiry
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- FREE ENTITLEMENTS (daily counters)
CREATE TABLE user_free_entitlements (
  user_id BIGINT PRIMARY KEY REFERENCES users(id),
  inspiration_remaining INT NOT NULL DEFAULT 0, inspiration_total INT NOT NULL DEFAULT 0,
  inner_thought_remaining INT NOT NULL DEFAULT 0, inner_thought_total INT NOT NULL DEFAULT 0,
  memory_reel_remaining INT NOT NULL DEFAULT 0, memory_reel_total INT NOT NULL DEFAULT 0,
  reset_day DATE NOT NULL DEFAULT CURRENT_DATE
);

-- DAILY CHECK-IN & TASKS
CREATE TABLE daily_checkin_progress (
  user_id BIGINT PRIMARY KEY REFERENCES users(id),
  current_day INT NOT NULL DEFAULT 0,
  last_claim_day DATE,
  cycle_start DATE,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE daily_tasks (
  user_id BIGINT NOT NULL REFERENCES users(id),
  task_id TEXT NOT NULL,
  metric TEXT NOT NULL,                      -- round|level_up|gift_open|purchase
  progress INT NOT NULL DEFAULT 0,
  target INT NOT NULL,
  reward_sapphire INT NOT NULL,
  status TEXT NOT NULL DEFAULT 'to_finish',  -- to_finish|claim|finished
  jump_target TEXT NOT NULL DEFAULT 'home',  -- home|store
  day DATE NOT NULL DEFAULT CURRENT_DATE,
  PRIMARY KEY (user_id, task_id, day)
);

-- MEMBERSHIP & PAYMENTS
CREATE TABLE memberships (
  user_id BIGINT PRIMARY KEY REFERENCES users(id),
  tier TEXT NOT NULL DEFAULT 'none',         -- none|plus|ultra|expired
  provider TEXT,                             -- stripe|apple|google
  billing_cycle TEXT,                        -- weekly|monthly|yearly
  expire_time TIMESTAMPTZ,
  auto_renew BOOLEAN NOT NULL DEFAULT FALSE,
  last_tier TEXT, last_billing_cycle TEXT,
  pending_change JSONB,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE payment_products (
  id TEXT PRIMARY KEY,                       -- productId used by client
  kind TEXT NOT NULL CHECK (kind IN ('gems','subscription')),
  platform TEXT NOT NULL DEFAULT 'any',      -- android|ios|web|any
  title TEXT, description TEXT,
  gems_amount BIGINT,
  price_cents BIGINT, currency TEXT,
  tier TEXT, billing_cycle TEXT,
  active BOOLEAN NOT NULL DEFAULT TRUE,
  sort INT NOT NULL DEFAULT 0,
  metadata JSONB NOT NULL DEFAULT '{}'
);

CREATE TABLE payment_orders (
  id TEXT PRIMARY KEY,                       -- orderId returned to client
  user_id BIGINT NOT NULL REFERENCES users(id),
  product_id TEXT NOT NULL REFERENCES payment_products(id),
  client_request_id TEXT,
  country_code TEXT,
  amount_cents BIGINT, currency TEXT,
  status TEXT NOT NULL,                      -- created|pending|paid|failed|expired|refunded (client reads orderStatus)
  order_status TEXT,                         -- mirror field if client expects orderStatus
  pay_channel TEXT,                          -- google|apple|stripe/web
  external_order_id TEXT,                    -- Google orderId / Stripe session
  purchase_token TEXT, receipt TEXT, transaction_id TEXT, payload JSONB,
  checkout_url TEXT, return_url TEXT, fail_url TEXT,
  paid_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (user_id, client_request_id)
);

CREATE TABLE payment_events (                -- raw webhook / verification audit
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  provider TEXT NOT NULL,
  event_id TEXT UNIQUE,
  payload JSONB NOT NULL,
  processed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- CHARACTERS
CREATE TABLE characters (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  owner_id BIGINT REFERENCES users(id),      -- NULL for official/built-in characters
  name TEXT NOT NULL, identity TEXT, gender TEXT, age TEXT, height TEXT,
  profile TEXT, opening_message TEXT, background TEXT,
  tags JSONB NOT NULL DEFAULT '[]',
  image_url TEXT, avatar TEXT, cover TEXT,
  visibility TEXT NOT NULL DEFAULT 'public', -- public|private (client checks private)
  status TEXT,                               -- active|pending|rejected|deleted ...
  language TEXT DEFAULT 'en',
  heat INT NOT NULL DEFAULT 0,
  favorited_count INT NOT NULL DEFAULT 0,
  deleted_at TIMESTAMPTZ, delete_time BIGINT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE character_drafts (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  owner_id BIGINT NOT NULL REFERENCES users(id),
  payload JSONB NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (owner_id)
);
CREATE TABLE character_favorites (
  user_id BIGINT NOT NULL REFERENCES users(id),
  character_id BIGINT NOT NULL REFERENCES characters(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, character_id)
);
CREATE TABLE character_reports (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  reporter_id BIGINT REFERENCES users(id), character_id BIGINT REFERENCES characters(id),
  reason TEXT, content TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- CHAT
CREATE TABLE chats (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(id),
  character_id BIGINT NOT NULL REFERENCES characters(id),
  title TEXT, mode TEXT NOT NULL DEFAULT 'daily',
  pinned BOOLEAN NOT NULL DEFAULT FALSE,
  persona_id BIGINT,
  last_message_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  deleted_at TIMESTAMPTZ
);
CREATE TABLE messages (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  chat_id BIGINT NOT NULL REFERENCES chats(id),
  role TEXT NOT NULL,                        -- user|assistant|system
  content TEXT NOT NULL,
  client_request_id TEXT,                    -- idempotency for send/retry/continue
  selected_message_id BIGINT,                -- branch/parent pointer if client uses it
  inspiration_id TEXT,
  status TEXT NOT NULL DEFAULT 'complete',   -- streaming|complete|failed|deleted
  candidate_count INT NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (chat_id, client_request_id)
);
CREATE TABLE message_candidates (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  message_id BIGINT NOT NULL REFERENCES messages(id),
  candidate_index INT NOT NULL,
  content TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (message_id, candidate_index)
);
CREATE TABLE chat_personas (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(id),
  name TEXT NOT NULL, avatar_url TEXT, payload JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE chat_memory_configs (
  chat_id BIGINT PRIMARY KEY REFERENCES chats(id),
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  max_tokens INT NOT NULL DEFAULT 2000,
  global_policy TEXT, updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE custom_memories (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  chat_id BIGINT NOT NULL REFERENCES chats(id), user_id BIGINT NOT NULL REFERENCES users(id),
  content JSONB NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE memory_reels (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  chat_id BIGINT NOT NULL REFERENCES chats(id), user_id BIGINT NOT NULL REFERENCES users(id),
  status TEXT NOT NULL DEFAULT 'generating', -- generating|ready|locked|unlocked|failed
  media_url TEXT, cover_url TEXT, payload JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE chat_intimacy (
  chat_id BIGINT PRIMARY KEY REFERENCES chats(id),
  level INT NOT NULL DEFAULT 0, exp BIGINT NOT NULL DEFAULT 0,
  payload JSONB NOT NULL DEFAULT '{}', updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE chat_intimacy_gifts (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  chat_id BIGINT NOT NULL REFERENCES chats(id), completed_level INT NOT NULL,
  opened_at TIMESTAMPTZ, payload JSONB,
  UNIQUE (chat_id, completed_level)
);

-- NOTIFICATIONS & PUSH
CREATE TABLE notifications (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  title TEXT NOT NULL, body TEXT, image_url TEXT,
  action JSONB, category TEXT, published_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE notification_recipients (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,   -- recipientId sent to client
  notification_id BIGINT REFERENCES notifications(id),
  user_id BIGINT REFERENCES users(id),
  read_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE notification_preferences (
  user_id BIGINT NOT NULL REFERENCES users(id),
  category TEXT NOT NULL,                   -- productUpdates|eventsPromotions|announcements|...
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  PRIMARY KEY (user_id, category)
);
CREATE TABLE push_installations (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id BIGINT REFERENCES users(id),
  fid TEXT NOT NULL, registration_token TEXT, permission_state TEXT,
  platform TEXT NOT NULL DEFAULT 'android', active BOOLEAN NOT NULL DEFAULT TRUE,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE (fid)
);

-- INVITATIONS, SURVEYS, FEEDBACK, REPORTS, ATTRIBUTION
CREATE TABLE invitation_codes (
  code TEXT PRIMARY KEY, owner_id BIGINT REFERENCES users(id),
  max_uses INT, uses INT NOT NULL DEFAULT 0, expires_at TIMESTAMPTZ, active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE invitation_redemptions (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code TEXT REFERENCES invitation_codes(code), inviter_id BIGINT, invitee_id BIGINT UNIQUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE surveys (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, key TEXT UNIQUE, config JSONB NOT NULL,
  active BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE survey_responses (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  survey_id BIGINT REFERENCES surveys(id), user_id BIGINT REFERENCES users(id),
  answers JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE survey_actions (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id BIGINT REFERENCES users(id), survey_id BIGINT, action TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE feedback (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id BIGINT REFERENCES users(id), description TEXT, screenshot_urls JSONB NOT NULL DEFAULT '[]',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE content_reports (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  reporter_id BIGINT REFERENCES users(id), target_type TEXT, target_id TEXT, reason TEXT, detail TEXT,
  status TEXT NOT NULL DEFAULT 'open', created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE attribution_events (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id BIGINT REFERENCES users(id), action_name TEXT, action_time BIGINT,
  payload JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

Add indexes on `chats(user_id, pinned, last_message_at, id)`, `messages(chat_id, id)`, `messages(chat_id, created_at)`, `payment_orders(user_id, created_at)`, `notification_recipients(user_id, created_at)`, GIN on `characters.tags` if filtering. `[design]`

Snapshot fields on `AuthUser` (dailyCheckin/dailyTask/membership/pushPreferences/entitlements) are composed at read time from the tables above by `GET /api/user/detail` (or served from a materialized view). `[design]`

---

## 6. Domain implementation guides

### 6.1 Startup & remote config

- `GET /api/app/startup`: serve from config table/cache; include `blocked`, `blockReason`, `forceUpgrade`, `forceUpgradeReason`, `internalUser` (default false), `safeMode` (include it for clients; live server omitted it), `supportedLanguages`, `languageResources` with `bundle.url` (https CDN) and 64-hex `bundle.sha256`.
  - Publish language bundles as static JSON at `https://cdn.whispy.ai/whispy/i18n/<locale>/<sha256>.json`; checksum must match the URL hash. `[code]` URL pattern from probe; content format is the runtime ARB-like bundle expected by `RuntimeMessage` (`[unknown]` exact schema until l10n deep dive).
- `GET /api/common/v1/config`: serve `tags`, `chatModes` (with prices, `memoryFeeRate`, `replyLength`, `sort`), `membershipBenefits`, gem costs, `trackSwitchInfo`. Cache in Redis/CDN with short TTL; client fetches lazily. `[code]`

### 6.2 Characters & drafts

- Creation form payload is `CreateBotFormPayload` (see Batch 2 for exact field list). Persist as character + draft clear; return `characterId`, `status`, `visibility`; if `visibility == "private"`, client adds it to the "created character chat entry" list locally — still return the same fields.
- Draft get/save/clear operate on a single draft row per user (`hasDraft`, `draft{draftId, updateTime, ...}`, `cleared`).
- Uploads: accept multipart `fileName`, strip metadata (EXIF), re-encode to safe image format, store immutable on object storage, return CDN URL + moderation status (`as`). Client tolerates `pending`/`pass` and handles `reject`/`error`.
- `character/detail`: include all fields listed in endpoint index; set `favorited` relative to current user (if authenticated); `canStartConversation` + `unavailableReason` for deleted/blocked/owned-private characters.
- `profileSetupRequired` handled on `/api/user/profile/update`.
- Favorites: idempotent favorite/unfavorite returning the current `favorited` state; lists with cursor + total + hasMore. `[design]`

### 6.3 Chat & AI orchestration

**Chat lifecycle**

1. `POST /api/chat/start {characterId, createNew}`: if `createNew=false` and an existing non-deleted chat with that character exists, resume it; otherwise create. Return session detail including chat id, messages page (or empty), mode, model/memory config, persona etc. as expected by `FormalChatMapper.startResultFromResponse` (Batch 2).
2. `GET /api/chat/list`: cursor-paginated tabs (pinned first then `last_message_at desc`), including character summary and last message preview as mapped by `ChatTabMapper`.
3. `pin`, `delete` (soft delete; idempotent), `reset` (clear messages + create fresh session; return detail), `mode/select {mode}` (validate against config modes; note client sends only `mode`, so apply to current user's active/selected chat or store as default mode if no chat context — verify with real traffic or make the request body accept optional `chatId` for forward compatibility). `[inferred]`/`[design]`
4. `enter-actions {chatId}`: compute available quick actions for the composer (e.g. continue, inspiration, etc.) per `FormalChatMapper.enterActionsFromResponse`.
5. `intimacy/detail {chatId}` and `intimacy/open-gift {chatId, completedLevel}`: return stage/level progress and gift payload; opening a gift must be idempotent per `(chat, level)`.

**Message sending / SSE**

- **Idempotency:** `clientRequestId` is the client's idempotency key. If a message/request with the same `(chatId, clientRequestId)` already exists, replay/attach to the existing result instead of charging or generating twice. `[design]`
- `POST /api/message/completion-stream` body: `chatId`, `content`, `clientRequestId`, `isRetry`, optional `inspirationId`, optional `selectedMessageId`.
  1. Validate session/chat ownership/content length/moderation; validate mode/pricing; check balance (red gems first? see wallet rules) or free entitlement; reserve gems atomically via ledger with idempotency key.
  2. Persist user message + placeholder assistant message (status streaming).
  3. Stream SSE events with incremental text deltas + metadata; persist final content at completion; refund reserved gems if generation fails or is cancelled before any output per policy. `[design]`
- `continue-stream {chatId, clientRequestId, selectedMessageId?}`: extend the latest/selected assistant message.
- `retry-stream {chatId, clientRequestId}`: retry the last failed generation without duplicating the user message.
- `regenerate-stream {messageId, candidateIndex}`: regenerate a candidate variant; store under `message_candidates`, return stream; charge per regenerate policy (free entitlement `dailyFreeRegenerateLimit` or gems).
- `edit {messageId, selectedMessageId?, content}` and `delete {messageId, selectedMessageId?}`: update/soft-delete message; enforce ownership; return updated message/branch state.
- `history {chatId, cursor?, pageSize?, direction?, anchorMessageId?}`: implement cursor for older/newer and `around` anchored at a physical message; reject `around` with no anchor or with cursor (client validates the same rule). `[code]`
- `search {chatId, keyword, cursor?, pageSize?}`: case-insensitive full-text/ILIKE search with pagination.

**Inspiration, inner thought, memory**

- `inspiration/generate` JSON endpoint: returns generated suggestions; consumes free inspiration entitlement (`inspirationFreeRemaining`) first else `inspirationGenerateCostGems` (config, live 4); returns `inspirationId` used later in completion-stream. Idempotent on `(user, clientRequestId)`.
- `inner-thought/unlock` SSE: streams the hidden inner thought of a message; charges `innerThoughtCostGems` (config, live 2) or free entitlement.
- `memory/config/detail`, `preview`, `save`: per-chat memory enabled/maxTokens/global policy; preview estimates token usage; `applyAll` applies to all user's chats (or all chats of that character `[inferred]`). `memoryFeeRate` from chat mode config may scale cost.
- `custom-memory/detail`/`save`: per-chat custom memory entries; save validates text; mapper failure codes `5000`/`5001` indicate business rejection reasons (see Batch 2 `custom_memory_mapper.dart`).
- `memory-reel`: list/create transitions (generating → ready/failed); `unlock` charges `memoryReelGenerateCostGems` (live 100) or free entitlement; `retry` re-enqueues a failed reel; worker produces media, stores to CDN, updates status. Client polls via list/detail and app shell shows queued completion notifications. `[code]` names/params; `[design]` worker.
- **Pricing source of truth:** chat mode price `price.gems` per `price.unit` (live: immersive 12/msg, story 8/msg, companion 8/msg, daily 4/msg) + `memoryFeeRate`; membership may grant lower/zero costs/free limits per `membershipBenefits`. `[probed]` config + `[design]` billing logic.

**Personas:** CRUD in `chat_personas`; select per chat; upload-image like other uploads; list returns personas mapped by `ChatPersonaMapper`. Persona text injects into prompt/context. `[code]` endpoints; `[design]` prompt use.

**LLM calls:** use a provider abstraction; build prompt from character profile, persona, chat mode, memory config, recent history within `maxTokens`, custom memory, selected branch; stream tokens; moderate input/output; never expose provider keys to client. `[design]`

### 6.4 Wallet, gems & entitlements

- Two main currencies: **red gems** and **blue gems**; legacy `gems` mirrors red gems; `freeAsset` legacy int; `freeEntitlements` daily free actions.
- Keep `wallets` as cached balances + append-only `gem_ledger`; all debits/credits inside DB transactions with idempotency keys and non-negative checks.
- Blue gems may expire (`blueExpireDays`, `blueExpireDays` on claim responses, `blueExpireDays` in check-in/daily task); store `expires_at` on credits and expire via job. `[code]` field names; specifics `[inferred]`.
- Daily check-in: 7-day/cycle reward table (`rewards[]{day,amount,claimed}`), claim once per server UTC day (`serverUtcDay`), `canClaim`, `autoShow`, `rewardMultiplier` (membership multiplier) from config; return refreshed `dailyCheckin` + balances. `[code]`
- Daily tasks: track metrics (`round`, `level_up`, `gift_open`, `purchase`), progress, status `to_finish|claim|finished`, claim reward (`rewardSapphire` → blue gems), `jumpTarget` home/store. `[code]`

### 6.5 Payments & membership

**Gem packs (paywall)**

- `GET /api/payment/products` → product catalog (include Android product IDs and display prices/amounts as mapped by `PaymentProductCatalog.fromJson` — exact fields in Batch 5).
- `POST /api/payment/order/create {productId, clientRequestId, countryCode}` → create pending `payment_orders` row. Response `PaymentOrder.fromJson` reads: `productId`, `iapId`, `platformProductId`, `payInfo{obfuscatedAccountId, obfuscatedProfileId}`, `orderId`, `payChannel`, `createTime`. Idempotent on `(user, clientRequestId)`.
- Client purchases via Play Billing/StoreKit; then `POST /api/payment/google/receipt/verify` or `/api/payment/apple/receipt/verify`.
  - Google: verify `purchaseToken` with Google Play Developer API `purchases.products.get` (or subscriptionsv2 for membership); validate `packageName` = app id, product ID matches order, purchase state = purchased, not already consumed/refunded by another account (store Google order id / token hash); grant gems once (idempotent via ledger key).
  - Apple: validate `receipt`/`payload`/`transactionId` with App Store Server API / `verifyReceipt`; validate bundle id, product id, transaction id uniqueness; grant.
  - Return verification object parsed by `PaymentVerification.fromJson`: `orderId`, `productId`, `orderStatus`, `status`, `deliverStatus`. (Membership verification separately parses `accepted`, `orderId`, `changeRequestId`, `status`.) `[code]`
- `GET /api/payment/order/status?orderId=` → status object (`orderStatus` etc.); client polls until paid/failed/expired.
- **Web payment (Stripe):** `POST /api/web/payment/order/create` body `{source:"app_third", appType:"wap", os:"web", productId, clientRequestId, returnUrl, failUrl, countryCode}` → create Stripe Checkout Session and return `WebPaymentOrder` with keys read by the client: `orderId`, `productId`, `checkOutUrl` (note capital O), `status`, `orderStatus`, `payChannel`, `currencyType`, `payPriceMicro`, `createTime`. The checkout link must originate from an accepted origin (`https://link.whispy.ai` `/jump` or Stripe's `https://checkout.stripe.com/...`); client opens it and polls `GET /api/web/payment/order/status?orderId=...&os=web` → `{status, orderStatus}`. Stripe webhook confirms payment → mark paid → grant gems. `[code]` request/response fields + origin config; `[inferred]`/`[design]` Stripe specifics.

**Membership subscriptions**

- `GET /api/payment/subscription/products` → subscription product catalog (plus/ultra, cycles, platform product ids).
- `POST /api/membership/order/create` body `MembershipOperationRequest {productId, countryCode, bundleId, clientRequestId}` → create operation and return `MembershipPurchaseOperation` (`statusCheckMode`, `orderId`, `productId`, `platformProductId`, `iapId`, `payInfo{platformProductId, appAccountToken, obfuscatedAccountId, obfuscatedProfileId, replacementMode}`, `payChannel`, `createTime`). The `payInfo` fields are exactly what the client passes into StoreKit/Play Billing (obfuscated account/profile IDs, replacement mode for plan changes). `[code]`
- After store purchase, client calls `POST /api/payment/google/receipt/verify` (with `purchaseToken`, `packageName`, `googleOrderId`, `obfuscatedAccountId`, `obfuscatedProfileId`, `productId`) or `POST /api/payment/apple/receipt/verify` (`receipt`, `payload`, `transactionId`), and may include `orderId`/`changeRequestId` via `MembershipVerificationReference`. Verify with store APIs, update `memberships` + ledger grants, return `{accepted, orderId, changeRequestId, status}` (`MembershipVerification.fromJson`).
- `POST /api/membership/change` → `MembershipChangeOperation` (upgrade/downgrade; `changeType`, `effectivePolicy`, `pendingEffectiveTime`, current/target plan & cycle, payChannel, payInfo). Used for plan switching; store pending change snapshot in `memberships.pending_change`.
- `GET /api/payment/order/status?orderId=` → membership order status (`orderStatus`).
- Server should also consume Google Real-time Developer Notifications / Apple App Store Server Notifications / Stripe webhooks to renew/expire/cancel memberships independent of client polling. `[design]`
- Membership benefits shown in config (`membershipBenefits`) and consumed by limits checks (persona count, memory limits, daily free inspiration/regenerate, pinned characters, monthly gems grant, check-in multiplier). `[probed]` config + `[design]` enforcement.

### 6.6 Notifications & push

- `notification/summary`: unread counts / badge info (see `notification_mapper.dart` for exact fields, Batch 6).
- `notification/list {pageSize, cursor}`: paginated recipient notifications newest first.
- `notification/detail {recipientId}`: mark read and return full content + action payload.
- `notification/preference/update {category, enabled}`: upsert preference; categories align with `UserPushPreferences` and/or server categories; included in `AuthUser.pushPreferences` on next detail fetch.
- `installation/sync {fid, registrationToken, permissionState}`: upsert push installation; associate with current user if logged in; token rotation updates row.
- `installation/unbind {fid}`: mark inactive / detach user (client calls around logout/account switches). `[code]` payloads.
- Push dispatcher: FCM (Android; APNs via FCM or direct for iOS) with data payload routing to `/chat/system-notifications/:recipientId`, chats, memory reels, etc. Background handler and pending-route logic live in the client. `[design]`

### 6.7 Invitations, surveys, feedback, reports

- **Invitations:** `GET /api/invitation/detail` returns user's invite code, stats, reward rules (mapper `InvitationMapper`); `POST /api/invitation/redeem {invitationCode}` validates code (not self, active, not expired, not already used by invitee; error messages in l10n: `invitationErrorExpired`, `invitationErrorIneligible`, `invitationErrorAlreadyUsed`, `invitationErrorSelf`, `invitationErrorInvalid` — use business error codes/messages so client can map; exact errNo mapping `[unknown]`). `[code]` l10n keys; `[design]` error mapping.
- **Surveys:** `check` returns whether a survey is due/eligible + questionnaire; `submit {answers}` stores response; `action {action}` logs dismiss/snooze/open actions. Client questionnaire controller drives state locally. `[code]` endpoints; schema details Batch 6.
- **Feedback:** `upload/image` multipart `file` → `imageUrl`; `feedback/submit {description, screenshotUrls}` → `feedbackId`. `[code]`
- **Reports:** `character/report {characterId, reason, content}` → `reported`; `report {targetType, targetId, reason, detail}` → `data.reported` required. Store in `content_reports`/`character_reports`; moderation queue. `[code]`

### 6.8 Media uploads

Accept only images/videos matching client picker/cropper outputs; enforce size limits; strip EXIF; convert to web-friendly formats; virus scan; store with random keys; return CDN URL. For avatar/character/persona uploads return moderation `as` status (`pass` normally; `pending` if async review; `reject`/`error` for failures). `[design]`

### 6.9 Attribution & internal analytics

- `POST /api/track/report`: accept attribution reports with `actionName`, `actionTime`, `osVersion`, IDs (`afId`, `appInstanceId`, `anonId`, `firebaseId`, `gaid`/`gaId`, `idfa`, `idfv`), `extraFields`; log to `attribution_events`; never fail hard if no IDs (client handles missing required ids itself). `[code]`
- Optional `autotrack.whispy.ai/log/whispy_app` collector to receive `dreamie_sdk` internal analytics batches; if omitted, the client still works (events dropped/retried), but full parity requires the collector. `[code]` endpoint exists; payload schema in Batch 8.
- Cloudflare `request-id`, structured logs, metrics (latency/error rate per endpoint), traces; alert on `errNo` spikes, payment verification failures, SSE disconnects. `[design]`

---

## 7. Security, privacy & compliance

- TLS everywhere; HSTS; Cloudflare/WAF; rate limits on auth (`sendemailcode`, login), AI endpoints, uploads, reports; global per-session/IP limits.
- Session tokens: 256-bit random, stored hashed; HttpOnly/Secure/SameSite cookie; sliding expiry; revocation list on logout/delete.
- OAuth verification: verify Google/Apple signatures, `aud`, `iss`, `exp`, nonce; do not trust client-provided email/name.
- IAP/Stripe: verify server-side with official APIs; enforce one-time grant per transaction id/token; handle refunds/chargebacks/revocations; never rely on client amount.
- Input validation and size limits for all text/JSON; sanitise uploads; moderate characters, chat content, memory reels, reports.
- Age assurance / minors: client has age-assurance bootstrap (`bootstrap/age_assurance/age_assurance_home_trigger.dart`, likely for regional compliance); server may need age gate/minor restrictions (`[unknown]` server rules).
- Privacy: store minimal PII; support account deletion (`account/delete` should revoke sessions, delete/anonymise personal data, cancel subscriptions where required); honour data export/deletion laws; encrypt sensitive columns; restrict internal analytics access.
- Secrets: keep all server keys out of the client; use the extracted client keys only for their client-side SDKs.

---

## 8. Compatibility checklist (acceptance tests)

1. `GET /api/app/startup` with client common params returns envelope + all startup fields; check the client's startup gate + language runtime accept it (e.g. 20 languages, sha256 64-hex).
2. `GET /api/common/v1/config` passes strict chat-mode parser (required `key`, prices, sort, etc.).
3. `POST /session/submit/sendemailcode` (form-encoded) → OTP received; `emaillogin` (form) returns `session` + `isNewUser`; `GET /api/user/detail` with `Cookie: session=...` returns `AuthUser` with `uid` integer.
4. Unauthenticated `/api/user/detail` returns `{"errNo":4001,"errMsg":"unauthorized","data":{}}` (HTTP 200) and the client logs out/clears `auth.session`.
5. OAuth conflict scenario returns `2031` with `loginNotice`,`email`,`lastLoginMethod`; client shows conflict dialog.
6. Logout clears local session and server rejects the old token with `4001`.
7. Home feed, search, chat list return the exact list wrapper fields (`list`, `cursor`, `hasMore`, etc.) the mappers require.
8. Character create returns `characterId` + `status` + `visibility`; detail returns all keys read by `CharacterProfileDetail` parser; private visibility handled.
9. Chat `start` → `completion-stream` emits valid SSE frames parsed by `SseFrameParser` and completes; `retry`, `continue`, `regenerate`, `inner-thought/unlock` also stream; JSON business error on auth failure is parsed correctly.
10. Memory config, custom memory, memory reels, personas CRUD round-trip through client mappers without validation errors.
11. Payment: product catalog → order create → purchase simulation → receipt verify grants gems once; duplicate verify is idempotent; order status polling reaches paid; Stripe web link flow polls to paid.
12. Membership: subscription catalog → order create returns `payInfo` → verify returns `{accepted,...}` → membership snapshot updates (`tier`, `provider`, `billingCycle`, `expireTime`, `autoRenew`).
13. Notifications list/detail/preferences + push installation sync/unbind; invitation detail/redeem; survey check/submit/action; feedback submit + image upload; reports.
14. All responses include `errNo/errMsg/data`; all POSTs accept common params merged into JSON/form/multipart bodies.

---

## 9. Suggested delivery roadmap

| Phase | Scope | Outcome |
|---|---|---|
| 0. Skeleton | Envelope, common-params middleware, session auth, error codes, Postgres migrations, OpenAPI, seed config | Startup + config + auth skeleton works |
| 1. Identity & profile | Passport (email OTP mock + Google/Apple verifiers), `user/detail`, `profile/update`, account delete, daily config/check-in/tasks, uploads | Login + ME page + profile setup pass |
| 2. Catalog | Home feed, search, character detail/create/update/delete/drafts/favorites, reports | Home, search, character creation/editing pass |
| 3. Chat core | Chat lifecycle, message history/search/edit/delete, SSE completion with a stub LLM, chat modes, inspiration, persona, memory config/custom memory | Formal chat screen end-to-end (text) |
| 4. Economy | Wallet ledger, gem costs, memberships, product catalogs, IAP verification (Google/Apple test), order status, web Stripe checkout, membership order/change, webhooks | Paywall + membership pass against test store accounts |
| 5. Engagement | Notifications, push sync/dispatch, invitation, survey, feedback, memory reel worker, intimacy | Full feature coverage |
| 6. Hardening | Moderation, rate limits, observability, load tests, security review, deletion/export, localization CDN | Production readiness |
