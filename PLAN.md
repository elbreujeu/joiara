# joiara — Rewrite Plan

Draft plan for rebuilding the app documented in `docs_app_to_copy/` (originally "Whispy AI", a Flutter/Dart mobile app) as:

- **Backend:** Python + FastAPI in `backend/`
- **Frontend:** installable PWA written in plain TypeScript
- **Database:** SQLite + a `.sql` schema file for now, behind an abstraction so it can move to Postgres later
- **LLM:** any OpenAI-compatible endpoint; default `https://api.deepseek.com`, model `deepseek-flash`, API key supplied later

This is a proposal. Sections marked **[confirm]** need your answer; a consolidated question list is at the end.

## Confirmed decisions (from user answers)

1. Clean `/api/v1` API, not Whispy wire-compatible.
2. Keep **memory reels** in the schema/API/UI, but generation is a **placeholder** for now (stub media/status); real generation implemented later.
3. **Stripe** for payments/membership, with **dev mock keys** when Stripe keys are absent.
4. Auth: **email OTP + Google web OAuth + Apple web OAuth + passwords**.
5. Email: **dev logs OTP**; production uses **SMTP via env**.
6. DB: **SQLite + `.sql` schema**, SQLAlchemy async, integer IDs, ISO-8601 UTC timestamps, easy future Postgres swap.
7. LLM prompts designed by us; **romantic/NSFW allowed**; mirror user language; inner thought lazy.
8. **LLM raw request + raw answer saved as files** under `data/requests/` with two-level subfolders; DB stores only metadata (user, tokens in/out, model, kind, status, latency, IP/UA, file path). Exact subfolder layout to confirm.
9. Audit events in DB (significant events with IP/UA/request id/cuid/locale/metadata) + structured logs for ordinary HTTP requests.
10. **Stub LLM** mode when `LLM_API_KEY` is empty; stub calls logged too.
11. Frontend: plain TypeScript + Vite + vanilla DOM/CSS, no framework. Offline shell + cached reads only (no queued sends). In-app notifications first, Web Push optional in Phase 5.
12. Branding defaults accepted; placeholder images for sample characters (user will AI-generate real ones later); mobile-first dark warm theme; English with i18n framework ready.
13. Original chat prices/costs kept; sensible defaults for unspecified economy values; sample official characters seeded.
14. Admin API + minimal `/admin` page behind `ADMIN_TOKEN` + CLI seed script.
15. Deployment: **Docker Compose + Caddy**, kept simple for an initial **cloudflared** tunnel deploy (configurable `PUBLIC_BASE_URL`, trusted proxy/Cloudflare header handling, no hardcoded domain).
16. Account deletion: anonymize/soft-delete, revoke sessions, keep audit/LLM logs linked to internal id.
17. Tests/CI: pytest + vitest + core Playwright smoke tests + GitHub Actions-ready config.

---

## 1. Goals and non-goals

### Goals

- Recreate the product's features and flows for the web: startup gate, auth, home feed, search, character creation/editing, character profiles, chats with streaming AI replies, inspiration, inner thought, intimacy, personas, memory, wallet/daily rewards, payments/membership (web-appropriate), invitations, notifications, feedback, reports, settings.
- Keep all business rules that matter to users (chat modes, gem costs, free entitlements, idempotency of sends/purchases, cursor pagination, streaming responses).
- Log **every LLM request** against an account, including the full request/response, status, token usage, latency, and caller IP/user-agent.
- Log security-relevant user activity with IP and request context (account creation, logins, OTP requests, profile changes, deletion, etc.).
- Keep the backend structured for a future DB swap (SQLite → Postgres) and file-storage swap (local disk → S3-compatible).

### Non-goals / intentionally changed

The original is an Android Flutter app. A PWA cannot and should not copy mobile-only plumbing. Unless you say otherwise, we will **not** reproduce:

| Original thing | Why dropped / replaced |
|---|---|
| DoH (`httpdns.whispy.ai`, Cloudflare DNS) client bootstrap | Mobile networking workaround; browsers use normal DNS/HTTPS. |
| Two-host split (`api.whispy.ai` / `passport.whispy.ai`) | One FastAPI service with `/api/v1/*`; `/session/*` split is unnecessary for a new client. |
| Whispy JSON envelope + common-params merging (`errNo/errMsg/data`, `appId`, `cuid`, `vc`, ...) | Clean REST API is better for a new PWA. Can keep envelope only if you explicitly need wire compatibility with the old APK (not planned). |
| Legacy field aliases (`gems`/`redGems`, `freeAsset`, `freeEntitlements`, `data.ta`, etc.) | Keep clean domain fields only. |
| Mobile IAP (Google Play Billing, App Store receipts, `payInfo` obfuscation fields) | Replaced by web checkout (Stripe) and/or dev credits. |
| Firebase Messaging installation sync/unbind | Replaced by Web Push (optional) + in-app notifications. |
| Google/Apple native SDK ID-token login | Replaced by web OAuth (OIDC redirect) or email OTP; native SDK endpoints dropped. |
| `dreamie_sdk`, Firebase Analytics/Crashlytics, AppsFlyer, Facebook SDK, Clarity, `/api/track/report`, `autotrack.whispy.ai` | Third-party/mobile analytics stack. Replaced by server-side audit logs and optional minimal first-party events. |
| Hybrid WebView activities + JS bridge + `pageMap.json` | Not needed in a PWA; activity cards link to normal pages or external URLs. |
| Native deep-link aliases (`/native/*`) | PWA routes are already URLs. |
| Age-assurance placeholder | No protocol was recoverable; drop unless you need an age gate for compliance. |
| Remote language packs downloaded from CDN with SHA-256 hot-swap | Overkill for PWA; use normal static i18n dictionaries bundled with the app. |
| Survey store-review link pointing at Play Store / App Store | Store-specific; survey itself can stay or be dropped. |
| `internalUser`, `safeMode`, `minorExperimentHit`, `trackSwitchInfo` | Mobile remote-config leftovers; drop unless needed. |
| Ambiguous `POST /api/chat/mode/select {mode}` without chat id | Replace with `PATCH /api/v1/chats/{id}` with explicit chat id. |

**Kept and adapted (proposed default):**

- Auth (email OTP; optional Google OAuth), sessions, profile setup, account delete.
- Home feed, search, activity cards (as simple links).
- Character create/edit/delete, drafts, image upload, favorites, profile, reports.
- Chat list/tabs, pinned/delete/reset, SSE streaming, continue/retry/regenerate, edit/delete/search/history, candidates.
- Chat modes and per-message gem pricing, free entitlements, wallet ledger.
- Inspiration (3 suggestions), inner thought unlock, intimacy detail/gifts, chat personas, memory config, custom memory.
- Memory reels **if confirmed**; otherwise drop the video-generation pipeline and treat it as a simple text/image "memory card" or omit it.
- Daily check-in and daily tasks.
- Gem packs + membership via Stripe Checkout (or dev/mock if preferred); product catalogs; order status; idempotent delivery.
- Invitations, in-app notifications, notification preferences, feedback + screenshot upload, content reports.
- Surveys **if confirmed**.
- Settings, legal links, locale selection (limited to languages we actually provide copy for).
- Admin: minimal admin API/CLI to manage config, characters, notifications, users, audit logs, LLM logs.

---

## 2. Proposed architecture

```
joiara/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app, middleware, routers, static uploads
│   │   ├── config.py                # pydantic-settings from .env
│   │   ├── db/
│   │   │   ├── schema.sql           # canonical schema (SQLite now, portable SQL)
│   │   │   ├── migrate.py           # applies .sql files, tracks schema_migrations
│   │   │   └── session.py           # engine/session factory/repository helpers
│   │   ├── core/
│   │   │   ├── security.py          # session tokens, hashing, CSRF/origin checks
│   │   │   ├── deps.py              # auth dependencies, admin guard, client IP
│   │   │   ├── errors.py            # typed API errors -> JSON responses
│   │   │   └── ratelimit.py         # simple DB/in-memory rate limits
│   │   ├── models/                  # typed row/domain models
│   │   ├── schemas/                 # pydantic request/response models
│   │   ├── repositories/            # DB access isolated per aggregate
│   │   ├── services/
│   │   │   ├── auth.py              # OTP, sessions, OAuth, account lifecycle
│   │   │   ├── audit.py             # audit event writer (IP, UA, request id, metadata)
│   │   │   ├── llm.py               # OpenAI-compatible client + logging gateway
│   │   │   ├── prompts.py           # character/inspiration/inner-thought/memory prompts
│   │   │   ├── chat.py              # chat state machine, streaming, pricing, idempotency
│   │   │   ├── economy.py           # wallets, gem ledger, free entitlements, check-in/tasks
│   │   │   ├── characters.py        # CRUD, drafts, feed/search, favorites, uploads
│   │   │   ├── payments.py          # Stripe checkout/webhooks, orders, membership
│   │   │   ├── notifications.py     # in-app notifications, Web Push
│   │   │   ├── moderation.py        # input checks / reports
│   │   │   └── storage.py           # local file storage interface (swap to S3 later)
│   │   ├── routers/                 # /api/v1/* route modules
│   │   └── seeds/                   # seed config, sample characters, products
│   ├── tests/                       # pytest + httpx integration tests
│   ├── uploads/                     # local media storage (gitignored)
│   ├── .env.example
│   ├── requirements.txt (or pyproject.toml)
│   └── README.md
├── frontend/
│   ├── index.html
│   ├── public/                      # icons, manifest assets, offline fallback
│   ├── src/
│   │   ├── main.ts
│   │   ├── app.ts                   # shell, router, guards, boot sequence
│   │   ├── api/
│   │   │   ├── client.ts            # fetch wrapper, JSON errors, credentials: include
│   │   │   └── sse.ts               # POST-SSE stream parser + abort/recovery
│   │   ├── core/
│   │   │   ├── store.ts             # tiny reactive state store
│   │   │   ├── router.ts            # History API router
│   │   │   ├── storage.ts           # IndexedDB/localStorage caches
│   │   │   ├── i18n.ts              # dictionaries + t()
│   │   │   ├── dom.ts               # safe DOM helpers, no innerHTML on user text
│   │   │   └── media.ts             # pick/crop/compress/upload images
│   │   ├── features/                # auth, home, search, characters, chat, profile,
│   │   │                            # wallet, paywall, membership, invitation,
│   │   │                            # notifications, settings, feedback, ...
│   │   ├── ui/                      # layout, bottom tabs, modals, toasts, inputs
│   │   └── styles/                  # CSS variables, responsive mobile-first styles
│   ├── sw.ts                        # service worker: shell cache, runtime cache, push
│   ├── manifest.webmanifest
│   ├── package.json
│   ├── tsconfig.json
│   └── vite.config.ts
├── docs_app_to_copy/                # original reverse-engineering docs (reference only)
├── PLAN.md
└── docker-compose.yml (optional)
```

### Backend stack

- Python 3.12 (repo already has `venv/`), FastAPI, Uvicorn, Pydantic v2, pydantic-settings.
- HTTP client for LLM/Stripe/OAuth: `httpx` (async, streaming).
- Passwordless auth, so no password hashing needed; session tokens stored as SHA-256 hashes.
- Images: Pillow for validation/re-encode/strip EXIF.
- Email: pluggable mailer; dev mailer writes OTP to console/DB; SMTP config for production.
- Tests: pytest, pytest-asyncio, httpx ASGI transport.
- Config via `.env` / environment variables; `.env.example` documents everything:
  `DATABASE_PATH`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL=deepseek-flash`, `SESSION_TTL_DAYS`,
  `TRUSTED_PROXY_IPS`, `SMTP_*`, `STRIPE_*`, `VAPID_*`, `ADMIN_TOKEN`, `DEV_SHOW_OTP`.

### Database decision (proposed)

SQLite for now with a single canonical `backend/app/db/schema.sql` plus small migration files. To keep the future Postgres move easy:

- Use SQLAlchemy 2.0 async (Core/ORM) or a small query layer; avoid SQLite-only SQL features.
- Store timestamps as UTC ISO-8601 text (`TEXT`) / or integer epoch; API emits ISO-8601 UTC strings. (Postgres later uses `TIMESTAMPTZ`.)
- Store booleans as integers in SQLite, map in the model layer.
- All queries live in repositories, not routers/services.
- JSON blobs stored as `TEXT` JSON in SQLite (mapped to `JSONB` in Postgres later).
- IDs: integer autoincrement (`INTEGER PRIMARY KEY AUTOINCREMENT`, later `BIGINT GENERATED ALWAYS AS IDENTITY`) — simple and stable; can switch to UUIDs if you prefer non-enumerable IDs.

---

## 3. Backend design

### 3.1 API conventions

- Base path `/api/v1`. JSON bodies, UTF-8.
- Auth via `HttpOnly; Secure; SameSite=Lax` cookie named `session` (opaque 256-bit token; hash stored in DB). `Secure` omitted only for local HTTP dev.
- All state-changing cookie-authenticated requests validate `Origin`/`Referer` against configured frontend origin (CSRF defence); optional CSRF token if cross-site deploy.
- Errors: consistent JSON `{ "error": { "code": "string_code", "message": "human message", "fields": {...}? } }` with proper HTTP status (400/401/403/404/409/410/422/429/500). Auth failures use 401 `code: "unauthorized"`.
- Pagination: cursor-based `?cursor=&limit=`; response `{ items, nextCursor, hasMore, total? }`.
- SSE endpoints use `POST` + `fetch` stream (EventSource only does GET). Frames:
  ```
  event: start
  data: {"clientRequestId":"...","userMessage":{...},"assistantMessageId":123}

  event: delta
  data: {"index":0,"content":"..."}

  event: done
  data: {"message":{...},"stats":{...},"wallet":{...},"actions":[...]}

  event: error
  data: {"code":"insufficient_gems","message":"..."}
  ```
  Pre-stream failures (auth, validation, insufficient gems) return normal JSON error instead of SSE. Heartbeat comments every ~15s; cancel upstream LLM call on client disconnect.
- `X-Request-Id` response header; request ids generated from client or server.

### 3.2 Proposed endpoint map (clean re-design)

**Public / config**
- `GET /api/v1/health`
- `GET /api/v1/startup` — `{ blocked, blockReason, forceUpgrade, forceUpgradeReason, supportedLanguages }` (no language-pack CDN; no `internalUser`/`safeMode` unless needed)
- `GET /api/v1/config` — tags, chat modes (`key,title,subtitle,price,memoryFeeRate,replyLength,sort`), gem costs (`innerThought`, `inspiration`, `memoryReel`), membership benefits, feature flags

**Auth**
- `POST /api/v1/auth/email/request-code` `{ email }` → generic success; rate-limited; creates OTP
- `POST /api/v1/auth/email/login` `{ email, code, invitationCode? }` → `{ user, isNewUser }` + session cookie
- `POST /api/v1/auth/oauth/{provider}/start` / `GET /api/v1/auth/oauth/{provider}/callback` — if Google/Apple web OAuth confirmed
- `POST /api/v1/auth/logout`
- `GET /api/v1/me` — full user snapshot (profile, wallet, membership, daily state, entitlements, push prefs)
- `PATCH /api/v1/me` — profile fields + language + completeProfileSetup + invitationCode
- `POST /api/v1/me/avatar` — multipart image upload (`file` or `fileName`; choose `file`, document it)
- `POST /api/v1/me/delete` — `{ confirm: true }` → `{ deleted: true }`

**Economy / rewards**
- `GET /api/v1/me/config` — feature flags (daily check-in enabled)
- `POST /api/v1/me/checkin/claim` → updated check-in + balances
- `POST /api/v1/me/tasks/{taskId}/claim` → task result + balance
- `GET /api/v1/wallet/ledger` (optional history for UI/audit)

**Home / search / characters**
- `GET /api/v1/feed?cursor=` → `{ items, nextCursor, hasMore, empty, activityCards }`
- `GET /api/v1/search?q=&sid=&cursor=` → `{ items, sid, nextCursor, hasMore, empty, total }` (server keeps `sid` search session)
- `GET /api/v1/characters/{id}`
- `POST /api/v1/characters`
- `PATCH /api/v1/characters/{id}`
- `DELETE /api/v1/characters/{id}`
- `GET /api/v1/characters/draft`, `PUT /api/v1/characters/draft`, `DELETE /api/v1/characters/draft`
- `POST /api/v1/characters/upload-image`
- `POST /api/v1/characters/{id}/favorite`, `DELETE /api/v1/characters/{id}/favorite`
- `GET /api/v1/me/characters`, `GET /api/v1/me/favorites`
- `POST /api/v1/reports` `{ targetType, targetId, reason, detail }` (covers character + chat/message/whisper reports)

**Chats**
- `POST /api/v1/chats` `{ characterId, createNew }` → chat detail + messages
- `GET /api/v1/chats?cursor=` → conversation list
- `GET /api/v1/chats/{id}`
- `PATCH /api/v1/chats/{id}` — pin/rename/mode (`pinned`, `mode`, ...)
- `DELETE /api/v1/chats/{id}`
- `POST /api/v1/chats/{id}/reset`
- `POST /api/v1/chats/{id}/enter-actions`
- `GET /api/v1/chats/{id}/messages?cursor=&direction=&anchor=` 
- `GET /api/v1/chats/{id}/messages/search?q=&cursor=`
- `PATCH /api/v1/messages/{id}`, `DELETE /api/v1/messages/{id}`
- `POST /api/v1/chats/{id}/messages/stream` — send message, SSE (`clientRequestId`, `content`, `isRetry`, `inspirationId?`, `selectedMessageId?`)
- `POST /api/v1/messages/{id}/continue/stream`
- `POST /api/v1/chats/{id}/retry/stream`
- `POST /api/v1/messages/{id}/regenerate/stream` `{ candidateIndex }`
- `POST /api/v1/messages/{id}/inner-thought/stream`
- `POST /api/v1/chats/{id}/inspiration` (JSON; exactly 3 items; idempotent on `clientRequestId`)
- `GET /api/v1/chats/{id}/intimacy`, `POST /api/v1/chats/{id}/intimacy/gifts/{level}/open`
- `GET /api/v1/chats/{id}/memory`, `POST /api/v1/chats/{id}/memory/preview`, `PUT /api/v1/chats/{id}/memory`
- `GET /api/v1/chats/{id}/custom-memory`, `PUT /api/v1/chats/{id}/custom-memory`
- `GET /api/v1/chats/{id}/memory-reels`, `GET /api/v1/memory-reels/{id}`, `POST /api/v1/memory-reels/{id}/unlock`, `POST /api/v1/memory-reels/{id}/retry` (if kept)
- `GET/POST/DELETE /api/v1/personas`, `PUT /api/v1/personas/{id}`, `POST /api/v1/personas/upload-image`, `POST /api/v1/chats/{id}/persona` `{ personaId }`

**Payments / membership** (web-adapted)
- `GET /api/v1/payment/products?countryCode=` — gem packs catalog
- `GET /api/v1/payment/subscription/products` — membership plans
- `POST /api/v1/payment/orders` `{ productId, clientRequestId, ... }` — if store-style order flow is kept for Stripe; otherwise `POST .../checkout-session`
- `POST /api/v1/web/checkout` `{ productId, clientRequestId, returnUrl, failUrl }` → `{ orderId, checkoutUrl }`
- `GET /api/v1/payment/orders/{id}` — status polling
- `POST /api/v1/webhooks/stripe` — signature-verified; marks paid and grants gems/membership idempotently

**Engagement**
- `GET /api/v1/invitations`, `POST /api/v1/invitations/redeem` `{ code }`
- `GET /api/v1/notifications/summary`, `GET /api/v1/notifications?cursor=`, `POST /api/v1/notifications/{recipientId}/read`, `PATCH /api/v1/notifications/preferences`
- `POST /api/v1/push/subscribe`, `DELETE /api/v1/push/subscribe` (Web Push, optional)
- `POST /api/v1/feedback`, `POST /api/v1/uploads/image`
- Surveys (if kept): `POST /api/v1/surveys/check`, `POST /api/v1/surveys/{id}/submit`, `POST /api/v1/surveys/action`

**Admin** (protected by admin session role or `ADMIN_TOKEN`)
- Users list/detail/deactivate; character management; config editing; notifications broadcast; product management; reports/feedback queue; audit log viewer; LLM request log viewer (filter by user/chat/date/status, view full request/response); optional seed/reset tools.

### 3.3 Auth details

- Email normalized (`trim().lower()`); 6-digit OTP hashed, 10-minute TTL, max attempts (5), resend cooldown, single use, rate limits per email/IP.
- New account → `profile_setup_required = true`; creates wallet, free entitlements, push prefs, daily state.
- Login conflict (same email registered with another provider) → 409 with structured `code: "login_method_conflict"` and `data: { email, lastLoginMethod }`.
- Sessions: 256-bit random token, SHA-256 hash in DB, TTL configurable (e.g. 30 days sliding), revoke on logout/delete, store `ip`, `user_agent`, `created_at`, `last_seen_at`.
- Account deletion: revoke all sessions, anonymize personal fields, soft-delete marker / remove from feed; keep audit/LLM logs linked to the user id (configurable/pseudonymized) for integrity. **[confirm]**
- OAuth (if used): Authorization Code + PKCE via server callback; map provider subject/email; conflict rules same as above.

### 3.4 LLM gateway and mandatory logging

Every call to the LLM goes through one service (`services/llm.py::LLMGateway`) — no direct calls anywhere else. Applies to every purpose:

- chat completion / continue / retry / regenerate
- inspiration generation
- inner thought generation
- memory summarization / memory reel script
- any moderation or title-generation calls added later

Before sending: insert `llm_requests` row (`status = 'pending'`) with request context. After completion/failure: update the same row. For streaming calls, accumulate chunks and store the final assembled response plus raw chunk list (or full raw response) — configurable if storage grows.

Proposed `llm_requests` columns:

- `id` PK, `request_id` (server request id), `user_id` NOT NULL FK users
- `session_id`, `chat_id`, `message_id` (nullable), `client_request_id`
- `kind` (chat | continue | retry | regenerate | inspiration | inner_thought | memory_summary | memory_reel | moderation)
- `provider` (e.g. `deepseek`), `base_url`, `model`, `stream` bool
- `request_method`, `request_path`, `request_body` (full JSON messages + params, text)
- `response_body` (full non-stream response or assembled streamed content, text)
- `response_raw` (optional raw SSE frames/chunks, text)
- `prompt_tokens`, `completion_tokens`, `total_tokens`, `finish_reason`
- `status` (`pending|success|error|cancelled`), `http_status`, `error_code`, `error_message`
- `latency_ms`, `time_to_first_token_ms`
- `ip`, `user_agent`, `cuid` (if client sends), `local_language`, `local_timezone`
- `created_at`, `completed_at`

Operational rules:

- Log even failed requests (network error, timeout, provider 4xx/5xx, invalid JSON, cancelled by client).
- API key never stored/logged. Headers logged redacted/omitted.
- Model/base URL from env; `deepseek-flash` default.
- If no API key is configured, run a deterministic **stub LLM mode** (`LLM_STUB=true` or auto-detect empty key) so the app works in development; stub calls must still be logged (with `provider = stub`). **[confirm]**
- DeepSeek streaming: use OpenAI-compatible `/chat/completions`; request usage in stream if supported, otherwise estimate/count tokens via a tokenizer or simple fallback.
- Timeouts + cancellation propagation: client abort cancels upstream request; mark log `cancelled`; settle/refund gems per policy.
- Retention: configurable (e.g. keep indefinitely or 90 days); admin viewer restricted. **[confirm]**

---

## 4. Audit logging, IP and important user info

Two layers:

1. **Structured application logs** (stdout/file): request id, method, path, status, duration, user id (if any), IP. Not necessarily stored in DB.
2. **`audit_events` table** in DB for security/product-significant events, always including:
   - `user_id` (nullable for pre-login), `session_id?`
   - `event_type` — e.g. `account_created`, `login_success`, `login_failed`, `login_conflict`, `otp_requested`, `otp_failed`, `logout`, `profile_updated`, `avatar_uploaded`, `account_delete_requested`, `account_deleted`, `character_created`, `character_updated`, `character_deleted`, `report_submitted`, `feedback_submitted`, `checkin_claimed`, `task_claimed`, `payment_order_created`, `payment_completed`, `payment_failed`, `invitation_redeemed`, `admin_action`
   - `ip` (real client IP), `user_agent`, `request_id`, `method`, `path`, `status_code`
   - `cuid` (device/browser id if sent), `local_language`, `local_timezone`, `country` (optional from proxy/headers)
   - `metadata` JSON (e.g. login provider, email domain hashed/full?, changed field names, product id, amount; never OTP codes or session tokens)
   - `created_at`

Client IP resolution: configurable trusted proxy handling (`TRUSTED_PROXY_IPS`), use left-most untrusted address from `X-Forwarded-For`; default to socket peer when no proxy. Document for Nginx/Caddy/Cloudflare deployment.

Privacy: OTPs and session tokens are never logged. Full email in audit metadata is optional; we can log email on account creation/login as that is the account identifier (confirm). Passwords don't exist.

---

## 5. Database schema outline (`backend/app/db/schema.sql`)

Portable SQL tables (SQLite now):

- `schema_migrations(version PK, applied_at)`
- `users(id, email UNIQUE, name, avatar, gender, age, introduction, language, login_provider, profile_setup_required, role, deleted_at, invited_by, created_at, updated_at)`
- `user_identities(id, user_id, provider, provider_user_id UNIQUE(provider, provider_user_id), email, created_at)`
- `sessions(id, user_id, token_hash UNIQUE, created_at, expires_at, revoked_at, last_seen_at, ip, user_agent)`
- `email_otps(id, email, code_hash, attempts, expires_at, consumed_at, created_at, request_ip, user_agent)`
- `wallets(user_id PK, red_gems, blue_gems, updated_at)`
- `gem_ledger(id, user_id, currency [red|blue], delta, reason, ref_type, ref_id, idempotency_key UNIQUE, expires_at, created_at)`
- `user_free_entitlements(user_id PK, inspiration_*, inner_thought_*, memory_reel_*, reset_day)`
- `daily_checkin_state(user_id PK, current_day, last_claim_day, cycle_start, updated_at)`
- `daily_tasks(user_id, task_id, day, metric, progress, target, reward_sapphire, status, jump_target, PRIMARY KEY(user_id, task_id, day))`
- `characters(id, owner_id, name, gender, age, height, identity, custom_identity, profile, opening_message, background, tags_json, image_url, visibility, status, language, heat, favorited_count, deleted_at, created_at, updated_at)`
- `character_drafts(user_id PK, payload_json, updated_at)`
- `character_favorites(user_id, character_id, created_at, PK)`
- `chats(id, user_id, character_id, title, mode, pinned, persona_id, last_message_at, created_at, updated_at, deleted_at)`
- `messages(id, chat_id, role, content, client_request_id, parent_message_id, status, candidate_count, msg_type, payload_json, created_at, updated_at, UNIQUE(chat_id, client_request_id))`
- `message_candidates(id, message_id, candidate_index, content, inner_thought_json, created_at, UNIQUE(message_id, candidate_index))`
- `chat_personas(id, user_id, name, age, gender, about, avatar_url, is_default, created_at, updated_at)`
- `chat_memory_configs(chat_id PK, enabled, max_tokens, global_policy_json, updated_at)`
- `custom_memories(chat_id PK, content, updated_at)`
- `memory_reels(id, chat_id, user_id, milestone_round, status, media_url, cover_url, payload_json, created_at, updated_at)` (if kept)
- `chat_intimacy(chat_id PK, level, exp, round_count, first_user_message_at, updated_at)`
- `intimacy_gifts(id, chat_id, completed_level, gift_type, gems_amount, whisper, opened_at, UNIQUE(chat_id, completed_level))`
- `llm_requests(...)` — as detailed in §3.4
- `audit_events(...)` — as detailed in §4
- `products(id, kind [gems|subscription], platform, title, description, gems_amount, price_cents, currency, tier, billing_cycle, active, sort, metadata_json)`
- `payment_orders(id, user_id, product_id, client_request_id, status, order_status, pay_channel, amount_cents, currency, external_id, checkout_url, payload_json, paid_at, created_at, UNIQUE(user_id, client_request_id))`
- `payment_events(id, provider, event_id UNIQUE, payload_json, processed_at, created_at)`
- `memberships(user_id PK, tier, provider, billing_cycle, expire_time, auto_renew, pending_change_json, updated_at)`
- `invitation_codes(code PK, owner_id, max_uses, uses, expires_at, active)`
- `invitation_redemptions(id, code, inviter_id, invitee_id UNIQUE, created_at)`
- `notifications(id, title, body, image_url, action_json, category, published_at, created_at)`
- `notification_recipients(id, notification_id, user_id, read_at, created_at)`
- `notification_preferences(user_id, category, enabled, PK)`
- `push_subscriptions(id, user_id, endpoint UNIQUE, p256dh, auth, user_agent, active, created_at, updated_at)` (Web Push, optional)
- `surveys(...)`, `survey_responses(...)`, `survey_actions(...)` (if kept)
- `feedback(id, user_id, description, screenshot_urls_json, created_at)`
- `content_reports(id, reporter_id, target_type, target_id, reason, detail, status, created_at)`
- `app_config(key PK, value_json, updated_at)` — runtime-editable config/feature flags

Indexes on foreign keys, chat list ordering, message history, notifications, LLM logs by user/time.

**Seed data:** default tags (12 from probe), 4 chat modes with original live prices (`immersive` 12, `story` 8, `companion` 8, `daily` 4 gems/message), inner thought 2, inspiration 4, memory reel 100; membership benefit placeholders; a few official characters with placeholder images; dev gem packs/membership products. Exact missing economy numbers (initial gems, daily rewards, limits) need confirmation or I will pick sensible defaults. **[confirm]**

---

## 6. Backend feature rules (carried over)

### Chat & streaming
- Send: validate chat ownership, character availability, content non-empty/length, mode, pricing. Check/deduct gems (or free entitlement) atomically with idempotency key `clientRequestId`. Persist user message + assistant placeholder.
- SSE events: `start` (with user message + assistant id), `delta` chunks with monotonic index, then `done` (final message with capabilities/candidates, stats, wallet count, optional actions) or `error` (business code/message, failed message id/canRetry). Persist final content; refund if generation fails before output per policy.
- Idempotency: duplicate `clientRequestId` returns replay (`duplicate: true`) without double charge/send.
- Continue: extends latest/selected assistant message; Retry: retries failed generation without duplicating user message; Regenerate: creates/updates candidate variant with `candidateIndex`, charges per policy.
- Edit/delete message: ownership checks; branch/selection semantics kept simple: messages with candidates reference selected candidate; editing updates content; delete soft-deletes.
- History pagination: cursor older/newer + `around` anchor.
- Message capabilities flags computed server-side (`canRetry`, `canEdit`, `canDelete`, `canReport`, `canRegenerate`, `canContinue`).
- Inner thought: generated/stored per assistant message (hidden until unlocked), SSE unlock stream, charges free entitlement or gems.
- Inspiration: returns exactly 3 suggestions `{inspirationId, content}`, `batchId`, free counters; free entitlement first, then gems; idempotent on `(user, clientRequestId)`.
- Memory config: per-chat enabled/maxTokens/globalPolicy; preview token/price; applyAll optionally to all user chats; custom memory with character limit; inject summary + custom memory into prompt when enabled.
- Personas: CRUD; name/age/gender/about/avatar/isDefault; limit per membership tier; select per chat; inject into prompt.
- Intimacy: deterministic level/stage counters from rounds/messages; gifts idempotent per level; whisper stored and reportable.
- Memory reels: async job states; if video generation is not implemented, generate text/image card or omit. **[confirm]**
- Chat modes: reply length/style/system prompt guidance from config; cost per message.

### Characters
- Server-side validation mirroring documented rules: name ≤20 + disallowed chars, gender enum, age ≥18 digits, height digits, identity/tags 1..10/profile ≤2000/opening ≤500/background ≤3000, visibility public/private, image required for publish.
- Text moderation: optional rejection with per-field errors (code `text_rejected` + fields) — implement simple validation now, LLM/moderation later. **[confirm]**
- Drafts: one per user; get/save/clear.
- Feed: ranked approved public characters (heat + recency + optional seeded rank), cursor pagination; activity cards from `app_config` or `activity_cards` table.
- Search: case-insensitive match on name/identity/tags/profile; server `sid` records query for pagination; blocked query list returns business error.

### Economy
- Two currencies (red/blue gems) or one? Keep two as in docs unless simplified. Ledger append-only + cached wallet balances; all mutations transactional and idempotent.
- Blue gems can expire with `expires_at`.
- Daily check-in: 7-day cycle, server UTC day, membership multiplier, blue gem expiry days; claim once/day.
- Daily tasks: metrics (`round`, `level_up`, `gift_open`, `purchase`), progress, claim once, rewards blue gems.
- Free entitlements reset daily: inspiration, inner thought, memory reels.

### Payments / membership
- Stripe Checkout Session for gem packs and subscriptions (or Payment Links); webhook verifies signature; grant gems once via ledger idempotency; update membership.
- Order status polling; pending recovery on PWA load (store pending order id in localStorage; poll status).
- Product catalog includes display fields; prices in minor units + currency + display strings; dev mode fake products allowed.
- No Google/Apple receipt verification endpoints.

### Notifications / invitations / surveys / feedback / reports
- In-app notifications seeded/admin-created; list/summary/read/preferences; optional Web Push via service worker + VAPID; CTA resolves to app route or URL.
- Invitations: 6-char `[A-Z0-9]` code per user; redeem rules: self, already redeemed, invalid, expired/ineligible; rewards to inviter/invitee with daily limit; distinct error codes.
- Surveys: admin-configurable JSON survey, check eligibility, submit answers, action log. Drop if not needed.
- Feedback: submit description + uploaded image URLs; store admin-viewable.
- Reports: content reports queue with status; admin review.

### Uploads
- `POST /api/v1/uploads/image` (or feature upload endpoints) accepts multipart image, validates size/type, re-encodes with Pillow (strips EXIF), saves under `uploads/<random>.<ext>`, returns `{ imageUrl }` absolute URL based on `PUBLIC_BASE_URL`. Storage interface allows S3 later.
- Moderation status optional (`pass` default); reject obvious invalid/oversize files.

### Rate limiting
- Per-IP and per-user limits on OTP send/login, LLM send/regenerate/inspiration/inner-thought, uploads, reports, feedback. Simple DB/in-memory fixed-window implementation now; Redis later.

---

## 7. Frontend PWA design (plain TypeScript)

### Stack
- **Vite** + **TypeScript** (strict), no UI framework (vanilla DOM + small helpers). If you would allow a tiny library (Lit/Preact) say so; default is pure TS.
- Plain CSS with custom properties; mobile-first app-like layout with max-width container; bottom tab bar (Home, Chats, Me) hidden on detail routes.
- **PWA:** Web App Manifest (`joiara`), icons, `theme-color`, standalone display; service worker caching app shell + static assets, runtime caching for images and safe GET API responses (feed/character/chat list) with network-first/stale fallback; offline page; update-available toast.
- **Routing:** History API router; guards for startup status, logged-in, profile-setup-required, admin.
- **State:** tiny typed reactive store (`subscribe/getState/setState`) per feature; app-wide auth/store; clear all caches on logout/account switch (IndexedDB namespaced by user id).
- **API client:** fetch with `credentials: 'include'`, JSON envelope `{ data }`/error mapping, request id; runtime base URL from config/env (same-origin `/api/v1` by default via Vite proxy/dev and reverse proxy/prod).
- **SSE client:** `fetch` + `ReadableStream` parser for `event:`/`data:` frames, `AbortController` cancellation, handles JSON error responses before stream, heartbeat comments; chat state machine with optimistic user message, streaming draft bubble, final reconcile, retry on failure, duplicate `clientRequestId` reuse on retry.
- **Markdown:** sanitized rendering (`marked` + `DOMPurify`, or markdown-it) for assistant messages.
- **Media:** file input → canvas crop/compress → upload; image preview caching.
- **Accessibility:** semantic HTML, focus management for modals, aria labels, reduced motion.

### Routes / screens (mirroring original, adapted)

- `/startup` — gate (blocked/force upgrade/splash)
- `/login`, `/login/email`, `/login/email-code`, profile-setup gate
- Shell tabs: `/home`, `/chat`, `/my`
- `/home/characters/:id`, `/home/search`
- `/create`, `/create/characters/:id/edit`, `/my/characters/:id`
- `/chat/conversations/:chatId` (streaming chat, candidates, edit/delete/report, inspiration sheet, inner thought, mode picker, persona picker, memory/custom memory entries, intimacy entry)
- `/chat/conversations/:chatId/search`, `/memory`, `/memory/about`, `/custom-memory`, `/intimacy`
- `/chat/memory-reels` (+ viewer) if kept
- `/my/paywall`, `/my/membership`, `/my/personas/new`, `/my/personas/:id/edit`
- `/my/settings`, `/my/settings/account`, `/my/settings/notifications`, `/my/settings/about`, `/my/settings/feedback`
- `/survey` (if kept)
- `/notifications`, `/notifications/:id`
- `/admin` (optional; or separate static admin page/CLI)

### Offline / caching
- Shell and assets offline; cached recent feed/characters/chat list readable offline; sending messages requires network (show offline state; queue optional/not planned). **[confirm]**
- Do not cache LLM streams; clear user-scoped caches on logout/delete.

### Localization
- Simple JSON dictionaries + `t(key, vars)`; locale preference in localStorage and synced to account language via profile update.
- Default English; can add more languages if you supply/approve translations (original UI copy is not in the docs). **[confirm]**

---

## 8. Prompting / AI behavior (proposed)

- Chat system prompt built from: character (name, gender, age, identity, profile, background, opening message, tags), optional persona, chat mode style/reply length, user profile if relevant, memory summary (if memory enabled), custom memory, and recent messages within token budget.
- Assistant messages include optional hidden inner thought (generated with the reply or lazily on unlock; if generated with reply, stored hidden). **[confirm: generate on demand to save tokens vs always]**
- Inspiration: prompt returns 3 short suggested user replies in JSON; validate exactly 3; fallback parse/retry.
- Memory summary: summarize older turns when history exceeds budget; store per chat (not shown as a message); configurable max tokens.
- Regenerate: alternate candidate for an existing assistant message (different temperature/instruction).
- Continue: ask model to continue an assistant message from its current end.
- Memory reel script: generate a short script/summary + cover from the conversation milestone (video generation not available without extra provider; placeholder/static visual or external TTS/video provider later).
- Language: respond in the language of the user's latest message or account language (confirm).
- Safety/moderation: optional input length checks and simple word blocklist; reports queue for admin; no hard age gate unless requested.
- DeepSeek specifics: OpenAI-compatible chat completions, streaming, model `deepseek-flash`; configurable temperature/max_tokens; handle provider errors with friendly messages and log everything.

---

## 9. Implementation phases

**Phase 0 — Foundations**
- Backend skeleton: config, DB schema + migration runner, repositories, error format, request-id + client-IP middleware, audit logger, health/startup/config endpoints, seed script.
- Frontend skeleton: Vite + TS + PWA manifest/SW, shell layout, router, API client, SSE parser, auth boot flow, styles/theme placeholder.
- Acceptance: app loads as installable PWA; startup gate works; backend tests pass; audit event written for sample actions.

**Phase 1 — Auth & account**
- Email OTP (dev mailer + SMTP interface), sessions/cookie, rate limits, login conflict, profile setup/update, avatar upload, language update, logout, account deletion, full audit events for auth actions.
- FE: login/email/code screens, profile setup gate, session restore, settings account/delete.
- Acceptance: login → `/me` → reload restores session; logout revokes; invalid session gives 401 and clears UI; OTP/limit tests; audit rows include IP/UA.

**Phase 2 — Config, home, search, characters**
- Config seed + `/config`; feed + activity cards; search with sid; character CRUD/drafts/favorites/details/lists; uploads + image handling; reports.
- FE: home feed with pagination/pull-refresh, search with recents, character profile, create/edit form with draft autosave, my/favorited lists in Me.
- Acceptance: create character, publish, view on feed/profile, search finds it, drafts persist, favorites toggle.

**Phase 3 — Chat core + LLM gateway**
- Chat list/details/start/pin/delete/reset/mode; messages history/search/edit/delete; SSE completion/continue/retry/regenerate; inspiration; inner thought; personas; memory config/custom memory; intimacy; wallet charging + free entitlements; **full LLM logging wired and verified**.
- FE: chat list, formal chat streaming UI, candidates, composer, mode/persona/memory/inspiration/inner thought/intimacy panels, message search.
- Acceptance: end-to-end streaming with DeepSeek or stub; duplicate clientRequestId safe; every LLM call has DB row linked to user with IP; insufficient gems path; chat reload restores history.

**Phase 4 — Economy, paywall, membership**
- Wallet ledger, daily check-in/tasks; gem products + subscription products; Stripe checkout + webhook + order status + pending recovery; membership snapshot on `/me`.
- FE: paywall gem grid, membership page, checkout redirect/return polling, daily check-in/tasks UI, wallet display.
- Acceptance: purchase in Stripe test mode grants gems once; webhook replay idempotent; membership updates; check-in/task claims persist.

**Phase 5 — Engagement & polish**
- Invitations, in-app notifications + preferences, Web Push (optional), feedback (upload+submit), surveys (if kept), memory reels (if kept), settings/about, legal links, admin tools/UI or CLI.
- FE: notifications center, invitation cards, feedback page, settings pages, survey pages, admin viewer if in scope.
- Acceptance: full acceptance suite from `30-rebuild/compatibility-checklist.md` adapted to new API (mapped/crossed off).

**Phase 6 — Hardening & delivery**
- Rate limits, input validation, moderation hooks, security review, error monitoring/log rotation, backup docs, seed/demo data, tests (pytest + vitest + optional Playwright), Lighthouse PWA check, Docker Compose + HTTPS reverse proxy docs.
- Acceptance: fresh install → all journeys pass; logs complete; docs up to date.

---

## 10. Testing strategy

- **Backend unit/integration:** pytest + httpx AsyncClient; temp SQLite DB per test; OTP flow; session auth; character validation; chat idempotency/SSE frames; LLM gateway with mocked OpenAI-compatible server verifying full request logs; economy ledger invariants; Stripe webhook idempotency.
- **LLM logging tests:** assert every kind records full request/response/tokens/status/user_id/IP; failures logged; cancellation logged.
- **Audit tests:** account create/login/profile update/delete emit rows with IP/UA/request id; no tokens/OTPs leaked.
- **Frontend:** vitest for router/store/SSE parser/API error mapping/date formatting; optional Playwright e2e for login, character create, chat stream, paywall; Lighthouse/Web Manifest validation.
- **Contract fixtures:** port useful fixtures from original docs (startup shape, config values, SSE chunk boundaries, 4001 semantics) even though API is clean.

---

## 11. Open questions (please answer by number; defaults are what I will use if you say "go with defaults")

### Product & scope
1. **API compatibility:** confirm we design a clean new API (`/api/v1`, cookie sessions, standard errors) rather than matching the original Whispy wire contract for the old Flutter client. *(Default: clean API.)*
2. **Drop list:** confirm removal of DoH, legacy envelope/common params, legacy field aliases, mobile IAP, native SDK OAuth endpoints, Firebase push installation sync, dreamie/AppsFlyer/Facebook/Clarity analytics, hybrid WebView/JS bridge, native deep links, age-assurance placeholder, remote l10n packs, `/api/track/report`, Play/App Store review links, `internalUser`/`safeMode`. Anything here you want kept?
3. **Feature keep/drop:** for each, keep or drop: (a) memory reels/video generation, (b) surveys, (c) intimacy/gifts/whispers, (d) daily check-in/tasks, (e) invitations, (f) notifications center, (g) feedback, (h) reports, (i) personas, (j) memory config/custom memory, (k) inspiration/inner thought/regenerate. *(Default: keep all except memory reels video → simple memory card or drop; surveys keep API if cheap or drop.)*
4. **Chat modes/pricing:** keep original 4 modes and live prices (immersive 12, story 8, companion 8, daily 4 gems/message), costs (inner thought 2, inspiration 4, memory reel 100)? Provide initial gem balance, daily rewards, free entitlement counts, membership limits if you have exact numbers; otherwise I'll pick sensible defaults.
5. **Branding/UI:** any logo, colors, tone, reference screenshots? Dark/light/both? Mobile-first only or also desktop layout? *(Default: mobile-first dark warm "companion app" theme, simple text/placeholder logo, responsive centered layout.)*
6. **Languages:** English only, or framework + specific languages (original had 20; no original strings are in the docs, so copy would be written new and translations would need to be supplied/generated). *(Default: English only with i18n framework ready.)*
7. **Admin:** do you want an admin web UI, admin API only, or CLI scripts for managing users/characters/config/notifications/products/reports/audit/LLM logs? *(Default: admin API + minimal `/admin` web page behind `ADMIN_TOKEN`; CLI seed script.)*
8. **Content seed:** should I create sample official characters, tags, activity cards, notifications? Any existing character images/content to use? *(Default: 6–12 sample characters with generated placeholder images and 12 tags from docs.)*

### Auth & accounts
9. **Login methods:** email OTP only, or also Google OAuth, Apple web OAuth, passwords/passkeys? *(Default: email OTP only now, with clean hooks for Google OAuth later.)*
10. **Email:** real SMTP sending in production? Provider preference? In dev, show OTP in logs and optionally on-screen? *(Default: dev OTP returned in server log + optional `DEV_SHOW_OTP` response flag for local testing; SMTP via env.)*
11. **Account deletion:** hard-delete personal data vs anonymize/soft-delete? Should audit/LLM logs remain linked to the account id after deletion? *(Default: anonymize/soft-delete user, revoke sessions, keep logs linked to internal id for audit integrity.)*
12. **Sessions:** TTL and multi-device? *(Default: 30-day sliding, multiple sessions allowed, logout revokes current session, delete revokes all.)*

### Database/backend
13. **"sqli" clarification:** did you mean SQLite with a `.sql` schema file? *(Default: yes, SQLite.)*
14. **DB access style:** SQLAlchemy 2.0 async ORM/Core (easier future Postgres) vs raw SQL + aiosqlite? *(Default: SQLAlchemy async with `schema.sql` migrations and repositories; if you prefer zero ORM, say raw SQL.)*
15. **IDs/timestamps:** integer IDs + ISO-8601 UTC strings in API, or UUIDs? *(Default: integer IDs internally, ISO-8601 UTC strings in API.)*
16. **Uploads:** local disk now with storage abstraction for S3 later? Max image size/type? *(Default: local `uploads/`, JPEG/PNG/WebP max 8 MB, Pillow re-encode + EXIF strip.)*

### LLM, moderation, logging
17. **LLM top-up/prompts:** OK for me to design system prompts and generation logic for chat, inspiration (3 items), inner thought, memory summary, memory reel script, moderation? Any content policy (NSFW/romantic allowed? age limits)? *(Default: romantic/companion content allowed within reason; no minors/illegal content; respond in user's language.)*
18. **Inner thought timing:** generate eagerly with each assistant reply (extra tokens, stored hidden) or lazily when unlocked (saves tokens)? *(Default: lazy on unlock; the initial reply includes a short hidden inner thought generated as part of same call? — recommend generate lazily to avoid paying twice.)*
19. **Moderation:** drop original text-audit? Simple validation + admin report queue, or an LLM moderation call for characters/messages (extra logged calls)? *(Default: validation + profanity blocklist + admin report queue; LLM moderation hook optional/off.)*
20. **LLM log content:** confirm full raw request (messages, system prompts) and full response/streamed chunks plus tokens/latency/errors/IP/UA are stored in DB for every call. Any retention period, encryption at rest, or redaction? *(Default: store full raw bodies unencrypted in local DB now; admin-only; configurable retention, none by default.)*
21. **No API key / fallback:** should app run with a stub LLM when `LLM_API_KEY` is empty, still logged? *(Default: yes; configurable `LLM_STUB`.)*
22. **HTTP logging:** besides audit events, do you want every HTTP request stored in DB too, or just structured file/stdout logs? *(Default: structured logs + DB audit_events for meaningful events; not every GET in DB.)*
23. **Client IP:** will deployment be behind Nginx/Caddy/Cloudflare? Which proxy should be trusted? *(Default: env `TRUSTED_PROXY_IPS`, support `X-Forwarded-For`/`CF-Connecting-IP` when configured.)*

### PWA/frontend
24. **Frontend stack:** confirm plain TypeScript + Vite + vanilla DOM/CSS (no React/Vue/tailwind) vs allow a small helper library? *(Default: Vite + strict TS + plain CSS, no UI framework.)*
25. **Offline scope:** app shell + cached read-only feed/chats, or also offline message queue? *(Default: offline shell + cached reads, no queued sends.)*
26. **Push:** in-app notifications only, or also Web Push (VAPID + service worker)? *(Default: in-app first, Web Push in Phase 5 if wanted.)*
27. **Payments:** Stripe Checkout for gems/membership, mock/dev-only purchases, or no payments for now? *(Default: Stripe Checkout + webhook; dev mock if Stripe keys absent.)*
28. **Memory reels:** implement as text/image "memory card" without video, integrate an external video provider later, or drop? *(Default: text/image card generated from milestone; no video rendering.)*

### Ops
29. **Deployment:** Docker Compose? VPS host? HTTPS/domain? Serve frontend from FastAPI or Nginx? *(Default: Docker Compose with Caddy reverse proxy; FastAPI serves `/api` + built PWA static files, uploads volume, SQLite volume.)*
30. **Testing/CI:** desired depth (pytest + vitest + Playwright e2e)? GitHub Actions? *(Default: pytest + vitest + core Playwright smoke tests, CI-ready config.)*
31. **Anything else** that must be preserved or added (legal pages, age gate, specific notifications, data export, etc.)?
