# Bootstrap and Runtime

This document describes what happens from process start until the first Flutter frame, how global dependencies are wired, how the app handles startup status / session restore, and how the root widget composes the router, localizations and global bootstraps.

Evidence is from `bootstrap/app_bootstrap.dart`, `bootstrap/app.dart`, `bootstrap/app_provider_overrides.dart`, `bootstrap/l10n/*`, `features/auth/application/auth_notifier.dart`, `features/auth/data/*`, `core/network/*`, `core/runtime/*`. `[code]` unless tagged otherwise.

---

## 1. Entry chain

```
main()                                  c2_app/main.dart :: main                    raw 0x10887ec
 └─ await bootstrap()                   bootstrap/app_bootstrap.dart :: bootstrap   raw 0x1088830
     ├─ WidgetsFlutterBinding.ensureInitialized()
     ├─ binding.deferFirstFrame(); binding.addPostFrameCallback(allowFirstFrameOnce)
     ├─ SystemChrome.setPreferredOrientations([portraitUp])
     ├─ construct runtime singletons (CUID, logger, language probe, settings file store, …)
     ├─ LanguageRuntimeComposition.create(...)          (downloads/restores language pack)
     ├─ ApiRuntimeState.configure(snapshot)             (common-params values)
     ├─ AppCache.initialize()                           (MMKV)
     ├─ initializeDreamieSdkForApp()                    (dreamie_sdk / analytics)
     ├─ languageRuntime.enableAnalytics()
     ├─ FirebaseMessaging.onBackgroundMessage(firebaseMessagingBackgroundHandler)
     ├─ PushRuntimeComposition.production()
     ├─ _preloadStartupLaunchAssets()
     ├─ construct ImagePickerLocalImagePicker / ImageCropperLocalImageCropper
     ├─ initialLocalePreference = LocalePreference.fromStorageValue(settings file store)
     ├─ overrides = buildAppProviderOverrides(...)
     └─ runApp(ProviderScope(overrides: overrides, child: C2App()))
         └─ binding.allowFirstFrame()  (only after runApp returns; also in post-frame callback / error path)
```

Facts:

- `main()` is minimal: it only awaits `bootstrap()`. `[code]`
- `bootstrap()` calls `WidgetsFlutterBinding.ensureInitialized()`, **defers the first frame** (`deferFirstFrame`), installs an `allowFirstFrameOnce` callback (posted after the first frame and also invoked in the error fallback), and locks orientation to **`DeviceOrientation.portraitUp`**. `[code]`
- `runApp` receives a `ProviderScope` with provider overrides computed by `buildAppProviderOverrides`, wrapping the root widget `C2App`. `[code]`

---

## 2. Bootstrap step-by-step

| # | Step | What is created / configured | Notes |
|---:|---|---|---|
| 1 | `ensureInitialized` + frame deferral + orientation | Flutter binding, portrait-only | `[code]` `app_bootstrap.dart` |
| 2 | Logger | `AppLogger` with a developer sink closure | `[code]` |
| 3 | CUID runtime | `PlatformCuidCacheStore`, `FlutterCuidSecureStorageAdapter` (wraps `FlutterSecureStorage`), `CachedCuidProvider` with `PlatformCuidSource.production` | CUID is resolved once and cached; in-memory cache key `internal_analytics_final_cuid`; final CUID exposed through `ApiRuntimeState` and analytics. `[code]` |
| 4 | Language installation probe | `LanguageInstallationProbe.inspect()` with `getApplicationSupportDirectory` / `getApplicationDocumentsDirectory` providers | Detects previous install / language files. `[code]` |
| 5 | Settings file store | `JsonFileStore` for logical key `"settings"` (file name derived by `_fileNameForKey("settings")`), default directory provider = app support/docs dirs | Stores locale preference and other settings JSON. `[code]` |
| 6 | Bootstrap runtime context | `_createBootstrapRuntimeContext()` → loads initial `LocalePreference` (or system fallback via `resolveInitialLocalePreference`), maps to Flutter `Locale`, resolves bundled locale via `bundledLocaleFor`, builds `MutableRuntimeAppLanguageState` + `PlatformClientRuntimeContextProvider` with production adapters → returns `BootstrapRuntimeContext` | If reading locale preference fails: logs `"Failed to read locale preference. Falling back to system locale."`. `[code]` |
| 7 | Language runtime | `LanguageRuntimeComposition.create(...)` using app id `"whispy"`, runtime context, logger, initial locale | Creates `JsonFileStore` instances `"dreamie_language_initialization.json"` and `"dreamie_language_directory.json"`; packs stored under `/language_packs`; logs `"Language runtime degraded."` on failure. `[code]` |
| 8 | API runtime state | `_configureApiRuntimeState()` → `PlatformClientRuntimeContextProvider.getSnapshot()` → `ApiRuntimeState.configure(...)` | On error logs warning `"api_runtime_state_degraded fields=..."` or error `"Failed to configure API runtime state. Falling back to defaults."`; defaults are `appVersion=0.0.0`, `versionCode=0`, `cuid=000…0`, `localLanguage=und`, `localTimezone=unknown`. `[code]` |
| 9 | Local cache | `AppCache.initialize()` (MMKV cache store) | Must complete before any `AppCache` read/write; otherwise `StateError("AppCache.initialize must be called before reading or writing local cache data.")`. `[code]` |
| 10 | Internal SDK | `initializeDreamieSdkForApp()` | Initialises `dreamie_sdk`: runtime analytics JSON file logical key `"runtime_analytics"`, app profile `whispy`/`default`/`playstore`/`appstore`, profile URLs `https://autotrack.whispy.ai/log/whispy_app` (prod) and `/log/app_test`; installs Flutter error filter for invalid text input selection errors (`TextInput` diagnostics) and links attribution hooks. `[code]` |
| 11 | Analytics enablement | `languageRuntime.enableAnalytics()` | Wires language runtime analytics callbacks. `[code]` |
| 12 | Push background | `FirebaseMessaging.onBackgroundMessage(firebaseMessagingBackgroundHandler)` and `PushRuntimeComposition.production()` | Registers the FCM background handler early (top-level entrypoint callback), then creates push runtime composition with file store logical key `"push_runtime"`. `[code]` |
| 13 | Startup launch assets | `_preloadStartupLaunchAssets()` precaches startup images (`assets/auth/startup_*.png`) at a device pixel ratio; timeout / failure logs `"startup_launch_asset_preload_timeout"`, `"startup_launch_asset_preload_failed"`, `"Startup launch asset preload failed."` | Does not block app on failure. `[code]` |
| 14 | Media services | `ImagePickerLocalImagePicker`, `ImageCropperLocalImageCropper` | Wrapped as injectable providers (`localImagePickerProvider`, `localImageCropperProvider`). `[code]` |
| 15 | Locale preference | `LocalePreference.fromStorageValue(...)` from settings file store + runtime context | Result passed as `initialLocalePreferenceProvider` override. `[code]` |
| 16 | Provider overrides | `buildAppProviderOverrides(...)` returns `List<Override>` | See §4. `[code]` |
| 17 | Root app | `runApp(ProviderScope(overrides: overrides, child: C2App()))`; then `allowFirstFrame()` | 3 `allowFirstFrame` call sites exist for safety (normal, post-frame, exception path). `[code]` |

---

## 3. API runtime state and common parameters

`RuntimeApiCommonParamsProvider.commonParams()` builds the **base query/body map for every API request** from static `ApiRuntimeState` values configured during bootstrap:

| Key | Value / source | Default when missing |
|---|---|---|
| `appId` | constant `"whispy"` | — |
| `os` | constant `"android"` | — |
| `vc` | app versionCode (int from `PackageInfo`) | `0` (via `markInitializationFailed`) |
| `av` | app versionName (`1.7.11` in this build) | `"0.0.0"` |
| `cuid` | resolved device CUID (32-char hex) | 32 zeroes `"00000000000000000000000000000000"` |
| `channel` | constant `"default"` | — |
| `localLanguage` | device language, normalised (fallback `"und"`) | `"und"` |
| `localTimezone` | device timezone (fallback `"unknown"`) | `"unknown"` |

`requestId` is added per request by `BaseService._requestParamsFor` (see networking doc). `[code]` `core/network/api_common_params.dart`, `core/runtime/platform_client_runtime_context_provider.dart`.

`PlatformClientRuntimeContextProvider` reads device facts via `_ProductionPlatformRuntimeContextAdapters` (`device_info_plus` / `package_info_plus` / `flutter_timezone` / `connectivity_plus` / cached CUID provider): device info, package info, locales, timezone, timezone offset, screen resolution, connectivity results, CUID. `_readTimezone` validates timezone strings and falls back to `UTC`/`GMT` forms. `[code]`

---

## 4. Provider overrides at boot

`buildAppProviderOverrides` appends these overrides to the fresh `ProviderContainer` `[code]` `bootstrap/app_provider_overrides.dart`:

| Provider | Override kind | Value |
|---|---|---|
| `languageRuntimeProvider` | `overrideWith(closure)` | Bootstrap language runtime / composition |
| `appLoggerProvider` | `overrideWithValue` | Bootstrapped `AppLogger` |
| `localImagePickerProvider` | `overrideWithValue` | `ImagePickerLocalImagePicker` |
| `localImageCropperProvider` | `overrideWithValue` | `ImageCropperLocalImageCropper` |
| `settingsFileStoreProvider` | `overrideWithValue` | `JsonFileStore("settings")` |
| `initialLocalePreferenceProvider` | `overrideWithValue` | Locale preference loaded from settings |
| `runtimeAppLanguageStateProvider` | `overrideWithValue` | Mutable language state from bootstrap context |
| `pushInstallationLifecycleProvider` | `overrideWithValue` | Push installation lifecycle object from `PushRuntimeComposition.production()` |
| `pushRuntimeLifecycleProvider` | `overrideWithValue` | Push runtime lifecycle |
| `pushRuntimeStoreProvider` | `overrideWithValue` | Push runtime store (file-backed) |
| `pushRefreshSignalsProvider` | `overrideWithValue` | Push refresh signal streams |
| `pushOpenedRouteSignalsProvider` | `overrideWithValue` | Push-opened route signals |

Everything else (auth, repositories, datasources, feature providers) is created lazily by Riverpod using defaults. Tests can override the same providers with fakes. `[inferred]`

---

## 5. Language runtime at boot

- The language directory and pack metadata come from the public **`GET /api/app/startup`** response fields `supportedLanguages` and `languageResources` (`locale`, `nativeName`, `displayOrder`, `matchTags`, `bundle: {url, sha256}`). `[code]` `auth_remote_datasource.dart::_startupStatusFrom`, `core/l10n/language_resource.dart`; shape confirmed by `[probed]` response.
- The language runtime keeps:
  - `dreamie_language_initialization.json` — initialization record (selected/prepared language, bundle, hash, etc.);
  - `dreamie_language_directory.json` — cached resource directory;
  - `/language_packs` — downloaded runtime ARB-like message bundles.
  `[code]` `bootstrap/l10n/language_runtime_composition.dart`, `core/l10n/language_*`.
- A bundle is accepted only if its URL is `https` and its SHA-256 matches `^[0-9a-f]{64}$`; download failure categories include `network_timeout`, `network_error`, `storage_error`, `validation_failed`, `cache_read`, `download`, `validate_or_persist`, `unavailable`, `superseded`. `[code]` `language_pack_repository.dart`.
- At startup, `LanguageCoordinator` resolves a target language from: account language (when signed in), saved preference, device language, fallback to bundled **English (`en`)**. Selection order / fallback reasons recorded include `bundled`, `cache`, `startup_wait_timeout`, `catalog_unavailable`, `resource_unavailable`, `startup_match`, `bootstrap_restore`, `download`, `account_refresh`, `foreground_refresh`. `[code]` `language_coordinator.dart`.
- After login/logout the notifier calls `LanguageCoordinator.identityChanging()` / `acceptAccount(...)` / `updateDirectory(...)` so the UI language follows the account preference when present. `[code]`

---

## 6. Root widget `C2App`

`C2App` is a `ConsumerWidget`. Its `build` `[code]` `bootstrap/app.dart`:

1. Watches:
   - `appRouterProvider` → `GoRouter`;
   - `localeControllerProvider` → current `LocalePreference`;
   - `languageRuntimeRevisionProvider` → int revision (rebuild trigger when runtime language changes);
   - `languageRuntimeProvider` → current runtime (nullable);
   - `userScopedStateCleanupProvider`;
   - listens to `authNotifierProvider.select(...)` (state‑change side effects for user-scoped cleanup on identity change).
2. Reads `DreamieClarityRuntime.config` / `.client` (for `ClarityBootstrap`) and `AppImageCacheManager.instance.storageFallbackEvents`.
3. Builds:
   - `theme = buildAppTheme(...)`;
   - `localizationsDelegates = runtimeLocalizationsDelegates(...)` (runtime delegate + built-in delegates);
   - `supportedLocales = RuntimeLocalizationsDelegate.supportedLocales(...)`;
   - `MaterialApp.router` with:
     - `title: "C2"` (literal; the app's real name is in native launcher label);
     - `theme` / dark theme, `themeMode` (Material `ThemeMode` instance from buildAppTheme);
     - `routerConfig: <GoRouter>`;
     - `locale` derived from the current `LocalePreference` (with `bundledLocaleFor` fallback);
     - localizations delegates + supported locales;
     - `builder` composing global bootstrap wrappers around `child` (below).
4. Global wrappers placed in the root builder (`[code]` allocations in `C2App.build`):
   - `ImageCacheStorageNoticeBootstrap` — shows a notice when image cache storage falls back/unavailable;
   - `ClarityBootstrap` — initialises Microsoft Clarity when enabled and syncs screen names/user id;
   - `PaymentPendingRecoveryBootstrap` — recovers pending purchase state;
   - `MembershipSubscriptionRuntimeBootstrap` — starts membership subscription runtime (purchase stream listener, delegate wiring);
   - `StartupLifecycleGate` — intercepts app lifecycle/resume to gate/refresh startup policy;
   - `PendingRouteBootstrap` — consumes pending push/deep-link route signals and navigates to notification/chat routes after auth is ready;
   - `PushRuntimeBootstrap` — attaches push runtime to app lifecycle and registration token refresh.
   The exact nesting order is not semantically important; each wrapper is a `ConsumerStatefulWidget` that observes providers. `[code]` `bootstrap/app.dart` + wrapper classes.

---

## 7. Startup + auth state machine

`AuthState` (immutable, 4 fields) `[code]` `features/auth/application/auth_state.dart`:

| Field | Type | Meaning |
|---|---|---|
| `user` | `AuthUser?` | Logged-in user, `null` when logged out |
| `startupStatus` | `StartupStatus` | Result of `/api/app/startup` (blocked/upgrade flags, language directory, internalUser, safeMode) |
| `isLoading` | `bool` | Any auth/startup operation in progress |
| `accountUnavailable` | `bool` | Account deletion / account permanently unavailable state |

`AuthNotifier` is a Riverpod `Notifier<AuthState>`. Its `build()` starts **`_runStartup()`** in a microtask. `[code]` `auth_notifier.dart`.

### 7.1 `_runStartup()` sequence

```mermaid
sequenceDiagram
    participant AN as AuthNotifier
    participant R as AuthRepository
    participant P as passport.whispy.ai
    participant A as api.whispy.ai
    participant L as LanguageCoordinator

    AN->>R: fetchStartupStatus()
    R->>A: GET /api/app/startup (public)
    A-->>R: {blocked, blockReason, forceUpgrade, forceUpgradeReason, internalUser, safeMode, supportedLanguages, languageResources}
    R-->>AN: StartupStatus
    AN->>AN: DebugNetworkProxyState.updateInternalUser(internalUser)
    AN->>L: identityChanging() → updateDirectory(status) → language coordinator
    alt no cached session
        AN->>R: restoreCachedSession() → null
        AN->>L: finishStartup()
        AN->>AN: _transitionToLoggedOut()
    else cached session exists
        AN->>R: refreshCurrentUser()
        R->>A: GET /api/user/detail?countryCode=<storefront or empty>
        alt 200 + data
            A-->>R: AuthUser
            AN->>AN: _acceptUser(user, source: "session_restore")
            AN->>L: finishStartup()
        else business error errNo=4001 (passport session invalid)
            AN->>R: clearCachedSession()
            AN->>L: finishStartup()
            AN->>AN: _transitionToLoggedOut()
        end
    end
```

Details:

- `StartupStatus` is always fetched first and stored in state; **blocking/force-upgrade decisions are enforced by the router redirect to `/startup`** using `startupStatus.blocked` / `forceUpgrade` (see `app_router.dart` redirect logic), not by throwing. `[code]`/`[inferred]` router logic.
- If the startup request itself fails, the notifier keeps a default/empty startup status and proceeds (so the app is not permanently bricked by a transient startup error). `[inferred]` from error handling in `_runStartup`.
- `refreshStartupGate()` re-runs startup status fetch (used on app foreground/resume by `StartupLifecycleGate` and by startup page retry), updates `internalUser`, updates directory and language observation; it does **not** re-run login. `[code]`
- Startup page (`bootstrap/startup/startup_page.dart`): shows splash/logo/wordmark/background (`assets/auth/startup_background.png`, `startup_logo.png`, `startup_wordmark.png`), blocked/upgrade card with reason text, action handler provider (`startupActionHandlerProvider` → `PlatformStartupActionHandler` with `openStoreUri`, `launchUrlExternally`, `exitApp`). Store URI is Android `https://play.google.com/store/apps/details?id=com.nexbase.whispy` (iOS variant also present in code). A mainland-banned view is recorded once (`_recordMainlandBannedViewOnce`) when blocked. `[code]` (exact blocked-reason branching in UI is `[inferred]`).

### 7.2 Login / logout transitions

- **Email OTP login:** `AuthNotifier.sendEmailCode(email, loginNotice: "1")` → repo → `POST /session/submit/sendemailcode` (form-urlencoded). Then `loginWithEmail(email, code, invitation?)` → repo → `POST /session/submit/emaillogin` → PassportAuthResult `{session, isNewUser}` → `_completePassportLogin` → `GET /api/user/detail` → save session → `AuthNotifier._acceptUser`.
- **OAuth login:** login page requests identity token from `OAuthCredentialProvider` (`google` → GoogleSignIn `authenticate()` → `authentication.idToken`; `apple` → `SignInWithApple.getAppleIDCredential` → `identityToken`), then `AuthNotifier.loginWithOAuth(identityToken, OAuthProvider.google|apple, countryCode, loginNotice: "1")` → same `/session/submit/oauthlogin` path (body uses key `code` for the token).
- **Accepting a user (`_acceptUser`)**: cancels stale startup/session work when superseded, resets user-scoped state when needed, reconciles language preference (identity change → account language), updates observability identity (`DreamieObservabilityControl.setIdentity`), sets `AuthState(user: ...)`, seeds/refreshes `walletNotifierProvider` from `AuthUser` (`refreshFromUserDetail` / `seedFromUserDetail`), records auth operation acceptance. `[code]` (some branch details `[inferred]`)
- **Logout:** `AuthNotifier.logout()` notifies push installation lifecycle, calls `AuthRepository.logout()`:
  1. `POST /session/submit/logout` (form-urlencoded; best effort);
  2. `AuthLocalDataSource.clearSession()` removes `auth.session` from `AppCache` and clears the static active session, in **both success and failure paths** (exception rethrown after clearing); `[code]`
  3. notifier transitions state to logged out and resets user-scoped state.
- **Account deletion:** `deleteAccount()` requires cached session, calls `POST /api/user/account/delete` with body `{"confirm": true}` `[code]` (literal `true` set at `0xaed964`). The response must have `data.deleted == true`, otherwise `StateError("Account delete did not return deleted=true.")` is thrown; on success the local session is cleared and the notifier transitions to logged out. `[code]`
- **Profile updates:** `updateProfile(name, gender, age, introduction, avatarUrl, language, invitationCode)` → `POST /api/user/profile/update`; repository calls `fetchUserDetail` afterwards and merges updated fields (preserving avatar if omitted). `[code]`

### 7.3 User-scoped state cleanup

`bootstrap/user_scoped_state_cleanup.dart::userScopedStateCleanupProvider` listens to identity changes (`AuthState` user identity/generation) and invalidates/clears user-scoped providers for **`chat`, `home`, `profile`, `search`, `wallet`** scopes; failures are logged as `"user_scoped_state_cleanup_failed scope=..."`. First-page caches in MMKV (`home.feed.firstPage`, `chat.list.firstPage`) and similar local flags are reset via the notifiers/data layers. `[code]` (exact list of cleared providers is in `_clearUserScopedState` call targets; labels confirmed).

---

## 8. Rebuild checklist for the client bootstrap

To reproduce the client runtime:

1. Flutter app, portrait-only, deferred first frame while bootstrapping; `providerScope` overrides as in §4.
2. Implement `ApiRuntimeState` common params populated from package info, locale, timezone, CUID; defaults exactly as table in §3.
3. Use MMKV for `AppCache`; JSON file stores for `settings`, language runtime files, `push_runtime`, `runtime_analytics`.
4. Read `LocalePreference` from settings before first frame; resolve fallback locale via bundled English when device locale is unsupported.
5. After auth: call `/api/app/startup` first, respect `blocked`/`forceUpgrade` via `/startup` gate, then restore session (`auth.session`) and fetch `/api/user/detail`; on business code `4001` clear session and show login.
6. Wire language runtime to startup `languageResources`; SHA-256 verify downloaded bundles before activating.
7. Add global lifecycle wrappers (push, pending routes, startup lifecycle, membership runtime, payment recovery, Clarity, image cache notice) around the router child.
8. Provide three bottom tabs (Home, Chats, ME) and the route table from `00-overview/architecture.md`.
