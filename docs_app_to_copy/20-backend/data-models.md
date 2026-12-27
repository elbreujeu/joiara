# Data Models & Wire Schemas

This document records the **wire-level models** the client parses/sends, with exact JSON keys and enum wire values. Core Auth/User/session models, startup/config models and local cache keys are covered here; chat/character/payment models are expanded in Batch 2 feature deep-dives (their keys are already listed in `endpoint-index.md`).

All facts are `[code]` unless noted. Sources: `features/auth/domain/auth_session.dart`, `auth_login_conflict.dart`, `features/common_config/domain/common_config_models.dart`, `features/common_config/data/common_config_remote_datasource.dart`, `features/auth/domain/startup_status.dart`, `core/network/network_error.dart`, `core/cache/cache_key.dart` + `objs.txt`, `core/push/push_models.dart`.

---

## 1. Conventions

- **Naming:** JSON is camelCase. Enums are serialised as lower-case wire strings (some `snake_case`), and parsed through explicit `fromWireValue` / `tryParse` methods that fall back to a safe default on unknown values.
- **Leniency:** `AuthUser.fromJson` is strict about types where required (e.g. `uid` integer, `profileSetupRequired` bool?) but defaults missing/invalid string fields to `""`, ints to `0`, booleans to `false`. Nested objects (`membership`, `pushPreferences`) use `tryParse` and become `null` on failure rather than failing the whole user parse. `[code]`
- **Serialization:** `toJson` functions exist for all models (used for local caching and request bodies). They output `Map<String, dynamic>` with all known keys.
- **Nullability:** fields shown `?` are nullable in client models; optional request fields are omitted or sent `null` depending on call site.

---

## 2. API envelope and error models

### 2.1 Envelope

```json
{ "errNo": 0, "errMsg": "succ", "data": { } }
```

- `errNo`: number (client checks `code == "0"` / `0`); `errMsg`: string (`"succ"` on success `[probed]`); `data`: object/array/value, `{}` on error `[probed]`.
- Observed error: `{"errNo":4001,"errMsg":"unauthorized","data":{}}` (HTTP 200) `[probed]`.

### 2.2 Client `NetworkException`

| Field | Type | Notes |
|---|---|---|
| `message` | `String` | From `errMsg`/`errstr`/`msg`/`message`, else default `"Request failed. Please try again later."` or `"Network request failed. Please try again later."` |
| `code` | `String` | Business `errNo`/`code`, `"4001"`, `"2031"`, `"http-<status>"`, `"network-error"`, `"network-timeout"`, `"network-unknown"`, `"network-unexpected-response"`, etc. |
| `kind` | `NetworkExceptionKind` | `business` (0), `http` (1), `timeout` (2), `cancelled` (3), `unknown` (4) |
| `statusCode` | `int?` | Body `statusCode` if present else HTTP response status |
| `response` / cause | dynamic | Original response / DioException / stack trace (diagnostics only) |

`NetworkException extends AppException` whose base fields are `message` (`off_8`) and `code` (`off_c`). `[code]` `objs.txt` `Obj!NetworkException`.

### 2.3 `AuthLoginConflictException` (business code `2031`)

| Field | Source | Notes |
|---|---|---|
| `message` | literal `"Login method conflict."` | `[code]` |
| `code` | `"2031"` | `[code]` |
| `email` | `data.email` (string) | existing account's email |
| `lastLoginMethod` | `AuthLoginMethod` from `data.lastLoginMethod` | wire: `email`, `google`, `apple`; unknown/empty → `unknown` |
| `loginNotice` | `data.loginNotice` (string, default `""`) | optional notice text |
| requested email/provider | caller args (`requestedEmail`, `requestedProvider`) | used by dialog to explain which button to use |

`AuthLoginMethod` enum `[code]` `objs.txt`: `email` (`"email"`), `google` (`"google"`), `apple` (`"apple"`), `unknown` (`""` wire).

---

## 3. Session & authentication models

### 3.1 `PassportAuthResult`

Parsed from login payload (`data` map of `/session/submit/emaillogin` or `oauthlogin`) `[code]` `_passportAuthResultFrom`:

| Field | Wire type | Validation |
|---|---|---|
| `session` | string | must be non-empty string (else `FormatException`) |
| `isNewUser` | bool | must be bool (else `FormatException`) |

Client immediately sets the active session to `session`, fetches `GET /api/user/detail`, then persists the session under `AppCacheKey.authSession` (`auth.session`). Empty sessions are rejected with `ArgumentError("Session must not be empty.")`. `[code]`

### 3.2 `AuthUser`

Returned by `GET /api/user/detail` and `POST /api/user/profile/update` `[code]` `_$AuthUserToJson` / `_$AuthUserFromJson`.

| # | JSON key | Type | Default / fallback | Meaning / notes |
|---:|---|---|---|---|
| 1 | `uid` | int | required integer | User ID |
| 2 | `name` | string | `""` | Display name |
| 3 | `avatar` | string | `""` | Avatar URL |
| 4 | `gender` | string | `""` | Free-form/identity string (client profile validator defines allowed values) |
| 5 | `age` | string? | `""` | Stored as string in model (`IsType_String?`), e.g. `"25"` |
| 6 | `introduction` | string | `""` | Bio |
| 7 | `language` | string | `""` | Account UI language code (e.g. `en`) |
| 8 | `loginProvider` | string | `""` | Auth provider (e.g. `email`, `google`, `apple`) |
| 9 | `email` | string | `""` | Account email |
| 10 | `profileSetupRequired` | bool | `false` | New users must complete profile setup |
| 11 | `gems` | int | `_readGems`: `gems` if present else `redGems` else 0 | Primary/red gem balance (legacy alias `redGems`) |
| 12 | `redGems` | int? / int | non-negative; null tolerated | Red gem balance |
| 13 | `blueGems` | int | non-negative, default 0 | Blue gem balance |
| 14 | `dailyCheckin` | `DailyCheckinState?` | `null` | Daily check-in snapshot |
| 15 | `dailyTask` | `DailyTaskState?` | `null` | Daily task snapshot |
| 16 | `freeAsset` | int | 0 | Legacy free-asset counter (still serialized/parsed) |
| 17 | `freeEntitlements` | `UserFreeEntitlements?` | `null` | Remaining/total free AI actions |
| 18 | `firstPurchaseOfferCountdownSeconds` | int | 0 | Countdown for first-purchase offer (seconds) |
| 19 | `membership` | `UserMembershipSnapshot?` | `null` | Active membership snapshot |
| 20 | `pushPreferences` | `UserPushPreferences?` | `null` | Notification category toggles |
| 21 | `deleted` | bool | `false` | Account marked deleted |

`toJson` writes all 21 keys in this order and normalises `gems`/`redGems`.

### 3.3 `UserMembershipSnapshot`

| JSON key | Wire / enum type | Notes |
|---|---|---|
| `tier` | `UserMembershipTier` string: `none` \| `plus` \| `ultra` \| `expired` | Current tier |
| `provider` | `UserMembershipProvider` string: `stripe` \| `apple` \| `google` | Billing provider |
| `billingCycle` | `UserMembershipBillingCycle` string: `weekly` \| `monthly` \| `yearly` | Current cycle |
| `lastTier` | `UserMembershipTier` string | Previous tier |
| `lastBillingCycle` | `UserMembershipBillingCycle` string | Previous cycle |
| `expireTime` | int | Expiry timestamp (unit not pinned; treat as integer epoch; exact unit in Batch 2) |
| `autoRenew` | bool | Auto-renew enabled |
| `pendingChange` | `UserMembershipPendingChange?` | Scheduled plan change |

`tryParse` reads `tier`, `provider`, `expireTime`, `autoRenew`, `billingCycle`, `lastTier`, `lastBillingCycle`, `pendingChange`; returns null on invalid shape. `toJson` order: `tier`, `provider`, `billingCycle`, `lastTier`, `lastBillingCycle`, `expireTime`, `autoRenew`, `pendingChange`. `[code]` `isActiveWebMembership` helper exists (used by membership route guard).

### 3.4 `UserMembershipPendingChange`

| JSON key | Type | Notes |
|---|---|---|
| `plan` | `UserMembershipPlanTier` string: `plus` \| `ultra` | Target plan |
| `billingCycle` | `UserMembershipBillingCycle` | Target cycle |
| `effectiveTime` | int | Effective timestamp |

### 3.5 `UserFreeEntitlements`

All six fields are non-negative ints (defaults 0) `[code]`:

`inspirationFreeRemaining`, `inspirationFreeTotal`, `innerThoughtFreeRemaining`, `innerThoughtFreeTotal`, `memoryReelFreeRemaining`, `memoryReelFreeTotal`.

### 3.6 `UserPushPreferences`

| JSON key | Type | Notes |
|---|---|---|
| `productUpdates` | bool | Toggle category (also used as notification preference `category` key) |
| `eventsPromotions` | bool | Toggle category |
| `announcements` | bool | Toggle category |

`tryParse` is lenient on missing keys (bool default false). `toJson` order as above.

### 3.7 `DailyTaskState` and `DailyTaskItem`

`DailyTaskState` `[code]`:

| JSON key | Type | Notes |
|---|---|---|
| `redDot` | bool | Show red dot on tasks entry |
| `tasks` | `DailyTaskItem[]` | Task list |

`DailyTaskItem` `[code]`:

| JSON key | Type | Notes |
|---|---|---|
| `taskId` | string/int | Task identifier (used by `/api/user/daily-task/claim`) |
| `metric` | `DailyTaskMetric` wire: `round` \| `level_up` \| `gift_open` \| `purchase` | What counts toward progress |
| `progress` | int | Current progress |
| `target` | int | Required progress |
| `rewardSapphire` | int | Blue-gem/Sapphire reward amount |
| `status` | `DailyTaskStatus` wire: `to_finish` \| `claim` \| `finished` | Claim state |
| `jumpTarget` | `DailyTaskJumpTarget` wire: `home` \| `store` | Where tapping the task navigates |

### 3.8 `DailyCheckinState` and `DailyCheckinReward`

`DailyCheckinState` `[code]`:

| JSON key | Type | Notes |
|---|---|---|
| `todayClaimed` | bool | Checked in today |
| `canClaim` | bool | Claim available |
| `currentDay` | int | Current cycle day |
| `nextClaimDay` | int? | Next day index |
| `autoShow` | bool | Auto-show check-in dialog |
| `nextReward` | int | Next reward amount |
| `rewardMultiplier` | int/num | Multiplier applied to reward |
| `blueExpireDays` | int | Blue gem expiry days |
| `serverUtcDay` | string/int | Server day marker (string from `toJson`; parser tolerant) |
| `rewards` | `DailyCheckinReward[]` | 7-day (or cycle) reward list |

`DailyCheckinReward`: `day` (int), `amount` (int), `claimed` (bool). `fromJson` also accepts legacy aliases: `checkinDay`, `index` for `day`; `reward`, `rewardAmount`, `blueGems`, `gems`, `value` for `amount`. `toJson` writes canonical `day`, `amount`, `claimed`. `[code]`

Claim response (`/api/user/daily-checkin/claim`) fields read by client: `success`, `dailyCheckin`, `gems`, `redGems`, `blueGems`. `[code]`

Task claim response fields: `taskId`, `status`, `granted`, `rewardSapphire`, `blueExpireDays`. `[code]`

---

## 4. Startup status model

`GET /api/app/startup` → `data` parsed into `_StartupStatus` (implements `StartupStatus`) `[code]` `_startupStatusFrom` / `startup_status.dart`:

| JSON key | Type | Default | Notes |
|---|---|---|---|
| `supportedLanguages` | string[] | `[]` | Supported locale codes |
| `languageResources` | LanguageResource[] | `[]` | Each: `locale` (string), `nativeName` (string), `displayOrder` (int), `matchTags` (string[]), `bundle{url (https), sha256 (64 lowercase hex)}`; invalid entries are dropped (`hasRejectedEntries`) |
| `blocked` | bool | false | Hard block (startup gate) |
| `blockReason` | string | `""` | Reason shown on startup block screen |
| `forceUpgrade` | bool | false | Force app update |
| `forceUpgradeReason` | string | `""` | Reason shown on update prompt |
| `internalUser` | bool | false | Enables internal-user behaviors (debug proxy state + analytics) |
| `safeMode` | bool | false (`[inferred]` client default; live response omitted it on probe day) | Reduced-feature safety mode |

`StartupStatus.toString` format: `StartupStatus(blocked: ..., blockReason: ..., forceUpgrade: ..., forceUpgradeReason: ..., internalUser: ..., safeMode: ..., supportedLanguages: [...], languageResources: [...])`. `[code]`

**Live probe note `[probed]`:** production `/api/app/startup` returned the keys above **except `safeMode`**, and `languageResources[i].bundle.url` pointed at `https://cdn.whispy.ai/whispy/i18n/<locale>/<sha256>.json`. 20 locales: `en`, `zh-Hant`, `de`, `fr`, `it`, `es`, `pt`, `nl`, `cs`, `ru`, `fi`, `pl`, `hu`, `ro`, `nb`, `da`, `sv`, `tr`, `ja`, `ko`.

---

## 5. Common config models

`GET /api/common/v1/config` → `data` `[probed]` + `[code]` `common_config_models.dart` / `common_config_remote_datasource.dart`:

| JSON key | Type | Client handling |
|---|---|---|
| `tags` | string[] | Trimmed; list copied unmodifiable; used for character creation/search filters |
| `chatModes` | `CommonChatMode[]` | Required non-empty; each item must be an object with required trimmed `key` |
| `chatModes[].key` | string | e.g. `immersive`, `story`, `companion`, `daily` |
| `chatModes[].title` | string | Display name |
| `chatModes[].subtitle` | string | Display description |
| `chatModes[].iconUrl` | string | CDN icon URL |
| `chatModes[].price` | `{gems:int, unit:string, display:string}` | e.g. `{"gems":12,"unit":"message","display":"12 / msg"}` |
| `chatModes[].memoryFeeRate` | int | Memory fee percentage/rate |
| `chatModes[].replyLength` | `{min:int, max:int, unit:string, display:string}` | Reply length hint |
| `chatModes[].sort` | int | Sort order (client sorts by this) |
| `innerThoughtCostGems` | num? | Optional gem cost (live: 2) |
| `inspirationGenerateCostGems` | num? | Optional gem cost (live: 4) |
| `memoryReelGenerateCostGems` | num? | Optional gem cost (live: 100) |
| `membershipBenefits` | `{plus: TierBenefits, ultra: TierBenefits}` | Optional `tryParse`; unknown shape → default |
| `membershipBenefits.<tier>.*` | strings/bools | `monthlyGemAmount`, `isTransferSupported`, `checkinRewardMultiplier`, `chatPersonaLimit`, `customMemoryLimit`, `conversationMemoryLimit`, `dailyFreeInspirationReplyLimit`, `dailyFreeRegenerateLimit`, `pinnedCharacterLimit` (display strings; bool parsed leniently from `true`/`"true"`/`"1"`/`"yes"`), and booleans `characterCreation`, `fasterReply`, `advancedModel`, `earlyFeatureAccess` |
| `trackSwitchInfo` | `{mainSwitch: bool, purchase: bool}` | Optional; parsed from map |
| `minorExperimentHit` | bool | Present in live probe response; not read by `CommonConfig` remote mapper (analytics/other feature reads it elsewhere `[unknown]`) |

`CommonConfig` client object holds: chat modes (sorted, fixed list), tags (fixed list), the three gem costs, `membershipBenefits`, `trackSwitchInfo`. `[code]`

---

## 6. Push models

`PushInstallationSnapshot.toRequestBody` → body for `POST /api/notification/installation/sync` `[code]` `core/push/push_models.dart`:

| JSON key | Type | Notes |
|---|---|---|
| `fid` | string | Firebase installation ID (`firebase_app_installations`) |
| `registrationToken` | string? | FCM registration token |
| `permissionState` | string | Normalised permission state enum wire value (e.g. authorized/denied/notDetermined — exact wire strings in Batch 6 push deep dive) |

`unbind` body: `{ "fid": <string> }`. `[code]`

---

## 7. Local cache keys (`AppCacheKey`)

MMKV-backed `AppCache` enum; names shown as `(Dart identifier → wire key used in MMKV)` `[code]` `core/cache/cache_key.dart`, `objs.txt` `Obj!AppCacheKey@*`:

| Dart enum | Stored key | Used for |
|---|---|---|
| `authSession` | `auth.session` | Raw Passport session string (non-empty required) |
| `createBotCopyrightConfirmed` | `createBot.copyrightConfirmed` | Copyright confirmation flag in character creation |
| `formalChatGrantActionsShown` | `formalChat.grantActionsShown` | Flags for grant-action prompts |
| `formalChatMemoryEntryViewedUsers` | `formalChat.memoryEntryViewedUsers` | Users who saw memory entry |
| `formalChatCustomMemoryEntryViewedUsers` | `formalChat.customMemoryEntryViewedUsers` | Custom memory entry viewed |
| `formalChatMemoryReelEntryViewedUsers` | `formalChat.memoryReelEntryViewedUsers` | Memory reel entry viewed |
| `formalChatMemoryReelAnalytics` | `formalChat.memoryReelAnalytics` | Memory reel analytics state |
| `formalChatInspirationPayPromptSkippedUsers` | `formalChat.inspirationPayPromptSkippedUsers` | Pay prompt suppression for inspiration |
| `formalChatRegenerationPayPromptSkippedUsers` | `formalChat.regenerationPayPromptSkippedUsers` | Pay prompt suppression for regenerate |
| `formalChatInnerThoughtPayPromptSkippedUsers` | `formalChat.innerThoughtPayPromptSkippedUsers` | Pay prompt suppression for inner thought |
| `formalChatMemoryReelPayPromptSkippedUsers` | `formalChat.memoryReelPayPromptSkippedUsers` | Pay prompt suppression for memory reel |
| `homeFeedFirstPage` | `home.feed.firstPage` | Cached first page of home feed |
| `chatListFirstPage` | `chat.list.firstPage` | Cached first page of chat tabs |
| `searchRecentQueries` | `search.recentQueries` | Recent search queries |
| `surveyInviteShown` | `survey.inviteShown` | Survey invite shown flag |

Other local files/logical keys (via `JsonFileStore` / secure storage) `[code]`:

| Logical key | Store | Purpose |
|---|---|---|
| `settings` | JSON file | Locale preference etc. |
| `dreamie_language_initialization.json` | JSON file | Language runtime initialization record |
| `dreamie_language_directory.json` | JSON file | Cached language resource directory |
| `/language_packs` | directory | Downloaded language bundles |
| `runtime_analytics` | JSON file | `dreamie_sdk` internal analytics state |
| `push_runtime` | JSON file | Push runtime state (permission asked, tokens, etc.) |
| `internal_analytics_final_cuid` | secure storage | Cached final CUID |

---

## 8. Entity relationships (client view → inferred server schema)

```mermaid
erDiagram
    USER ||--|| WALLET : "gems/redGems/blueGems on AuthUser"
    USER ||--o| MEMBERSHIP : "membership"
    USER ||--o| DAILY_CHECKIN : "dailyCheckin"
    USER ||--o| DAILY_TASK : "dailyTask"
    USER ||--o| PUSH_PREFS : "pushPreferences"
    USER ||--o| FREE_ENTITLEMENTS : "freeEntitlements"
    USER ||--o{ CHARACTER : "owns/creates"
    USER ||--o{ CHAT : "has conversations"
    USER ||--o{ PERSONA : "chat personas"
    USER ||--o{ ORDER : "payments"
    USER ||--o{ NOTIFICATION_RECIPIENT : "official notifications"
    USER ||--o{ INVITATION : "invite codes/redemptions"
    CHARACTER ||--o{ CHAT : "characterId in chat/start"
    CHAT ||--o{ MESSAGE : "messages"
    CHAT ||--o| MEMORY_CONFIG : "memory config"
    CHAT ||--o{ MEMORY_REEL : "memory reels"
    CHAT ||--o{ CUSTOM_MEMORY : "custom memory"
    MESSAGE ||--o{ MESSAGE_VARIANT : "regenerate candidates"
    USER ||--o{ INSTALLATION : "push install (fid)"
```

This diagram reflects **client-side relations only**; exact server foreign keys, soft-delete rules and normalization are `[unknown]` and proposed in `30-rebuild/backend-blueprint.md`.

---

## 9. Models covered in feature deep-dives (planned)

- **Chat / messages:** `FormalChatDetail`, `ChatMessage`, `MessageCandidate`, SSE event payloads, `ChatPersona`, `CustomMemory`, `ChatMemoryConfig`, `MemoryReelDetail`, `IntimacyDetail`, `ChatReport` — from `features/chat/domain/formal_chat_models.dart`, `chat_persona.dart`, `custom_memory.dart`, `formal_chat_continue_event.dart`, `formal_chat_stream_failure.dart`.
- **Characters:** `CreateBotFormPayload`, `CharacterProfileDetail`, `CharacterProfilePreview`, `Bot`, `CreatedCharacterResult`, `UploadedCharacterImage` — from `features/create_bot/domain/create_bot_models.dart`, `features/character_profile/domain/*`, `features/home/domain/bot.dart`.
- **Payments:** `PaymentProductCatalog`, `GemsProduct`, `GooglePaymentVerificationRequest`, `ApplePaymentVerificationRequest`, `WebPaymentOrder*`, `MembershipProduct`, `MembershipPurchaseOperation`, `MembershipChangeOperation`, `MembershipPayInfo` — from `features/paywall/domain/*`, `features/membership/domain/*`.
- **Notifications/invitation/survey:** `OfficialNotification`, `InvitationModels`, `Survey*` — from their feature domain files.
