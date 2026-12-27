# Back-End API Overview

This is the **observed client–server contract** of Whispy v1.7.11. The server implementation is not available; everything here is derived from the client and confirmed where possible with unauthenticated production probes on **2026-12-27** (see `90-appendix/probes/`).

Companion documents:

- `endpoint-index.md` — the full list of 87 endpoints.
- `data-models.md` — exact wire models and enums.
- `../30-rebuild/backend-blueprint.md` — how to build a compatible server.

---

## 1. Hosts and routing

| Base | Used for | Notes |
|---|---|---|
| `https://passport.whispy.ai` | Any path starting with `/session/` (email code, email login, OAuth login, logout) | `[code]` `ApiRuntimeConfig.baseUrlForPath` |
| `https://api.whispy.ai` | All `/api/...` endpoints | `[code]` `[probed]` |
| `https://cdn.whispy.ai` | Language bundles (`/whispy/i18n/<locale>/<sha256>.json`), chat-mode icons (`/whispy/chat-mode/icons/<hash>.png`), other media URLs returned in API payloads | `[probed]` URLs in `/api/app/startup` and `/api/common/v1/config`; not hardcoded in Dart |
| `https://httpdns.whispy.ai` | DoH resolver (`/dns-query`) | `[code]` |
| `https://autotrack.whispy.ai` | Internal analytics ingest (`/log/whispy_app`) | `[code]` dreamie_sdk |
| `https://link.whispy.ai` | Stripe web checkout redirect origin (`/jump?...`) | `[code]` |

Production responses came through **Cloudflare** (`server: cloudflare`, `cf-cache-status: DYNAMIC`, `cf-ray`), HTTP/2, with `content-type: application/json; charset=utf-8`, `strict-transport-security`, `vary: Accept-Encoding`, `vary: Origin`, and a gateway `request-id` header in the format `<hex>:<hex>:<hex>:1`. `[probed]`

A client request may be sent with runtime base-URL overrides (`apiBaseUrlOverride`, `passportBaseUrlOverride` in `RuntimeNetworkConfig`), but normal builds use the defaults above. `[code]`

---

## 2. Protocol conventions

- **Transport:** HTTPS only (client enforces `https` for DoH and language bundle URLs; base URLs can technically be overridden). JSON UTF-8 bodies. `[code]`
- **Request content type:**
  - `GET`: no body; parameters in query string.
  - `POST` (default): `Content-Type: application/json`. `[code]`
  - `POST /session/submit/*`: **`application/x-www-form-urlencoded`** (`RequestBodyType.formUrlEncoded`). `[code]` All four auth submit endpoints set this explicitly.
  - Multipart uploads: `multipart/form-data`. `[code]`
  - Chat streams: `POST` with JSON body whose response is `text/event-stream` (or JSON in error case). `[code]`
- **Common parameters** (added to every request, see `10-frontend/networking.md` §3) `[code]`:

| Field | Type | Example (v1.7.11) | Source |
|---|---|---|---|
| `appId` | string | `whispy` | constant |
| `os` | string | `android` | constant on Android |
| `vc` | int | `162` | versionCode |
| `av` | string | `1.7.11` | versionName |
| `cuid` | string(32 hex) | device CUID | runtime context (secure storage / generated) |
| `channel` | string | `default` | constant |
| `localLanguage` | string | `en`, `pt-BR`, `und` | device locale |
| `localTimezone` | string | `Europe/Paris`, `UTC`, `unknown` | device timezone |
| `requestId` | string UUID | caller-provided or UUID v4 | per request |

  Common params are merged into the **query string** for GET, into the **body map** for JSON/form POSTs, and into **form fields** for multipart uploads. Caller-supplied keys override the common defaults, except `requestId` which is always set to a non-empty value (caller value if provided, otherwise UUID v4). `[code]`

- **Session credential:** opaque session token. Set by Passport login endpoints in `data.session`; sent by the client as cookie **`session=<token>`** (the raw token is also stored under MMKV key `auth.session`). The hybrid bridge may send `X-Session: <token>`; native REST calls use the cookie. `[code]` (cookie name `[inferred]`, see networking doc §2.3).
- **Request tracing:** server returns a `request-id` HTTP header (`[probed]`); client sends `requestId` param. The client does not appear to require them to match. `[probed]`/`[code]`
- **Business envelope:**

```json
{ "errNo": 0, "errMsg": "succ", "data": { } }
```

  - `errNo`: integer (client also accepts string `"0"`); `0` = success. `[code]` `[probed]`
  - `errMsg`: human-readable message; success uses `"succ"` `[probed]`.
  - `data`: object/array/primitive depending on endpoint; many endpoints return an object. `{}` is used for errors (observed `{"errNo":4001,"errMsg":"unauthorized","data":{}}`). `[probed]`
  - Business errors may be returned with **HTTP 200** (observed for `4001`), and the client also parses non-zero `errNo` from non-2xx responses. `[probed]` `[code]`
  - Error message key precedence client-side: `errMsg`, `errstr`, `msg`, `message`. `[code]`
  - Fallback client messages: `"Request failed. Please try again later."` / `"Network request failed. Please try again later."` `[code]`

- **Data extraction:** most client datasources use `body['data']` if it is a Map, else treat the entire body as the payload map; otherwise throw a parse error. Some endpoints therefore also work if `data` is omitted and fields are top-level, but a compatible server should always wrap payloads in `data`. `[code]` `[inferred]` recommendation.
- **IDs:** `uid` is a JSON number (integer) in `AuthUser`; `chatId`, `characterId`, `messageId`, `recipientId`, `memoryReelId`, `taskId`, `draftId`, `personaId` are handled as opaque identifiers by most code (printed into route paths and JSON); `sid`, `fid`, `orderId` are strings. A rebuilt server should keep numeric IDs numeric where the client boxes ints (`uid`), and otherwise return stable IDs and echo them unchanged. `[code]` (uid type) / `[inferred]` (others)
- **Timestamps:** many models use numeric `updateTime`, `expireTime`, `effectiveTime`, `serverUtcDay`, `actionTime` (seconds or milliseconds not fully pinned per field; `effectiveTime` / `expireTime` are milliseconds or seconds — verify per feature deep dive). `[unknown]` exact units for most; treat as integers.
- **Pagination:** cursor-based. Typical params: `cursor` (opaque string; omitted/empty for first page), `pageSize` (int); responses typically include items plus next cursor/has-more fields (exact names per endpoint in feature docs; e.g. chat list/search/home feed). Search additionally returns/requires a `sid` to keep a search session for `loadMore` (`/api/home/search` loadMore sends `sid` + `cursor`; client validates `sid` matches). `[code]`
- **Message history:** `GET /api/message/history` supports `chatId`, `cursor`, `pageSize`, `direction`, `anchorMessageId`; client rule: `direction=around` requires a positive `anchorMessageId` and forbids `cursor`; other modes use cursor. `[code]` (error strings in `formal_chat_remote_datasource.dart`).

---

## 3. Authentication and session model

```mermaid
sequenceDiagram
    participant App
    participant Passport as passport.whispy.ai
    participant API as api.whispy.ai

    Note over App: cold start
    App->>API: GET /api/app/startup (+ common params)
    API-->>App: {errNo:0, data:{blocked, forceUpgrade, supportedLanguages, languageResources, ...}}
    App->>App: restore cached session (MMKV auth.session)
    alt cached session exists
        App->>API: GET /api/user/detail?countryCode=..  (Cookie: session=..)
        alt valid
            API-->>App: {errNo:0, data: AuthUser}
        else expired/invalid
            API-->>App: {"errNo":4001,"errMsg":"unauthorized","data":{}}
            App->>App: clear auth.session, logged out
        end
    end

    Note over App: email login
    App->>Passport: POST /session/submit/sendemailcode (form: email, division=1, loginNotice, validate)
    Passport-->>App: {errNo:0, data: ...}
    App->>Passport: POST /session/submit/emaillogin (form: email, code, invitation?)
    Passport-->>App: {errNo:0, data:{session, isNewUser}}
    App->>App: set active session = data.session
    App->>API: GET /api/user/detail?countryCode=.. (Cookie: session=..)
    API-->>App: AuthUser
    App->>App: persist auth.session + user state

    Note over App: OAuth login (Google / Apple)
    App->>App: obtain identity token from SDK
    App->>Passport: POST /session/submit/oauthlogin (form: code=<idToken>, oauthType=google|apple, redirect_uri="", loginNotice, country)
    Passport-->>App: {errNo:0, data:{session, isNewUser}}
    App->>API: GET /api/user/detail?countryCode=..
```

Key contract points `[code]`:

- **Startup endpoint is public** and can be called without session (confirmed `[probed]`). `/api/common/v1/config` is also public `[probed]`.
- **`GET /api/user/detail` requires a valid session cookie**; without one it returned HTTP 200 `{"errNo":4001,"errMsg":"unauthorized","data":{}}` `[probed]`.
- **Login endpoints are form-encoded** (`application/x-www-form-urlencoded`):
  - `POST /session/submit/sendemailcode` fields: `email` (trimmed), `division: "1"`, `loginNotice` (client sends `"1"`; optional per `_passportFormFields` allowEmpty? `loginNotice` is among allowed nullable fields), `validate` (dynamic, supplied by caller).
  - `POST /session/submit/emaillogin` fields: `email` (trimmed), `code`, optional `invitation` (invitation code).
  - `POST /session/submit/oauthlogin` fields: `code` (Google/Apple identity token), `oauthType` (`"google"` | `"apple"`), `redirect_uri` (`""`), `loginNotice` (`"1"`), `country` (storefront country code or null).
  - `POST /session/submit/logout` fields: common params only (`loginNotice` not required).
  - **`_passportFormFields`** drops keys listed in `allowEmpty` when their value is null/empty; for oauthlogin `country` is in the allow-empty set. `[code]` `_passportFormFields 0x8009c0` (exact allowEmpty sets per call: `oauthlogin` has `{country}`; `sendemailcode`, `emaillogin`, `logout` pass no allowEmpty or defaults; this is `[inferred]` from the `_ConstSet len:1` seen at the oauth call site).
- **Login success payload** (`_passportAuthResultFrom`): `data.session` must be a non-empty string; `data.isNewUser` must be a boolean; otherwise `FormatException` is thrown. `[code]`
- **Login conflict** (`errNo=2031`): `data` includes `loginNotice`, `email`, `lastLoginMethod` (`email|google|apple`); client throws `AuthLoginConflictException` with message `"Login method conflict."`. Also check `requestedEmail`/`requestedProvider` populated by the caller for the dialog. `[code]`
- **Session restore:** client stores the raw session under MMKV `auth.session`, restores it at boot, and calls `GET /api/user/detail`. On business code `4001` during startup it clears the cached session and shows the logged-out flow. `[code]`
- **OAuth identity token source:**
  - Google: `GoogleSignIn.instance.authenticate()` → `GoogleSignInAccount.authentication.idToken`; `authenticate()` returns `null` for typical cancellation codes (client treats some `GoogleSignInExceptionCode` as cancellation). `[code]` `oauth_credential_provider.dart`.
  - Apple: `SignInWithApple.getAppleIDCredential(...)` → `identityToken`; on Android the Apple path is unavailable/unsupported by platform check; user-cancel returns null. `[code]`/`[inferred]`.
  - The client sends the **ID token** as `code` with `oauthType`; the server must verify it as an OIDC ID token with Google/Apple audiences. `[inferred]`.
- **Profile completion:** `AuthUser.profileSetupRequired` (bool) marks new users who must complete profile setup; `POST /api/user/profile/update` with `completeProfileSetup` toggles completion. `[code]`
- **Account deletion:** `POST /api/user/account/delete` body `{"confirm": true}`; success requires `data.deleted == true`. `[code]`
- **Logout:** `POST /session/submit/logout`; client clears local session even if the call fails. Server should invalidate the session server-side. `[inferred]`

---

## 4. Error model summary

Client-side exceptions are `NetworkException(message, code, kind, statusCode?, response/cause)` (see `10-frontend/networking.md` §5). Network/client-facing code patterns:

| Code | Kind | Meaning |
|---|---|---|
| `"0"` | — | success |
| `"4001"` | business | unauthorized / invalid Passport session |
| `"2031"` | business | login method conflict |
| other numeric strings | business | server business error (`errNo`/`code`), message from envelope |
| `"http-<status>"` | http | non-success HTTP status without business code |
| `"network-error"` | connection/timeout/cancelled/unknown | transport-level failure; message may include DNS resolver diagnostics |
| `"network-timeout"` | timeout | timeout (client analytics uses this code for timeout failures; mapper produces `network-error` code with `timeout` kind in some paths) |
| `"network-unknown"` | unknown | unmapped exception |
| `"network-unexpected-response"` | — | malformed/unexpected payload (e.g. SSE returned JSON, invalid model) |

`[code]` `network_error.dart`, `business_analytics_failure_code.dart`, feature validators.

**Server recommendations for errors:** always return JSON envelope with the real HTTP status when possible, but keep `errNo` meaningful; use `4001` for invalid/expired session; use `2031` for OAuth/email provider conflicts; include human-friendly `errMsg`; never leak stack traces. `[inferred]`

---

## 5. Domain groups and endpoint counts

87 unique paths (all `/api/*` unless noted). Full table in `endpoint-index.md`. `[code]`

| Domain | Count | Paths prefix / examples | Auth expectation |
|---|---:|---|---|
| Startup & config | 2 | `/api/app/startup`, `/api/common/v1/config` | public (`[probed]`) |
| Auth & account | 11 | `/session/submit/{sendemailcode,emaillogin,oauthlogin,logout}` (4), `/api/user/{detail,profile/update,account/delete,config}` (4), `/api/user/daily-checkin/claim`, `/api/user/daily-task/claim`, `/api/userprofile/uploadimg` | `/session/*` public by nature; `/api/*` session (user detail 4001 `[probed]`) |
| Home & search | 2 | `/api/home/feed`, `/api/home/search` | session |
| Characters | 12 | `/api/character/{detail,create,update,delete,draft/clear,draft/get,draft/save,uploadimg,favorite,favorite/list,unfavorite,my-list}` (report is in Reports below) | session (viewing detail may be public `[unknown]`) |
| Chat, messages, personas & memory | 34 | `/api/chat/{delete,detail,enter-actions,inner-thought/unlock,inspiration/generate,intimacy/*,list,mode/select,pin,reset,start}` (12), `/api/message/*` (8), `/api/chat/persona/*` (5), `/api/chat/custom-memory/*` (2), `/api/chat/memory/config/*` (3), `/api/chat/memory-reel/*` (4) | session |
| Invitation | 2 | `/api/invitation/{detail,redeem}` | session |
| Payments & membership | 10 | `/api/membership/{change,order/create}`, `/api/payment/{products,subscription/products,order/create,order/status}`, `/api/payment/{google,apple}/receipt/verify`, `/api/web/payment/order/{create,status}` | session (receipt verification requires logged-in user) |
| Notifications & push | 6 | `/api/notification/{summary,list,detail,preference/update}`, `/api/notification/installation/{sync,unbind}` | session (installation sync may work pre-login `[inferred]`) |
| Surveys | 3 | `/api/survey/{check,submit,action}` | session |
| Feedback & uploads | 2 | `/api/feedback/submit`, `/api/upload/image` | session |
| Reports | 2 | `/api/report` (chat reports), `/api/character/report` | session |
| Attribution reporting | 1 | `/api/track/report` | app-level, no session required in flow `[inferred]` |

Total: **87** unique paths (the endpoint-index is authoritative).

---

## 6. Live probes (unauthenticated, 2026-12-27)

Probe template (common params as the client sends them; `requestId` fresh UUID v4):

```bash
BASE="https://api.whispy.ai"
COMMON="appId=whispy&os=android&vc=162&av=1.7.11&cuid=0123456789abcdef0123456789abcdef&channel=default&localLanguage=en&localTimezone=UTC"
curl -sS -D - "$BASE/api/app/startup?$COMMON&requestId=$(uuidgen)"
```

| Probe | Status | Result | Capture |
|---|---|---|---|
| `GET /api/app/startup?...` | `200` | `errNo: 0`, `errMsg: "succ"`. `data`: `blocked=false`, `blockReason=""`, `forceUpgrade=false`, `forceUpgradeReason=""`, `internalUser=false`, `supportedLanguages` (20 locales), `languageResources` (20 entries: `locale`, `nativeName`, `displayOrder`, `matchTags[]`, `bundle{url, sha256}`); CDN bundle URLs `https://cdn.whispy.ai/whispy/i18n/<locale>/<sha256>.json`. Note: the **live response does not include `safeMode`**; client parser defaults it (bool parsing fallback false). | `90-appendix/probes/startup.json` |
| `GET /api/common/v1/config?...` | `200` | `errNo: 0`, `data`: `tags` (12 strings), `chatModes` (4 objects: `key` ∈ {immersive, story, companion, daily}, `title`, `subtitle`, `iconUrl`, `price{gems,unit,display}`, `memoryFeeRate`, `replyLength{min,max,unit,display}`, `sort`), `membershipBenefits{plus,ultra}` (fields `monthlyGemAmount`, `isTransferSupported`, `checkinRewardMultiplier`, `chatPersonaLimit`, `customMemoryLimit`, `conversationMemoryLimit`, `dailyFreeInspirationReplyLimit`, `dailyFreeRegenerateLimit`, `pinnedCharacterLimit`, `characterCreation`, `fasterReply`, `advancedModel`, `earlyFeatureAccess` — values are display strings or booleans), `innerThoughtCostGems=2`, `inspirationGenerateCostGems=4`, `memoryReelGenerateCostGems=100`, `minorExperimentHit=false`, `trackSwitchInfo{mainSwitch, purchase}`. | `90-appendix/probes/common-config.json` |
| `GET /api/user/detail?countryCode=&...` (no session) | `200` | `{"errNo":4001,"errMsg":"unauthorized","data":{}}` | `90-appendix/probes/user-detail-unauthorized.json` |

Observed response headers for all `[probed]` calls: `content-type: application/json; charset=utf-8`, `server: cloudflare`, `vary: Accept-Encoding`, `vary: Origin`, `strict-transport-security: max-age=15724800; includeSubDomains`, `cf-cache-status: DYNAMIC`, `request-id: <hex>:<hex>:<hex>:1`. Error responses may include `content-length`.

> Probe etiquette applied: only two public GETs + one unauthenticated probe of a protected read; no accounts, no fuzzing, no rate-limit abuse.

**Observations / `[unknown]`:** whether the production server enforces `vc`/`av` minimums, whether `cuid` must be 32 hex chars, how `requestId` is used server-side, whether sessions are JWT or opaque DB tokens, actual token TTL and renewal/rotation policy (client has no refresh-token code path — it simply clears on `4001`), and whether `Set-Cookie` is sent on login (client persists `data.session` from body).

---

## 7. Server compatibility contract (should / must)

**Must** (client breaks otherwise):

1. `/session/submit/{sendemailcode,emaillogin,oauthlogin,logout}` accept `application/x-www-form-urlencoded` and return envelope; login responses contain `data.session` (non-empty string) and `data.isNewUser` (boolean). `[code]`
2. Session cookie named `session` accepted on `/api/*`; unauthenticated access to authenticated endpoints returns `errNo: 4001` (HTTP 200 recommended per observed behaviour). `[code]` `[probed]`
3. Envelope `errNo/errMsg/data` on all JSON endpoints; non-zero `errNo` for errors with `errMsg` describing the problem. `[code]` `[probed]`
4. `/api/user/detail` returns an `AuthUser` JSON object matching `data-models.md` (strict parser: uid integer, string fields defaulting to `""`, gem counters, nested optional membership/push/daily objects). `[code]`
5. `/api/app/startup` returns `blocked`, `forceUpgrade`, `supportedLanguages`, `languageResources` with `bundle.url` https + `bundle.sha256` 64-hex; otherwise language runtime degrades to bundled English. `[code]`
6. `/api/common/v1/config` returns `tags` and `chatModes` with required keys (`key`, `title`, prices, etc.). `[code]`
7. Streaming endpoints return real SSE (`text/event-stream`-style frames `id:`, `event:`, `data:`) on success; JSON envelope only for errors. `[code]`
8. Uploads accept multipart with file field names listed in networking doc (`fileName` for avatar/character/persona images, `file` for feedback screenshots) and return `data.imageUrl` (plus optional moderation fields `as`: `pass|pending|reject|error`). `[code]`

**Should / nice for parity:**

- Echo a `request-id` response header; tolerate missing common params on public endpoints.
- Pagination: cursor strings opaque to the client; return `pageSize` (or feature-defined default) items per page and a next cursor.
- Return numeric IDs consistently and use them in route interpolation.
- Use `errNo=2031` with `data.{loginNotice,email,lastLoginMethod}` for login conflicts.
- Send `Set-Cookie` for session as well as `data.session` (belt and braces for webviews/hybrid).
