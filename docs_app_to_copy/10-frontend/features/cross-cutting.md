# Feature Deep-Dive — Cross-Cutting Subsystems

Scope: hybrid web activities, attribution & analytics, observability/logging, native navigation/deep links, age assurance gate, runtime context/CUID, app-shell background behaviours.

Sources: `core/hybrid/**`, `bootstrap/hybrid/**`, `core/network/hybrid_api_client.dart`, `core/attribution/**`, `bootstrap/dreamie_sdk_bootstrap.dart`, `core/observability/**`, `bootstrap/observability/**`, `core/navigation/**`, `bootstrap/navigation/**`, `bootstrap/age_assurance/**`, `core/runtime/**`, `bootstrap/shell/app_shell.dart`. `[code]` unless tagged otherwise.

---

## 1. Hybrid web activities

Hybrid activities are server-hosted web apps embedded in the Flutter app (`/activity/:pageId`) that call a whitelisted native API bridge.

### 1.1 Catalog and bootstrap

- **Page map:** fetched from `https://www.whispy.ai/events/static/pageMap.json` (`hybridPageMapUri`). `HybridActivityCatalog.parse` validates:
  - `schemaVersion`, `pages`, `modules`, `bundles`;
  - page ids match `^[a-z][a-z0-9-]*$`;
  - activity documents are `https` and point into `/events/` (e.g. `/index.html`).
  - Hashes are SHA-256 (`^[a-f0-9]{64}$`).
  `[code]` `core/hybrid/hybrid_activity_catalog.dart`.
- **Providers** (`hybrid_runtime_bootstrap.dart`): `hybridKitProvider`, `hybridKitInitializerProvider`, `hybridIndexUri` (built with `__tips__` and `t` query params), `hybridActivityCatalogProvider`, `hybridPageOriginProvider`, `hybridPageMapProvider`, `hybridActivityPrewarmerProvider`, `hybridPreloadProvider`, `hybridMonitorRecorderProvider`.
- **`HybridRuntimeBootstrap`** widget (mounted via app/router composition): waits for startup (`_startAfterStartup`), preloads kit/pages (`_preload`), schedules timers, reacts to app lifecycle (`didChangeAppLifecycleState`), tracks `accountId`/`activeGeneration`, disposes cleanly. Called on `/home` in app shell / router.
- **Route `/activity/:pageId`** (`HybridActivityRoute`): loads the page for `pageId` in the hybrid WebView; tracks account ownership (`_ownsAccount`), navigates/closes (`_navigate`, `_close` → `/home` fallback), safe area, page-view analytics (`_recordPageView`), H5 event recording (`_recordH5Event`), request monitor (`_requestMonitor`) and fixture/demo calls (`_fakeRequest`). `HybridEntrySource` enum values include `homeActivityCard`, `notificationCta` (and others `[unknown]`); entry source passed to hybrid page for analytics (`AppRoutes.hybridActivity(url, source)`).
- Activity cards in the home feed target hybrid pages via `/activity/:pageId` and `target/type/value/params`; push notification CTAs with `go_to_feature` can route to activity pages; deep link classifier `classifyActivityLink` in `app_router.dart` accepts activity links (`/events/.../index.html`, `bundleId`, `pageId`, `sha256`, url) and rejects invalid/expired ones (`rejectActivityRoute`).

### 1.2 Native bridge — `HybridApiClient`

- JS calls native with a request map: `{method, path, query, body, headers?}`. Only **GET** and **POST** are supported; `path` must resolve to an `https` URL on the pinned origin (`_requirePinnedOrigin`). `[code]`
- Each client instance is bound to the owning activity/page and account/session; `_requireOwner` and the `valid` closure reject calls after the page/session changed or closed. `[code]`
- **Header overrides** (`_HybridHeaderOverrides.parse`):
  - JS may supply `headers` map; names must be valid HTTP tokens and values free of control characters (`_httpToken`, `_control` regexes).
  - Hop-by-hop / proxy headers are stripped: anything starting `x-forwarded-` or `proxy-`; restricted header allow-list otherwise.
  - `content-type` on POST is normalised to `application/json`.
  - Identity headers `authorization`, `x-session`, `cookie` are accepted only if they are consistent with the active session/browser cookie (parses `cookie` header; looks up cookie named `session` or `__tips__`/session map); `replacesIdentity` reports whether headers override identity. `[code]`
- **Validation in handlers** (`hybrid_activity_handlers.dart::validateHybridActivityRequest`): allow-listed headers include `session`, `cookie`, `authorization`, `host`, `baseurl`, `__tips__`, `x-session`; rejects unsupported headers/params/origins; validates `baseurl`/`host`.
- **Bridge response:** success returns `{status, data}` to JS; failures raise `HybridBridgeException` codes `timeout` / `network_error` with message `"Activity request could not complete."`. `HybridRequestMonitor` tracks each request per page; `cancelPending`/`close` cancels in-flight work and logs finish. `[code]`
- Native request execution reuses `BaseService` via `_HybridService` with a context carrying the same common params/cookie jar; hybrid identity headers can override/auth as validated.

### 1.3 Hybrid navigation & membership entries

- `NativeNavigationHost` / `NativeNavigationCoordinator` (`core/navigation`, `bootstrap/navigation`) expose native navigation to hybrid pages: `open` accepts an allow-list of routes (`/home`, `/chat`, `/my`, `/my/paywall`, `/create`, hybrid membership route) and enforces current document/account (`_requireCurrent`, `_openRoute`); `HybridActivityRoute` handles navigation intent results (`_navigate`).
- Hybrid membership/paywall deep links: `/my/paywall?show_from=hybrid_activity`, `hybridMembership(tier)` routes `/my/membership?tier=...&entry_source=...`; notification CTA can also open memberships.

**Rebuild notes:** host `pageMap.json` + immutable activity bundles on HTTPS; implement the JS bridge protocol (`method/path/query/body/headers`) with strict origin pinning, header sanitisation and session consistency checks; pass `__tips__`/session and entry source as designed; ensure `/activity/:pageId` route works without login only if page is public (`[inferred]`).

---

## 2. Attribution, analytics & observability

### 2.1 Attribution backend reporter (`core/attribution`)

`HttpAttributionBackendReporter.report(...)` `[code]`:
- Endpoint: `POST /api/track/report` (JSON, common params merged; normally before/without login, `[inferred]` no session required).
- Body fields: `actionName` (from `AttributionBackendAction`), `actionTime`, `osVersion` (read from device; fallback `"unknown"`; logs warning `os_version_unavailable`), `afId` (AppsFlyer ID), `appInstanceId` (Firebase app instance ID), `anonId` (anonymous id), `firebaseId`, `extraFields` (map merged from caller), plus optional identifiers from `_optionalIdPayload`: `gaid`/`gaId`, `idfa`, `idfv`.
- If no required identifiers present → logs warning `missing_required_ids` (category/base fields) and still sends/reports? `[inferred]`: warns and includes diagnostic; `_safeWarning` logs `attribution_backend_report_warning: category=... missing=... errorType=...`.
- Errors during reporting are swallowed/logged as `report_failure` warnings (`error`, `missing` logs) — should never break UX.

### 2.2 SDKs

| SDK / channel | Integration |
|---|---|
| `dreamie_sdk` | In-house: internal analytics producer (profile `whispy`/`default`/`playstore`/`appstore`, prod ingest `https://autotrack.whispy.ai/log/whispy_app`, test `/log/app_test`), first-open/runtime state in `runtime_analytics` JSON file, observability control (identity, gate/reset, internal-user gate), attribution clients wrapping AppsFlyer/Facebook, Firebase analytics adapter `logFirebaseAnalyticsEventForApp(name, parameters)` (parameters may include `dns_failures`, `err_msg`, `cause_message` for network events), CUID provider. |
| `firebase_analytics` | Events forwarded through dreamie_sdk/Firebase adapter; used for product funnel events. |
| `firebase_crashlytics` | Crash reporting (Firebase). |
| `appsflyer_sdk` | Install/attribution `afId`, campaign/event reporting (via dreamie_sdk attribution clients). |
| `facebook_app_events` | Facebook app events; `_reportFacebookCompletedRegistration` in `AuthNotifier` logs completed registration when applicable. |
| `clarity_flutter` | Microsoft Clarity; project ID `xmm2di5g8h` (**SENSITIVE client-exposed**). `ClarityBootstrapConfig.enabled` returns ID; config supports mode `enabled`/disabled and log levels `none\|verbose\|debug\|info\|warn\|warning\|error`; `ClarityBootstrap` initializes once, `DreamieClarityRuntime` syncs screen names via `ClarityRouteObserver` and custom user ID; `AppClarityPrivacy` widget handles consent/privacy UI bits. |
| `RequestAnalytics` | Per-request analytics/timing/diagnostics through dreamie observability; not an HTTP endpoint; redacts sensitive fields. |

- **Internal user mode:** startup `internalUser=true` calls `DebugNetworkProxyState.updateInternalUser` and unlocks richer logging/analytics gates; `safeMode` can disable features. `[code]`/`[inferred]`
- **Logging & redaction:** `AppLogger` with developer sink; `DebugLogger.safeHeaders` redacts `authorization`, `cookie`, `set-cookie`; `SensitiveLogRedactor.redactText` redacts bearer tokens, cookie/token/session/password/secret/checkouturl/returnurl/failurl keys, Stripe checkout URLs and `link.whispy.ai/jump` URLs. `[code]`
- **Owned analytics recorder:** `shared/presentation/analytics_recorder.dart` + `core/observability/owned_analytics_recorder.dart` associate events with owner (user/account generation) so late events are dropped after logout/account switch.

---

## 3. Native navigation, deep links & pending routes

- **App links / deep links:** `app_links` delivers incoming URIs; `app_router.dart` classifies:
  - activity links via `classifyActivityLink` / `routeTarget` / `activityLinkInfo` — validates `bundleId`, `pageId`, `sha256`, URL; routes to `/activity/:pageId`;
  - native entry paths via `AppRoutes.nativeEntryPath` / `routeForNativeEntry` — `/native/chats/:chatId` → `/chat/conversations/:chatId`, `/native/characters/:characterId` → character route, `/native/...` query normalisation, plus `/my/membership`, `/my/paywall`, `/my/personas/new`, `/chat/memory-reels`;
  - `_withNativeEntryRoutes` registers alias routes in the router so OS/deep-link paths resolve.
  `[code]`
- **Auth/account guarding of deep links:** `activityAccountChanged(accountId, sessionGeneration)` detects account switches; pending deep links/routes are rejected or re-evaluated if account changed; `PendingRouteBootstrap` handles push-opened notification routes once auth is ready; `StartupLifecycleGate` gates routes on startup status and app resume. `[code]`/`[inferred]`
- **Hybrid native navigation:** see §1.3.
- **Incoming links to auth:** `/login/email?email=...`, `/login/email-code?email=...` used to prefill email from conflict/deep link flows; `/survey` route may be opened from push/notification CTA (`go_to_feature`).

---

## 4. Age assurance home gate (`bootstrap/age_assurance`)

- `AgeAssuranceHomeTrigger` (widget) is mounted in the app shell/home; `initState` registers provider listeners after frame (`_registerProviderListenersAfterFrame`), listens for route changes and triggers only when home is visible (`_isHomeVisible`: current location `/home`), checks `_isCommonConfigTerminal` and `_canContinue`, schedules a request after the frame (`_scheduleRequestAfterFrame`), and runs `_runGateIfReady`.
- Exact server interactions/region rules are not fully recovered in the Dart code path (no network strings except location `/home`), so the precise age-assurance provider/flow is `[unknown]`; treat as a placeholder for a server-driven compliance gate (likely checking region/age status from common config or external provider). `[code]` structure / `[unknown]` protocol.

---

## 5. Runtime context & CUID

- **CUID resolution** (`core/runtime/*`): `CachedCuidProvider` resolves raw device CUID from platform source (`PlatformCuidSource.production`, Android ID / Advertising ID / secure storage / generated fallback), caches final value in `flutter_secure_storage` under `internal_analytics_final_cuid` (`PlatformCuidCacheStore`), validates raw CUID characters (no control chars, hex/format constraints; `isValidRawCuid`/`isValidFinalCuid`), logs `"generated fallback CUID could not be persisted"` or `"final CUID cache is invalid/unavailable"` warnings. Final CUID is 32 hex chars (fallback 32 zeros in common params if unavailable).
- **Runtime snapshot** (`PlatformClientRuntimeContextProvider`): device model/OS, package info (appVersion, versionCode, packageName), locales/localLanguage normalisation (`_`→`-`, fallback `und`), timezone (`flutter_timezone`, validation regex, fallback UTC/GMT forms), timezone offset, connectivity type, screen resolution (`0_0` fallback), CUID. Used at boot to configure `ApiRuntimeState`, language initial locale, analytics and attribution.
- **App shell background behaviour** (`bootstrap/shell/app_shell.dart`): bottom nav (Home/Chats/ME), hides bottom nav on detail routes, refreshes current user on ME tab tap, observes app lifecycle (`didChangeAppLifecycleState`) to poll pending memory reels (`_pollPendingMemoryReels` → `/chat/memory-reels/...` state), queues completed reels (`_enqueueMemoryReelCompleted`) and shows in-app notification/banner (`_showMemoryReelCompleted`, analytics `ChatAnalyticsEvents.memoryReelViewClick`), opens viewer route `/chat/memory-reels/:memoryReelId`. `[code]`
- **Store purchase gate** (`core/payment/store_purchase_gate.dart`): guards IAP operations by platform/store availability kind (`StorePurchaseKind` enum) before starting purchase flows. `[code]`

---

## 6. Rebuild priorities for cross-cutting features

1. **Hybrid host:** publish `pageMap.json` with valid schema, serve immutable HTTPS pages under `/events/...`, implement JS bridge method/headers handling with origin pinning and header sanitisation; implement native navigation allow-list (`/home`, `/chat`, `/my`, `/my/paywall`, `/create`).
2. **Push/deep-link routing:** register intent filters/deep link paths for `/native/...`, `/activity/:pageId`, and notification detail routes; respect auth/startup guards and account-switch invalidation.
3. **Analytics/attribution:** accept `/api/track/report` payload shape; optionally implement `autotrack.whispy.ai` collector for dreamie_sdk events; never make reporting failures user-visible.
4. **Observability:** redact logs per sensitive keys/patterns; support `internalUser`/`safeMode` gates from startup.
5. **CUID/runtime:** stable per-install 32-hex CUID persisted in secure storage; include in all requests; handle unavailable platform values with documented fallbacks.
