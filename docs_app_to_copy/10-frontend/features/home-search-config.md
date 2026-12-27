# Feature Deep-Dive — Home Feed, Search & Remote Config

Scope: home feed (`features/home`), character search (`features/search`), shared remote config (`features/common_config`) and how they combine with bootstrap/auth.

Sources: `features/home/**`, `features/search/**`, `features/common_config/**`, `bootstrap/router/*`. `[code]` unless tagged otherwise; model summaries supplement `../20-backend/data-models.md`.

---

## 1. Remote config (`common_config`)

### 1.1 API contract — `GET /api/common/v1/config`

Public (`[probed]`), no business params; response `data` = `CommonConfig`. Client parses (`_configFromResponse`):

| Field | Required | Type / notes |
|---|---|---|
| `chatModes` | yes | Array; each item must be an object with non-empty trimmed `key`; fields `title`, `subtitle`, `iconUrl`, `price{gems,unit,display}`, `replyLength{min,max,unit,display}`, `memoryFeeRate`, `sort`. Client sorts by `sort`. |
| `tags` | yes (list) | Array of strings, trimmed; copied unmodifiable. |
| `innerThoughtCostGems` | optional | Non-negative number; null if absent/invalid. |
| `inspirationGenerateCostGems` | optional | Non-negative number. |
| `memoryReelGenerateCostGems` | optional | Non-negative number. |
| `trackSwitchInfo` | optional | `{mainSwitch: bool, purchase: bool}` (missing → defaults/false). |
| `membershipBenefits` | optional | `{plus: {...}, ultra: {...}}` parsed leniently by `MembershipBenefitsConfig.tryParse` (see `data-models.md`); booleans accept `bool`, `"true"/"1"/"yes"`, numbers. |

Probe values (2026-12-27): tags 12, chat modes 4 (`immersive` 12 gems/msg, `story` 8, `companion` 8, `daily` 4), `innerThoughtCostGems=2`, `inspirationGenerateCostGems=4`, `memoryReelGenerateCostGems=100`, plus `minorExperimentHit=false`. `[probed]`

### 1.2 Client state

- `HttpCommonConfigRemoteDataSource.fetchConfig()` → `GET /api/common/v1/config`, strict validation (throws `network-unexpected-response` / parse errors on bad shape).
- `CommonConfigRepositoryImpl.ensureFresh({forceRefresh})` → returns cached/in-memory config if still fresh, otherwise fetches; maps failures to failure codes (e.g. `network-unexpected-response`).
- `CommonConfigNotifier.ensureFresh({forceRefresh})` (`features/common_config/application/common_config_providers.dart`) is consumed by home, create-bot, chat, paywall and membership screens to get tags, chat modes/prices, gem costs, membership benefits and track switches.
- No dedicated persistent cache key for common config was found (in-memory provider cache; refetched as needed). `[code]`/`[inferred]`

Consumers:

| Consumer | Uses |
|---|---|
| Create-bot | `tags` (tag selection rules), maybe identity lengths via config `[unknown]` |
| Chat | `chatModes` (mode picker, prices, reply length), memory fee rate, gem costs for inspiration/inner-thought/memory reels; `trackSwitchInfo` gates features |
| Paywall/membership | `membershipBenefits`, gem pack/offer display, track switches (`purchase`) |
| Home / Me | track switches (e.g. purchase entry), feature visibility |

---

## 2. Home feed (`features/home`)

### 2.1 API contract — `GET /api/home/feed`

- Query: `cursor` (optional; client sends cursor or empty/absent for first page; `pageSize` not sent by this datasource — server default).
- Response `data` (strict parser `_pageFromResponse`):
  - `list` (required array) — character items:
    - `characterId`, `name`, `profile` (description), `identity`, `image` (main image; legacy/alias), `avatar`, `cover`, `originalImage`, `tags` (string[]), `heat` (int), `favorited` (optional bool), `recsid` (optional string), `sceneQueue` (optional list/map; exact type `[unknown]`).
  - `cursor` (next cursor; string), `hasMore` (bool), `empty` (bool).
  - `activityCards` (optional array) — in-feed promotional/activity cards: `position` (int), `title`, `imageUrl`, `displayStartAt`, `displayEndAt`, `target` (string), `type` (string), `value` (string), `params` (map), `countdown` (bool/map?), `enabled` (bool), `endAt` (timestamp). Cards point to hybrid web activities (`/activity/:pageId`) or app destinations; `HomeFeedActivityTarget`/`app_router.dart` resolve them via `openHomeActivityTarget` / `openActivityLink`. `[code]` (exact target semantics `[inferred]`).
- Client validates `heat` as int, `tags` as string list, `hasMore`/`empty` as bool; unknown/bad fields fail with `Home feed response field <x> was invalid.`

### 2.2 State & notifier (`HomeFeedNotifier` / `HomeFeedState`)

`HomeFeedState` fields (`HomeFeedState.copyWith`) `[code]`:

`characters`, `cursor`, `hasMore`, `isEmpty`, `hasLoadedInitial`, `isInitialLoading`, `isLoadingMore`, `initialError`, `loadMoreError`, `refreshError`, `remoteSnapshotTrusted`, `activityCards`, `snapshotNamespace` (plus internal feed visit/session ids).

Methods:
- `loadInitial({preserveExisting})`: loads first page (cursor null). On failure records `initialError`; on success replaces list/cursor/hasMore/activityCards and updates first-page cache. `preserveExisting` keeps existing items visible during revalidation.
- `loadMore()`: requires `hasMore` and a cursor; appends page, updates cursor/hasMore; failures → `loadMoreError` (non-destructive, list stays).
- `refreshFromPull()`: refresh first page; failure → `refreshError`; keeps existing items on error.
- `removeCharacter(characterId)`: optimistic/local removal after character deletion/unfavorite events.
- `build()`: initialises/seeds from cache if valid and trusted; exposes initial state.

First-page cache (`HomeFeedFirstPageCacheStore`) `[code]`:
- Stored in MMKV under key **`home.feed.firstPage`** (`AppCacheKey.homeFeedFirstPage`).
- Envelope: `{schemaVersion, namespace, updatedAt, page}`; `page` = `{characters|cursor|hasMore|empty}` with character fields `characterId, image, name, tags, profile, heat, avatar, cover, originalImage, identity, favorited, recsid, sceneQueue`.
- Cache is namespaced (namespace likely user id/account + app version, exact composition `[unknown]`) and validated (`Home feed cache field <x> was invalid.`); `remoteSnapshotTrusted` tracks whether remote refresh succeeded for current namespace.
- Cache is cleared on user-scoped state cleanup (`home` scope) and when namespace/identity changes.

Flow: when Home opens, notifier loads first page, falls back to cached first page (instant UI) until remote returns; pull-to-refresh resets; pagination fetches with cursor; server defines ranking and `heat` updates.

### 2.3 UI

- `presentation/pages/home_page.dart`: feed list of `HomeFeedCharacterCard` (`widgets/home_feed_character_card.dart`) showing avatar/cover, name, heat, tags/profile; tapping opens `/home/bots/:characterId`; search entry → `/home/search`; create-bot entry → `/create`; activity cards rendered from `activityCards`; pull-to-refresh; infinite scroll triggers `loadMore()`; error/retry banners; refresh current user for tab etc. `[code]`/`[inferred]`
- `bootstrap/home/home_modal_coordinator.dart` coordinates modal navigation/return events from home cards (e.g. search/create/profile overlays). `[code]`
- `Bot` / `BotRecord` / `bot_local_datasource.dart`: legacy/local bot record model persisted as JSON under logical file key `bots` (`BotRecord` fields: `id, name, shortNumber, createdAtEpochMs, avatarUrl, theme, shortDescription, welcomeMessage, systemPrompt, tags, followerCount, age, occupation, gender, extensions, source`); used for local/offline bot records. `[code]` (current server feed uses new character models).

---

## 3. Search (`features/search`)

### 3.1 API contract — `GET /api/home/search`

Initial search query params: `query` (string; also optional cursor if preloading `[inferred]`). Load-more: `sid`, `cursor`.

Response `data` (`_pageFromResponse`):

| Field | Type | Notes |
|---|---|---|
| `list` | array (required) | Character items: `characterId`, `name`, `profile`, `avatar`, `cover` (optional), `age` (string/int `[unknown]`), `identity`, `tags` (string[]). |
| `sid` | string | Search session id; chosen by server. `loadMore` sends it; client validates returned `sid` equals requested: error string `"Search response sid did not match the requested search."` |
| `cursor` | string | Next cursor |
| `hasMore` | bool | required |
| `empty` | bool | required |
| `total` | int | non-negative required (result total) |

### 3.2 State & notifier (`SearchNotifier` / `SearchState`)

`SearchState` fields `[code]`: `query`, `characters`, `characterSourcePages`, `sid`, `cursor`, `hasMore`, `isEmpty`, `hasLoadedInitial`, `isInitialLoading`, `isLoadingMore`, `initialError`, `loadMoreError`, `loadedPage`, `resultTotal`, `clearBlockedQuery`.

Methods:
- `search(query, {preserveExisting})`: debounced/triggered query; resets pagination, sets loading, calls repository `search(query)`; on success stores `sid`, cursor, items, total, pages; on failure sets error. Failure code **`4101018`** is treated as a **blocked search failure** (`_isBlockedSearchFailure`) → sets `clearBlockedQuery` so UI clears query/input (likely content-policy/blocked-query response; exact server meaning `[unknown]`).
- `loadMore()`: requires sid/cursor/hasMore; calls repository `loadMore(sid, cursor)`; appends; validates `sid`; errors set `loadMoreError`.
- `reset()`: clears search state and input.
- `removeCharacter(characterId)`: removes item across result pages after deletion/favorite changes.

Recent queries (`RecentSearchStore`) `[code]`:
- Stored in MMKV under `search.recentQueries` (`AppCacheKey.searchRecentQueries`) as JSON `{schemaVersion, items}`; read/written by `RecentSearchNotifier` / search page. Likely capped list (exact cap `[unknown]`). Cleared by user-scoped state cleanup (`search` scope).

### 3.3 UI

- `search_page.dart`: `SearchInputField` with submit/debounce, recent searches list, results view (`SearchResultsView`, `SearchResultTile`) with avatar, name, age/identity/tags/profile; tapping opens character profile; pull-to-refresh/load-more; empty/error states. `[code]`/`[inferred]`

---

## 4. Rebuild notes

1. Seed remote config in DB/Redis; `GET /api/common/v1/config` must return strict shapes (`chatModes[].key` non-empty, numeric gems, sorted by `sort`).
2. Home feed: implement cursor-paginated ranked character feed; include every field validated by `_pageFromResponse`; emit `cursor`, `hasMore`, `empty`, and optional `activityCards` with valid timestamps/targets. Server-side keep `heat` current and `favorited` per-user when authenticated.
3. Search: initial query returns a new `sid`; page follow-ups require the same `sid` and `cursor`; include `total`; reject/flag blocked queries consistently (define a business code mapped to client 4101018 behaviour).
4. Cache first pages client-side under `home.feed.firstPage` with schema version + account namespace; clear on account switch/logout.
5. Recent searches stay local-only (`search.recentQueries`), never sent to server.
