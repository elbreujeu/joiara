# Front-End Rebuild Blueprint

Guidance for rebuilding the **client** (Flutter/Dart) so it matches the original architecture and talks to the compatible server from `backend-blueprint.md`. The original is a Flutter app using Riverpod + go_router + Dio; reproducing that stack is the lowest-risk route because the documented flows map directly to those libraries. `[design]` unless referencing `[code]` facts.

---

## 1. Recommended stack

| Concern | Package(s) | Notes |
|---|---|---|
| UI | `flutter` (Material 3), `flutter_localizations`, `intl` | Bottom-tab shell (Home, Chats, ME), custom theme builder, adaptive page transitions. |
| State/DI | `flutter_riverpod` (v2-style `Notifier`/`AsyncNotifier`, providers, `ProviderScope` overrides) | Keep notifier/state separation per feature as documented. |
| Routing | `go_router` | Declarative route table + redirect guards (`/startup`, `/login`, `/home`) and native aliases. |
| HTTP | `dio`, `dio_cookie_manager`, `cookie_jar` (+ `dio_doh` if DoH parity is required) | One shared `BaseService` with common-params merge, session cookie interceptor, error mapper, SSE parser. |
| Models | `freezed_annotation` + `json_annotation` (or hand-written immutable classes) | Strict parsing like the original; explicit wire enum mappings. |
| Storage | `mmkv` for `AppCache`; local JSON files (`path_provider`) for settings/language/push/runtime analytics; `flutter_secure_storage` for CUID cache; `flutter_cache_manager` for images | Use exact MMKV keys from `data-models.md` §7 if migrating data. |
| Auth SDKs | `google_sign_in` v7 API (`GoogleSignIn.instance`), `sign_in_with_apple` | Google ID token, Apple identity token; pass raw token as `code` to Passport. |
| Payments | `in_app_purchase` (Android + StoreKit) | Gem packs and subscriptions; web checkout via browser URL launcher/webview. |
| Push/Analytics | `firebase_core`, `firebase_messaging`, `firebase_analytics`, `firebase_crashlytics`, `firebase_app_installations`, `clarity_flutter`, AppsFlyer/Facebook SDKs (optional for parity) | Register FCM background handler early; sync `fid` + token + permission. |
| Media/Web | `image_picker`, `image_cropper`, `image`, `video_player`, `flutter_svg`, `flutter_markdown_plus`, `flutter_inappwebview`/`webview_flutter` (or your own WebView + JS bridge) | Image crop/compress/upload; hybrid activities; Markdown rendering. |
| Utilities | `uuid`, `crypto`, `mime`, `connectivity_plus`, `device_info_plus`, `package_info_plus`, `flutter_timezone`, `url_launcher`, `app_links` | Common params, uploads, links, deep links. |

---

## 2. Project structure (mirror of original)

```
lib/
  main.dart
  bootstrap/        # app_bootstrap, app (root widget), provider overrides, router, shell, theme,
                    # startup, push, l10n, hybrid, observability, age_assurance, navigation
  core/
    network/        # BaseService, ApiRuntimeConfig/State, common params, cookie interceptor,
                    # error mapper/interceptor, debug logger, request analytics, SSE parser, hybrid client
    cache/ storage/ # AppCache + AppCacheKey, MmkvCacheStore, JsonFileStore, image cache
    l10n/           # language runtime, directory/pack repository, stores, messages
    push/           # runtime controller, installation coordinator, ingress, store, models
    media/          # picker/cropper/compressor/upload
    payment/        # store purchase gate
    hybrid/         # activity catalog, handlers, monitor, prewarm
    attribution/    # backend reporter
    observability/ runtime/ logging/ errors/ result/ platform/ navigation/
  shared/
    domain/ presentation/  # shared widgets (dialogs, toasts, cards, loading/error states)
  l10n/             # generated localizations for 20 locales
  features/
    auth/ home/ search/ common_config/ create_bot/ character_profile/ profile/
    chat/ wallet/ paywall/ membership/ invitation/ notification/ survey/ settings/
```

Each feature has `application/` (notifiers + immutable state + analytics events), `domain/` (models, repository interfaces, validators), `data/` (remote/local datasources, repositories, mappers, cache stores), `presentation/` (pages, widgets, providers).

---

## 3. Core infrastructure to implement first

### 3.1 Boot sequence

Follow `10-frontend/bootstrap-and-runtime.md` §2:

1. `WidgetsFlutterBinding.ensureInitialized()`; defer first frame; lock portrait.
2. Init logging, CUID (secure storage cache + platform fallback), settings JSON store, language probe, runtime context snapshot, `ApiRuntimeState`, MMKV `AppCache`, analytics/attribution SDKs, push background handler + runtime composition, precache launch assets, image picker/cropper, initial locale.
3. Build provider overrides (language runtime, logger, image picker/cropper, settings store, initial locale, runtime language state, push lifecycle/store/signals) and `runApp(ProviderScope(overrides: overrides, child: C2App()))`; allow first frame.
4. `C2App`: `MaterialApp.router` (theme, locale, runtime l10n delegates, GoRouter) wrapped by global bootstraps: image-cache notice, Clarity, payment pending recovery, membership subscription runtime, startup lifecycle gate, pending-route bootstrap, push runtime bootstrap.

### 3.2 API client contract (must match)

- Base URLs: `https://api.whispy.ai` and `https://passport.whispy.ai`; route `/session/*` to Passport. Optional override storage `RuntimeNetworkConfig`.
- Common params merged into every request; `requestId` UUID v4; caller-provided requestId if non-empty.
- **Session cookie:** shared in-memory `CookieJar`; before each request, ensure cookie `session=<token>` present (token from MMKV `auth.session`; if empty expire cookie). `CookieManager` adds `cookie` header and captures `Set-Cookie`.
- Body rules: GET → query; JSON POST → common params merged into JSON map; `/session/submit/*` → `application/x-www-form-urlencoded`; multipart → common params as fields + file part names per endpoint.
- Response handling: envelope `{errNo, errMsg, data}`; success when `errNo == 0`/`"0"`; non-zero → `NetworkException(kind: business, code, message, statusCode)`; message precedence `errMsg, errstr, msg, message`; DioException mapping (`cancel`→cancelled, timeouts→timeout, non-success HTTP→http-<status>, others→unknown); errors marked/logged once.
- SSE parser: classify SSE vs JSON; parse `id/event/data`; handle `message_stream_*`, `regeneration_stream_*`, `inner_thought_stream_*`; JSON error responses → business errors.

### 3.3 State and navigation

- `AuthState {user?, startupStatus, isLoading, accountUnavailable}`; auth notifier bootstraps (`GET /api/app/startup`, restore session, `GET /api/user/detail`), handles `4001` by clearing session, `2031` by login-conflict dialog.
- Router redirects:
  - startup not complete / blocked / forceUpgrade → `/startup`;
  - not logged in and route requires auth → `/login` (allow `/login/*`, `/survey` public? preserve deep links where applicable);
  - logged in with `profileSetupRequired` → profile setup gate; logged in on `/login*` or `/startup` → `/home`.
  - route guards for `/my/membership` (active web membership notice) and native aliases.
- Bottom tabs: Home, Chats, ME; hide on detail routes (`/chat/...`, `/activity/...`, settings, profile detail, etc.).
- User-scoped cleanup: on account identity change/logout clear chat/home/profile/search/wallet providers and cached first-page namespaces.

---

## 4. Feature implementation checklist (client side)

| Feature | Key screens/components | Data/state to implement |
|---|---|---|
| **Auth** | Login (Google/Apple/Email + legal), email entry, code entry, conflict dialog, profile setup gate | SDK credential providers, Passport endpoints (form), session store, AuthUser model, startup restore, profile/language update, delete/logout. |
| **Home / Search / Config** | Home feed cards + activity cards, pull-to-refresh, infinite scroll; search page with recents; common config provider | `GET /api/home/feed`, `/api/home/search` with `sid` validation and 4101018 handling; `home.feed.firstPage` & `search.recentQueries` caches; config-driven tags/modes/prices/benefits/track switches. |
| **Characters** | Create/edit form (draft autosave, tag picker, avatar picker/crop/upload, validation, copyright checkbox, visibility), profile page, report sheet, my/favorited lists in ME | Exact `CreateBotFormPayload` fields and validation; draft endpoints; create/update/delete/favorite/report; profile detail fields; pop results refresh previous lists. |
| **Chat** | Chat tabs, formal chat (streaming bubbles, candidates, edit/delete/retry/regenerate, inner thought, inspiration, mode picker, enter actions, intimacy, memory config, custom memory, memory reels, personas, reports, message search) | All `/api/chat/*` + `/api/message/*`; SSE event state machines and draft/reading-window state; `chat.list.firstPage` cache; idempotent clientRequestIds (`clientRequestId` UUIDs) and retry/suppression stores; persona/custom-memory failure mapping; memory-reel polling from app shell. |
| **Wallet/Payments/Membership** | Paywall grid (products, offers, countdown, best-value badge, payment method picker), purchase blocking overlay, membership page (plan/cycle selection, actions, restore, pending state), pending recovery | Catalog parse; IAP order + verify + polling state machine; web Stripe checkout launch + return deep link + polling; pending recovery keys; membership operation flow + `payInfo` handoff to IAP; restore. |
| **Engagement** | Invitation share/redeem cards (6-char code), notification bell/list/detail/settings, survey invite dialog + questionnaire + tail, push permission UI | Invitation detail/redeem + 4105003–7 mapping; notification summary/list/detail/preferences and CTA resolver; push runtime (token, permission, sync/unbind, pending routes, dedupe); survey check/submit/action + `survey.inviteShown`; store review link. |
| **Settings** | App settings, account settings, about, feedback page, language sheet | Locale preference (regex/format mapping incl. zh-Hant), JSON `settings` store, language selection pipeline, feedback image pick/compress/validate/upload + submit, legal/social links, logout/delete. |
| **Cross-cutting** | Hybrid activity web view with JS bridge, deep links, age-assurance gate placeholder, attribution reporter, observability wrappers | Header-sanitised bridge with origin pinning; `/activity/:pageId`; pending route handling; `/api/track/report`; redaction/logging; CUID & runtime snapshot. |

---

## 5. UI/UX and l10n details worth copying

- 20 locales; bundled generated l10n (`app_localizations`), runtime bundles from startup `languageResources` with SHA-256 verification and offline cache under `/language_packs`.
- Chat rendering must support Markdown/action markup (`ActionMarkupText`), candidate switching (multiple candidates per message), streaming draft bubble, failed-message retry, inner-thought expandable entry, memory-reel message cards, intimacy reward overlay, pay-prompt skip preferences.
- Assets referenced in code (for parity): `assets/tab_bar/{home,chat,profile}_{normal,selected}.png`, `assets/auth/startup_{background,logo,wordmark}.png`, notification SVGs, paywall icons (`assets/paywall/...`), intimacy red gem, profile back icon, etc. These are cosmetic; rebuild equivalents.
- Payment UX: product grid with first-purchase offer countdown (`H/M/S`), discount ribbon, best-value badge, balance panel (gems/crown), payment method picker (Google/card), blocking overlay during purchase stages, toast/error texts (`stripe_status_unresolved`, etc.).
- Accessibility/analytics: typed analytics catalog/events per feature; event owner scoping; screen-name tracking (Clarity route observer).

---

## 6. Build & configuration

- Android app id `com.nexbase.whispy`, minSdk 24 (original), portrait orientation; Flutter release AOT.
- Native config needed for parity: Google Sign-In (server client ID in `google-services.json`/resource), Apple Sign-In capability (iOS), Firebase `google-services.json` (project id/sender id/API key from `90-appendix/sensitive-client-config.md`, planned), Play Billing products configured in Play Console matching backend product catalog `platformProductId`s, notification channel/permissions, FCM service, deep-link intent filters (`/native/*`, `/activity/*`, Stripe return/cancel deep links), cleartext disabled.
- Gradle/Flutter flavors not required; use `--dart-define`/runtime config for optional API/Passport base URL overrides (`RuntimeNetworkConfig`).

---

## 7. Suggested implementation order

1. Skeleton app: bootstrap, theme, router shell, `BaseService` + session cookie + envelope error handling + common params; startup/login stub.
2. Passport auth: email OTP, OAuth verifiers, session store/restore, AuthUser model/user detail, profile update, logout, account delete.
3. Config + Home feed + Search; character creation/edit/drafts/profile + ME lists.
4. Chat list + formal chat with SSE completion/continue/retry/regenerate, message history/search/edit/delete, inner thought, inspiration, personas, memory config/custom memory/memory reels, intimacy.
5. Wallet/paywall/membership IAP + web checkout + pending recovery.
6. Notifications/push/invitation/survey/feedback/settings/l10n packs/hybrid bridge/attribution.
7. Hardening: analytics parity, offline caches, error states, accessibility, tests.

---

## 8. Testing strategy

- **Contract tests** against the backend check every response mapper with recorded fixtures (use `90-appendix/probes/` and SSR fixtures you generate from the blueprint).
- **SSE parser tests:** frames split across chunks, `\r\n`, multi-line `data:`, unknown event type, JSON-instead-of-SSE business errors, incomplete stream, cancellation.
- **Auth state tests:** 4001 on startup clears session; 2031 raises conflict; logout clears even if network fails; delete requires `deleted=true`.
- **Idempotency tests:** same `clientRequestId` replay (`duplicate=true`), refresh/retry flows; payment verify duplicate does not double-credit.
- **Golden/UI tests** for critical screens (login, paywall, chat bubbles, profile forms).
