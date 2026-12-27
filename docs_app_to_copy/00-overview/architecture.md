# Architecture Overview

## 1. Target build facts

| Property | Value | Evidence |
|---|---|---|
| Application ID | `com.nexbase.whispy` | `[code]` XAPK manifest |
| Display name | Whispy | `[code]` XAPK manifest |
| Version | `1.7.11` / versionCode `162` | `[code]` XAPK manifest |
| Dart package (app) | `c2_app` | `[code]` all `package:c2_app/...` paths |
| Internal project name | `dreamie` (build path leak, `dreamie_*` storage files, `dreamie_sdk`) | `[code]` |
| Dart runtime | Dart 3.12.0 stable, AOT snapshot `41be3daaabd524b8aa7423bc24584957` | `[code]` Blutter log |
| Architecture split | `arm64-v8a` only for this analysis (`libapp.so` ≈ 17.5 MB, `libflutter.so` ≈ 11.6 MB) | `[code]` |
| Dart library count (app) | 483 `.dart` asm files, 21,984 functions | `[code]` Blutter output |
| Client-visible API endpoints | **87** unique paths | `[code]` (see `20-backend/endpoint-index.md`) |
| Supported UI languages | 20 (`en`, `zh-Hant`, `de`, `fr`, `it`, `es`, `pt`, `nl`, `cs`, `ru`, `fi`, `pl`, `hu`, `ro`, `nb`, `da`, `sv`, `tr`, `ja`, `ko`) | `[code]` `app_l10n.dart` + `[probed]` `/api/app/startup` |
| Build host leak | `file:///Users/ai/Documents/flutter/dreamie/app/.dart_tool/flutter_build/dart_plugin_registrant.dart` | `[code]` `pp.txt` string `[pp+0x50]` |
| Target artifact | Android `arm64-v8a` split (v1.7.11). The v1.7.12 APK on the same store listing is 32-bit `armeabi-v7a`; cross-platform (iOS/App Store) strings exist in shared code but are not part of this analysis. | `[code]` XAPK manifest, `startup_page.dart`, `survey_store_link.dart` |

The original project path (`Users/ai/Documents/flutter/dreamie/app`) and `c2_app` package name are codename artefacts. The runtime UI title passed to `MaterialApp` is literally `"C2"` `[code]` (`bootstrap/app.dart`), not "Whispy".

---

## 2. System context

```mermaid
flowchart LR
    subgraph Device["Android device (Flutter / Dart AOT)"]
        UI["Screens & widgets<br/>(features/*/presentation)"]
        State["Riverpod notifiers/controllers<br/>(features/*/application)"]
        Domain["Domain entities & repository interfaces<br/>(features/*/domain)"]
        Data["DataSources + repositories<br/>(remote / local / mappers)"]
        Net["BaseService + Dio stack<br/>cookie jar, DoH, interceptors"]
        Store["Local storage<br/>MMKV AppCache · JSON files · secure storage · image cache"]
        SDK["Device / 3rd-party SDKs<br/>Google & Apple sign-in · IAP · FCM · AppsFlyer · Facebook · Clarity · dreamie_sdk"]
        Hybrid["Hybrid web activities<br/>(in-app WebView + JS bridge)"]
    end

    subgraph Edge["Whispy infrastructure (hostnames from client)"]
        API["api.whispy.ai<br/>/api/* JSON + SSE"]
        Passport["passport.whispy.ai<br/>/session/* auth"]
        CDN["cdn.whispy.ai<br/>i18n bundles & media (URLs from responses)"]
        DoH["httpdns.whispy.ai/dns-query<br/>+ cloudflare-dns.com fallback"]
        AutoTrack["autotrack.whispy.ai<br/>dreamie_sdk internal analytics"]
        Link["link.whispy.ai<br/>Stripe web payment links"]
    end

    UI --> State --> Domain --> Data
    Data --> Net
    Data --> Store
    State --> SDK
    Net --> API
    Net --> Passport
    Net --> DoH
    API --> CDN
    Net --> AutoTrack
    Hybrid <--> Net
    Hybrid --> Link
```

**Evidence:** hosts `[code]` (`ApiRuntimeConfig.fromEnvironment`, DoH config JSON in `base_service.dart`, `HybridApiHeaderOverrides`, `ClientApiError` etc.); `cdn.whispy.ai` and 20-language list `[probed]`; `autotrack.whispy.ai` `[code]` `pp.txt` `Obj!InternalAnalyticsAppProfile` and `internal_analytics_environment_config.dart`.

### Host responsibilities

| Host | Purpose | Evidence |
|---|---|---|
| `https://api.whispy.ai` | Main JSON API (`/api/...`) and SSE streams | `[code]`, `[probed]` |
| `https://passport.whispy.ai` | Auth/session endpoints (any path starting `/session/`) | `[code]` `ApiRuntimeConfig.baseUrlForPath` |
| `https://httpdns.whispy.ai/dns-query` | DNS-over-HTTPS resolver #1 (priority), bootstrap IPs `43.130.170.31`, `43.130.170.247`, `47.253.100.144`, `47.253.42.72` | `[code]` `_createDio` |
| `https://cloudflare-dns.com/dns-query` | DoH fallback, bootstrap IPs `1.1.1.1`, `1.0.0.1` | `[code]` |
| `https://autotrack.whispy.ai/log/whispy_app` | Internal analytics ingest used by `dreamie_sdk` (profile also has `/log/app_test`) | `[code]` `pp.txt` |
| `https://link.whispy.ai` | Accepted origin for Stripe checkout links (`/jump?...`), plus alternate `link-build-wp.suanshubang.cc` for redaction regex | `[code]` `third_party_payment.dart`, `sensitive_log_redactor.dart` |
| `cdn.whispy.ai` | Asset/bundle URLs returned by the API (`https://cdn.whispy.ai/whispy/i18n/...`, icons, images) | `[probed]` responses |
| `https://www.whispy.ai` | EULA (`/EULA`), hybrid page map `/events/static/pageMap.json`; `https://whispy.ai/terms`, `/privacy` | `[code]` |
| `https://play.google.com/store/apps/details?id=com.nexbase.whispy` | Store/update links (Android) | `[code]` |

Runtime overrides: `RuntimeNetworkConfig` can override API and Passport base URLs (`apiBaseUrlOverride`, `passportBaseUrlOverride`) and normalises them (must look like a URL scheme, default scheme `https://`, trailing slashes trimmed) `[code]` `runtime_network_config.dart`. Normal builds use the defaults above.

---

## 3. Client layer model

The Dart app is a **feature-first Flutter app** with a consistent four-layer shape per feature:

```
features/<feature>/
  application/   Riverpod notifiers, immutable state, analytics catalogues/events, coordinators, policies
  domain/        Immutable models, repository interfaces, enums, validators
  data/          Remote/local datasources (HTTP calls), repository implementations, JSON mappers, cache stores
  presentation/  Pages, widgets, providers (wiring), input formatters
```

`[code]` directory tree of `blutter_out/asm/c2_app/` (483 files).

### 3.1 Layers

| Layer | Responsibility | Key libraries / examples |
|---|---|---|
| **Bootstrap / composition** | App-wide singletons, provider overrides, `MaterialApp.router`, route table, guards, global lifecycle widgets | `bootstrap/*`, `main.dart`, `app_bootstrap.dart`, `app.dart`, `app_provider_overrides.dart`, `router/*` |
| **Presentation** | Flutter widgets, Cupertino/custom page transitions, forms, dialogs, bottom sheets. Pages watch providers; no direct HTTP calls. | `features/*/presentation`, `shared/presentation`, `l10n/*`, `flutter_riverpod`, `go_router` |
| **Application** | Notifiers/controllers (mostly `Notifier`/`AsyncNotifier` style), immutable states, operation progress, analytics events, paywall policies, SSE send coordination | `auth_notifier.dart`, `formal_chat_notifier.dart`, `home_feed_notifier.dart`, etc. |
| **Domain** | Pure data models (often `freezed`/manual `fromJson`/`toJson`), repository contracts, enums with explicit wire values | `auth_session.dart`, `formal_chat_models.dart`, `create_bot_models.dart` |
| **Data** | Remote datasources extend/use `BaseService`; local datasources use `AppCache` (MMKV) / `JsonFileStore`; repository impl combines both and maps DTO ↔ domain | `*_remote_datasource.dart`, `*_repository_impl.dart`, `*_mapper.dart` |
| **Core** | Cross-cutting infrastructure: network, cache, storage, l10n runtime, push, observability, media pick/crop/upload, payment gate, hybrid web activities, attribution, runtime context/CUID, platform helpers, logging, errors/result | `core/*` |
| **Shared** | Shared domain formatters and presentation atoms (dialogs, toasts, cards, loading/error/empty states, Markdown renderer wrapper, web view page, analytics recorder mixin, business event tracker) | `shared/*` |

### 3.2 State management and data flow

- **Riverpod** (`flutter_riverpod` + `riverpod`) is the only state layer. Providers are declared in `providers.dart` files per feature and in `bootstrap/app_providers.dart` / `app_provider_overrides.dart`; notifier classes use generated plumbing (`AsyncNotifier`, family/autoDispose variants, `Ref.read/watch`). `[code]`
- **Dependency direction:** `presentation → application (provider/notifier) → domain repository interface → data repository impl → data source → BaseService or local store`. `[code]` e.g. `AuthNotifier` reads `authRepositoryProvider` → `AuthRepositoryImpl` → `HttpAuthRemoteDataSource` + `AuthLocalDataSource`.
- **Providers for infrastructure** are overridden in `ProviderScope.overrides` at boot (see `10-frontend/bootstrap-and-runtime.md`), e.g. `languageRuntimeProvider`, `appLoggerProvider`, `localImagePickerProvider`, `settingsFileStoreProvider`, push runtime providers.
- **Analytics** is a first-class application-layer concern: many features have `*_analytics_catalog.dart` and `*_analytics_events.dart` defining typed event schemas + validation; events are recorded through `shared/presentation/analytics_recorder.dart`, `owned_analytics_recorder.dart`, and `dreamie_sdk` / Firebase / AppsFlyer / Facebook / Clarity adapters. `[code]`
- **Immutable state with copyWith** appears in notifier states; many models carry explicit `toJson/fromJson` with strict validation and fallbacks (e.g. `AuthUser.fromJson`). `[code]`

### 3.3 Navigation

- **go_router** with a single `GoRouter` built by `appRouterProvider`, platform-adaptive pages (`_ProfileSwipePage`/custom route classes), route guards driven by `AuthState` (`isLoading`, `user`, `startupStatus`) and a membership notice queue. `[code]`
- **App shell** (`bootstrap/shell/app_shell.dart`) is a bottom-tab scaffold with three tabs: **Home**, **Chats**, **ME** (localised labels/assets `assets/tab_bar/*`). `[code]`
- **Native entry routes** are aliases mapped by `_withNativeEntryRoutes` onto main routes (for push/deep links): `/native/chats/:chatId` → `/chat/conversations/:chatId`, `/native/characters/:characterId`; `/native/entry?...` is normalised to an app path by `AppRoutes.nativeEntryPath`. `[code]`
- **Membership route guard** (`bootstrap/router/membership_route_guard.dart`) watches the user's membership snapshot (`isActiveWebMembership`) and consumes `membership_notice` query notices (redirecting to `/my?membership_notice=<id>`). `[code]`

Full route table (literal paths from `bootstrap/router/app_router.dart` + helpers in `routes.dart`) `[code]`:

| Route |Purpose |
|---|---|
| `/startup` | Startup gate / blocked / force-upgrade / splash screen |
| `/login`, `/login/email`, `/login/email-code` | Login methods, email entry, email code entry/verification |
| `/home` | Home shell tab (feed) |
| `/home/bots/:characterId` | Character profile (public/feed side) |
| `/home/search` | Search results/input |
| `/chat` (shell) | Chats tab root |
| `/chat/conversations/:chatId` | Formal chat conversation |
| `/chat/conversations/:chatId/search` | In-conversation message search |
| `/chat/conversations/:chatId/memory` | Conversation memory screen |
| `/chat/conversations/:chatId/memory/about` | Memory explainer/about |
| `/chat/conversations/:chatId/custom-memory` | Custom memory editor |
| `/chat/conversations/:chatId/intimacy` | Intimacy detail |
| `/chat/memory-reels` | Memory reel list (query `chatId`) |
| `/chat/memory-reels/:memoryReelId` | Memory reel viewer |
| `/chat/system-notifications` | Official notification list |
| `/chat/system-notifications/:recipientId` | Official notification detail |
| `/create` | Character creation flow |
| `/create/characters/:characterId/edit` | Edit owned character |
| `/my` | ME shell tab |
| `/my/bots/:characterId` | My character profile |
| `/my/paywall` | Gem paywall / store (query `show_from`) |
| `/my/membership` | Membership subscription page (query `tier`, `billing_cycle`, `entry_source`) |
| `/my/personas/new`, `/my/personas/:personaId/edit` | Chat persona editor |
| `/my/settings` (+ `/about`, `/account`, `/feedback`, `/notifications`) | Settings pages |
| `/survey` | Survey questionnaire |
| `/activity/:pageId` | Hybrid web activity page |
| `/native/characters/:characterId`, `/native/chats/:chatId` | Native entry aliases |
| `/` | Root (redirects based on state; see startup doc) |

Route helper methods in `AppRoutes` build typed URLs with query parameters, e.g. `emailLoginWithEmail(email)`, `emailCodeWithEmail(email)`, `chatConversation(chatId)`, `chatMemory/MemoryAbout/Intimacy/MessageSearch/CustomMemory(chatId)`, `memoryReels(chatId)`, `memoryReelViewer(memoryReelId, chatId)`, `botProfile(characterId)`, `myBotProfile(characterId)`, `editCharacter(characterId)`, `editPersona(personaId)`, `membershipWithSelection(tier, billingCycle, entrySource)`, `paywallFromInsufficientBalance()` (`show_from=1`), `paywallFromProfile()` (`show_from=2`), `paywallFromHybridActivity()` (`show_from=hybrid_activity`), `hybridActivity(url, source)`, `hybridMembership(tier)`, `systemNotificationDetail(recipientId)`, `nativeChatConversation(chatId)`, `nativeCharacterProfile(characterId)`. `[code]` `bootstrap/router/routes.dart`

### 3.4 Feature inventory

Counts are Blutter function counts (`// ** addr` entries) and unique endpoint paths referenced by that feature's datasources (`[code]`).

| Feature | Files | Functions | Endpoints owned | Main responsibilities |
|---|---:|---:|---:|---|
| `auth` | 23 | 405 | 8 | Startup status, email code login, email login, OAuth (Google/Apple) via Passport, session persistence/restore, profile update & completion, language update, account deletion, logout, auth state machine, operation progress & analytics |
| `home` | 20 | 233 | 1 | Home feed (`/api/home/feed`), pagination & first-page cache, bot local model/records, activity targets (hybrid cards) |
| `search` | 15 | 171 | 1 | Search (`/api/home/search`) + pagination with `sid`, recent-query local store, analytics |
| `create_bot` | 11 | 291 | 8 | Character creation/editing form state machine, draft get/save/clear, image upload, create/update mutations, config/tags from common config, rejection handling |
| `character_profile` | 14 | 149 | 4 | Character detail, favorite/unfavorite, report reasons/content, profile page & pop result |
| `profile` | 17 | 507 | 8 | ME page, my/favorited characters, favorite toggles, delete character, daily check-in & daily tasks claims, user config, avatar upload/coordination, persona section |
| `chat` | 95 | 2,518 | 35 | Conversation tabs (list/pin/delete), formal chat model/state/send coordinator, SSE streaming completion/continue/retry/regenerate, message edit/delete/history/search, chat modes, enter actions, inspiration generation, inner thought unlock, intimacy detail/gift, memory config, custom memory, memory reels, chat personas, reports, local caches/flags |
| `common_config` | 5 | 33 | 1 | Remote config: tags, chat modes & prices, membership benefits, gem costs, track switches |
| `wallet` | 3 | 20 | 0 | Wallet balance state projected from `AuthUser` (`redGems`/`blueGems`/`gems`) + refresh hooks; no datasource of its own |
| `paywall` | 23 | 293 | 7 | Gem product catalog, Google/Apple IAP verification, IAP order create/status polling, Stripe web payment link flow/polling, payment method picker, pending recovery, payment adapters (Core/StoreKit/Google) |
| `membership` | 16 | 267 | 6 | Subscription product catalog, purchase/change operation creation, Apple/Google subscription verification, order status, subscription runtime/payment delegate & analytics |
| `invitation` | 13 | 82 | 2 | Invitation detail, redeem code, code input formatter, invitation section widget |
| `notification` | 17 | 156 | 4 | Official notification summary/list/detail/preferences, analytics, action resolver (deep link to chats/reels/etc.), settings page |
| `survey` | 16 | 165 | 3 | Survey check/action/submit, questionnaire controller, home trigger & invite marker store, store review link |
| `settings` | 20 | 206 | 2 | Locale preference storage/resolution, feedback submission + screenshot upload, settings external links, about/account/app/notification settings pages, legal links |
| **Core (non-feature)** | ~140 | — | 4 (+push 2) | Network, cache/storage, l10n runtime, push, observability, media pick/crop/upload, payment gate, hybrid activity, attribution backend reporter, runtime CUID/context/network proxy, logging, errors/results, platform helpers |

Cross-feature endpoint reuse: `/api/character/detail` is used by both `character_profile` and `create_bot`; favorite/unfavorite endpoints by both `character_profile` and `profile`; `/api/common/v1/config` by `common_config` and `create_bot`; Apple/Google receipt verification & order status by both `paywall` and `membership`; `/api/notification/installation/{sync,unbind}` by `core/push`. `[code]`

### 3.5 Core services inventory

| Area | Files / classes | Summary |
|---|---|---|
| **Network** | `core/network/*`: `BaseService`, `ApiRuntimeConfig`, `ApiRuntimeState`/`RuntimeApiCommonParamsProvider`, `RuntimeSessionCookieInterceptor`, `NetworkError*`, `NetworkDebugLogging*`, `RequestAnalytics`, `HybridApiClient`, `SseFrameParser`, `NetworkConnectivityProbe` | HTTP client, common params, auth cookie, error mapping, logging redaction, network request analytics, hybrid bridge, SSE parsing. Detailed in `10-frontend/networking.md`. |
| **Cache/storage** | `AppCache` (MMKV), `MmkvCacheStore`, `JsonFileStore`, `AppImageCacheManager` (`flutter_cache_manager` + custom filesystem) | MMKV string/JSON cache keyed by `AppCacheKey`; async JSON file store in app support/documents dirs (settings, language dirs, runtime analytics); image disk cache with fallback/notice events. |
| **Localization runtime** | `core/l10n/*`, `l10n/*`, `bootstrap/l10n/*` | 20-locale generated translations (including English); runtime language directory from `/api/app/startup`; language packs downloaded from bundle URLs, hash-validated, cached, hot-swapped at runtime. |
| **Push** | `core/push/*`, `bootstrap/push/*`, `firebase_messaging` | FCM background handler, registration token sync/unbind, permission state, pending-route navigation, foreground refresh signals. |
| **Observability** | `core/observability/*`, `bootstrap/observability/clarity/*`, `dreamie_sdk` | Internal analytics (`dreamie_sdk`), Firebase Analytics/Crashlytics, Clarity (`xmm2di5g8h` `[code]`), request analytics, owned analytics recorder. |
| **Media** | `core/media/*` | Image picker, cropper, compressor, metadata, local crop workspace, remote upload (`/api/userprofile/uploadimg`), image URL policy. |
| **Payment** | `core/payment/store_purchase_gate.dart`, `features/membership/presentation/membership_subscription_runtime_bootstrap.dart`, `payment_pending_recovery_bootstrap.dart` | Platform purchase gating and pending-order recovery orchestration. |
| **Hybrid web** | `core/hybrid/*`, `core/network/hybrid_api_client.dart`, `bootstrap/hybrid/*` | In-app WebView activities with `window.hybrid` style JS bridge, validated native API requests, header overrides, prewarm/monitor, analytics, global activity route `/activity/:pageId`. |
| **Attribution** | `core/attribution/*`, `dreamie_sdk` attribution clients (AppsFlyer, Facebook) | Device/attribution identifiers and backend `/api/track/report`; AppsFlyer & Facebook app events via SDKs. |
| **Runtime context** | `core/runtime/*` | CUID resolution (secure storage cache, platform source, fallback), device/locale/timezone/package snapshot used for common params; `PlatformClientRuntimeContextProvider`. |
| **Errors/results** | `core/errors/*`, `core/result/result.dart`, `core/logging/*` | `AppException`/`Failure`/`Result` types, `NetworkException`, safe logging and redaction (`SensitiveLogRedactor`). |

---

## 4. Stores and local persistence

| Store | Technology | Keys / files | Evidence |
|---|---|---|---|
| **AppCache** | MMKV (`libmmkv.so`, `mmkv` Dart package) via `AppCache` façade; initialised in bootstrap before SDK init | `AppCacheKey` values: `auth.session`, `createBot.copyrightConfirmed`, `formalChat.grantActionsShown`, `formalChat.memoryEntryViewedUsers`, `formalChat.customMemoryEntryViewedUsers`, `formalChat.memoryReelEntryViewedUsers`, `formalChat.memoryReelAnalytics`, `formalChat.inspirationPayPromptSkippedUsers`, `formalChat.regenerationPayPromptSkippedUsers`, `formalChat.innerThoughtPayPromptSkippedUsers`, `formalChat.memoryReelPayPromptSkippedUsers`, `home.feed.firstPage`, `search.recentQueries`, `survey.inviteShown`, `chat.list.firstPage` | `[code]` `cache_key.dart`, `objs.txt` `Obj!AppCacheKey@*` |
| **JsonFileStore** | JSON files in application support/documents directory (with fallbacks) | `settings` (locale preference), `dreamie_language_initialization.json`, `dreamie_language_directory.json`, language packs under `/language_packs`, `runtime_analytics` (dreamie_sdk), `push_runtime` (push runtime state) | `[code]` `app_bootstrap.dart`, `language_runtime_composition.dart`, `dreamie_sdk_bootstrap.dart`, `push_runtime_composition.dart`; file name `settings` passed to `JsonFileStore._fileNameForKey` |
| **Secure storage** | `flutter_secure_storage` | CUID related keys; `PlatformCuidCacheStore` writes `internal_analytics_final_cuid`; `FlutterCuidSecureStorageAdapter` | `[code]` `platform_cuid_cache_store.dart`, `platform_cuid_source.dart` |
| **Cookie jar** | `cookie_jar` in-memory `CookieJar()` shared statically by `ApiServiceContext` | Synthetic session cookie written by `RuntimeSessionCookieInterceptor`; cookies from `Set-Cookie` stored by `CookieManager` | `[code]` `base_service.dart` `_sharedCookieJar` |
| **Image cache** | `flutter_cache_manager` + custom filesystem in app cache dirs | Cached remote images/videos | `[code]` `core/cache/app_image_cache_manager.dart` |
| **In-memory session token** | Static late String at Blutter field-table offset `0x10e4` | Current Passport session value; set on login/save and restored on session restore; cleared on logout/clear | `[code]` `auth_local_datasource.dart`, `auth_repository_impl.dart`, `runtime_session_cookie_interceptor.dart` |
| **Saved SQLite/sqflite** | `sqflite` packages are present in the snapshot, but no `c2_app` library directly opens a database in the recovered code | — | `[code]` package list; direct usage `[unknown]` (likely transitive / plugin registration) |

---

## 5. End-to-end request flow (typical screen)

```mermaid
sequenceDiagram
    participant U as User
    participant P as Page/Widget
    participant N as Notifier (Riverpod)
    participant R as Repository impl
    participant D as Remote data source
    participant B as BaseService/Dio
    participant S as api.whispy.ai

    U->>P: taps action
    P->>N: method call (e.g. loadMore())
    N->>N: state = loading
    N->>R: repository method
    R->>D: fetch DTO params
    D->>B: get(path, query) / post(path, body)
    B->>B: merge common params + requestId
    B->>B: session cookie interceptor → CookieManager
    B->>S: HTTPS request (DoH-resolved)
    S-->>B: 200 {errNo, errMsg, data}
    B-->>D: Response
    D->>D: validate envelope; map DTO → domain
    R-->>N: domain result
    N->>N: state = data / error (typed exception)
    N-->>P: rebuild
```

Failure path: non-zero `errNo` is converted into `NetworkException(kind: business)` by `NetworkErrorInterceptor`/`NetworkErrorMapper`; HTTP/transport failures become `http-<status>` / `network-*` errors; callers either show localised messages or react to specific codes (e.g. `4001` clears an invalid cached session on startup, `2031` raises `AuthLoginConflictException` and opens the login-conflict dialog). `[code]`

---

## 6. Third-party services and SDK integration points

Dart-side packages observed in the AOT snapshot (full list in `90-appendix/dart-libraries.md`):

- **Auth:** `google_sign_in` (v7-style `GoogleSignIn.instance` authenticate API), `sign_in_with_apple`.
- **Messaging/analytics:** `firebase_core`, `firebase_analytics`, `firebase_crashlytics`, `firebase_messaging`, `firebase_app_installations`, `appsflyer_sdk`, `facebook_app_events`, `clarity_flutter` (project ID `xmm2di5g8h` `[code]` — **SENSITIVE client-exposed**), internal `dreamie_sdk`.
- **Payments:** `in_app_purchase` (Android + StoreKit), Stripe via web checkout link (`link.whispy.ai`) opened in browser/webview.
- **Web content:** `flutter_inappwebview`, `webview_flutter`, custom `hybrid` package.
- **Media:** `image_picker`, `image_cropper`, `video_player`, `flutter_svg`, `cached_network_image`, `flutter_markdown_plus`.
- **Platform/utilities:** `device_info_plus`, `package_info_plus`, `connectivity_plus`, `url_launcher`, `app_links`, `path_provider`, `flutter_timezone`, `flutter_secure_storage`, `mmkv`, `sqflite_common`, `jni`, `crypto`, `uuid`, `xxh3`, `archive`.

Configuration values for Firebase/AppsFlyer/Facebook (project IDs, app IDs, client IDs, hashes) are mostly injected through native resources (`google-services.json`/`AndroidManifest`/Info.plist equivalents) rather than hardcoded in Dart; the full extraction is planned for `90-appendix/sensitive-client-config.md`.

---

## 7. What is *not* in this document

- Android/Kotlin host classes, PairIP wrapper, manifest providers, native libraries (`libmmkv.so`, `libdartjni.so`, `libdatastore_shared_counter.so`) — intentionally out of scope for the "Dart app only" pass.
- Server implementation details (real DB, AI model providers, moderation pipeline, actual rate limits) — not observable from the client; marked `[unknown]` and addressed as rebuild recommendations in `30-rebuild/backend-blueprint.md`.
