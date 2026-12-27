# Appendix — Dart / Flutter Libraries Observed in the AOT Snapshot

Source: every `package:<name>` reference in the Blutter asm output (`libapp.so` Dart snapshot) plus package-specific libraries (`asm/<pkg>/...`). Exact semver versions are **not recoverable** from the compiled snapshot (no `pubspec.lock` / `package_config.json` in the APK); versions listed are "unknown" unless implied by API surface (e.g. `google_sign_in` v7 style `GoogleSignIn.instance.authenticate()`). `[code]` for presence/usage; `[inferred]` for roles.

## App code

| Package | Role |
|---|---|
| `c2_app` | The application package (all `features/*`, `core/*`, `bootstrap/*`, `shared/*`, `l10n/*`). Project codename `dreamie` in file paths. |

## State management & architecture

| Package | Role |
|---|---|
| `flutter_riverpod`, `riverpod` | State management/DI (`ConsumerWidget`, `Notifier`, `AsyncNotifier`, providers, overrides). |
| `freezed_annotation`, `json_annotation` | Annotations for immutable models / JSON serialization code generation (generated code is compiled in). |
| `equatable` | Value equality on some domain models. |
| `collection` | Collection utilities. |
| `rxdart` | Reactive stream helpers (used in chat/async flows). |
| `async`, `easy_debounce`, `synchronized`, `clock` | Async helpers, debouncing, locks, testable time. |

## Navigation, deep links & lifecycle

| Package | Role |
|---|---|
| `go_router` | Declarative router (`GoRouter`, redirects, route matching, platform-adaptive pages). |
| `app_links`, `app_links_platform_interface` | Incoming app links / deep links. |
| `url_launcher`, `url_launcher_android`, `url_launcher_platform_interface` | Launch external URLs (store, legal pages, social links, Stripe browser checkout). |
| `flutter_fgbg` | App foreground/background lifecycle observation (push/startup refresh). |

## HTTP, DNS & serialization

| Package | Role |
|---|---|
| `dio` | HTTP client (`BaseService`, `HybridApiClient`, multipart, streams). |
| `dio_doh` | DNS-over-HTTPS resolver integration (`httpdns.whispy.ai`, Cloudflare). |
| `dio_cookie_manager`, `cookie_jar` | Cookie persistence & injection for the session cookie. |
| `http`, `http_parser` | Secondary HTTP usage (e.g. language pack downloads / utilities). |
| `protobuf`, `fixnum` | Protobuf runtime + 64-bit integer helpers (used by SDK/analytics internals). |
| `mime` | Media type detection for multipart/upload. |
| `crypto` | Hashing primitives (SHA-256 verification of language bundles etc.). |
| `xxh3` | Fast non-cryptographic hashing (cache keys / analytics). |
| `uuid` | `requestId` UUID v4 generation, client request ids. |
| `jni`, `jni_flutter` | Calling Android Java/Kotlin APIs from Dart (platform bridge, e.g. device/ID integrations). |

## Storage & caching

| Package | Role |
|---|---|
| `mmkv`, `mmkv_android`, `mmkv_platform_interface` | Key-value cache backing `AppCache` (`auth.session`, first-page caches, flags). |
| `flutter_secure_storage`, `flutter_secure_storage_platform_interface` | Secure key/value storage (CUID cache). |
| `sqflite_common`, `sqflite_android`, `sqflite_platform_interface` | SQLite plugin packages present in snapshot; no direct `c2_app` database code recovered under `asm/c2_app` (likely transitive or used by SDK). |
| `flutter_cache_manager`, `cached_network_image`, `cached_network_image_platform_interface` | Image/media disk cache (`AppImageCacheManager`). |
| `path`, `path_provider`, `path_provider_android`, `path_provider_platform_interface`, `path_parsing` | Filesystem paths for JSON stores, language packs, image cache, crop workspace. |
| `file`, `cross_file` | File abstractions. |

## Firebase & push

| Package | Role |
|---|---|
| `firebase_core` (+ platform interface) | Firebase initialisation. |
| `firebase_analytics` (+ platform interface) | Analytics events (bridged through dreamie_sdk adapters). |
| `firebase_crashlytics` (+ platform interface) | Crash reporting. |
| `firebase_messaging` (+ platform interface) | Push notifications; background handler; registration token. |
| `firebase_app_installations` (+ platform interface) | Firebase installation ID (`fid`) for push installation sync. |
| `_flutterfire_internals` | Internal FlutterFire helpers. |

## Analytics, attribution & observability

| Package | Role |
|---|---|
| `dreamie_sdk` | In-house SDK: internal analytics (`autotrack.whispy.ai`), attribution (AppsFlyer/Facebook wrappers), observability control, identity, persistent first-open/runtime state. Source asm under `asm/dreamie_sdk/`. |
| `appsflyer_sdk` | AppsFlyer install/event attribution (`afId`, events). |
| `facebook_app_events` | Meta/Facebook app events (registration/completion events in auth flows). |
| `clarity_flutter` | Microsoft Clarity session recordings/analytics; project ID `xmm2di5g8h` (**SENSITIVE client-exposed**). |
| `advertising_id`, `android_id` | Android advertising ID / Android ID access for attribution. |
| `device_info_plus` (+ platform interface) | Device model/OS version info (common params, diagnostics, attribution). |
| `package_info_plus` (+ platform interface) | App version/package name (`vc`, `av`, runtime context). |
| `connectivity_plus` (+ platform interface) | Network type/connectivity snapshot. |
| `flutter_timezone` | Local timezone for common params. |

## Sign-in

| Package | Role |
|---|---|
| `google_sign_in`, `google_sign_in_android`, `google_sign_in_platform_interface` | Google Sign-In (v7-style singleton API: `initialize`, `supportsAuthenticate`, `authenticate`, `authentication.idToken`). |
| `sign_in_with_apple`, `sign_in_with_apple_platform_interface` | Sign in with Apple (`isAvailable`, `getAppleIDCredential`, identity token). |

## Payments

| Package | Role |
|---|---|
| `in_app_purchase`, `in_app_purchase_android`, `in_app_purchase_storekit`, `in_app_purchase_platform_interface` | Play Billing / StoreKit purchases for gem packs and subscriptions; purchase verification payloads; subscription management. Stripe web payment uses an external checkout URL, not an SDK. |

## Web views & hybrid activities

| Package | Role |
|---|---|
| `hybrid` | In-house hybrid activity bridge package (JS ↔ native messaging, headers, request validation). Source under `asm/hybrid/`. |
| `flutter_inappwebview`, `flutter_inappwebview_android`, `flutter_inappwebview_platform_interface` | In-app browser / hybrid activities. |
| `webview_flutter`, `webview_flutter_android`, `webview_flutter_platform_interface` | Secondary WebView usage (web pages/legal/etc.). |

## Media & rendering

| Package | Role |
|---|---|
| `image_picker`, `image_picker_android`, `image_picker_platform_interface` | Pick images from gallery/camera. |
| `image_cropper`, `image_cropper_platform_interface` | Crop avatars/character images. |
| `image` | Pure-Dart image decoding/compression (`core/media/local_image_compressor.dart`). |
| `video_player`, `video_player_android`, `video_player_platform_interface` | Video playback (memory reels/videos). |
| `flutter_svg`, `vector_graphics`, `vector_graphics_codec`, `vector_graphics_compiler` | SVG rendering. |
| `flutter_markdown_plus`, `markdown`, `petitparser`, `xml`, `source_span`, `string_scanner`, `term_glyph` | Markdown rendering in chat/content, HTML/XML utilities, text parsing. |
| `flutter_localizations`, `intl`, `characters` | Localization delegates, date/number formatting, Unicode grapheme handling. |
| `material_color_utilities`, `vector_math` | Flutter theming (Material 3 color) and vector math. |

## Other platform/utility

| Package | Role |
|---|---|
| `ffi` | Dart FFI (native library calls from SDKs). |
| `plugin_platform_interface`, `stack_trace` | Plugin/platform interfaces and stack trace utilities. |
| `archive` | Archive/compression handling (downloads/packaging support). |
| `file`, `cross_file`, `image`, `petitparser`, `xml` | Supporting utilities. |

---

### Packages seen in the broader snapshot (`asm/` beyond `asm/c2_app`)

`appsflyer_sdk`, `facebook_app_events`, `hybrid`, `dreamie_sdk`, plus Flutter framework/SDK packages (`flutter`, `flutter_test`, `meta`, `sky_engine`, `dart:*`) and transitive packages from the list above. Anything in the snapshot that is not referenced from `asm/c2_app` is either used by a plugin/SDK or dead code retained by the AOT snapshot.

### Package version notes

- `google_sign_in` API usage (`GoogleSignIn.instance.supportsAuthenticate()/authenticate()/GoogleSignInAccount.authentication`) is the **v7** API family (new Credential Manager-based flow). `[code]`
- `flutter_riverpod`/`riverpod` usage includes `NotifierProvider`, `Provider`, `AsyncNotifier`-style classes, `ProviderScope.overrides`, `ref.listen`/`ref.watch`/`ref.read`. `[code]`
- No exact versions can be produced; if exact parity is needed, reconstruct a `pubspec.yaml` with compatible major versions and regenerate the platform plugin registrant.
