# Appendix — Evidence Index

Where each major claim in these docs comes from. Raw addresses are Blutter/IDA ELF virtual addresses as shown in `blutter_out/asm/c2_app/...` (`// ** addr: 0x...`); **add `0x100000` for Ghidra** (image base `0x100000`). `pp+...` and `Obj!X@...` values are in `blutter_out/pp.txt` / `objs.txt`.

## Artifacts

| Artifact | Path |
|---|---|
| v1.7.11 arm64 XAPK | `/home/napol/oiezfh/Whispy+AI_1.7.11_APKPure_arm64.xapk` |
| Extracted splits | `/home/napol/oiezfh/whispy_1711_arm64/` (`com.nexbase.whispy.apk`, `config.arm64_v8a.apk`, `config.en.apk`, `config.mdpi.apk`, `manifest.json`) |
| `libapp.so` (analysis target) | `/home/napol/oiezfh/whispy_1711_arm64/lib/arm64-v8a/libapp.so` (17,499,024 bytes) |
| Blutter asm (c2_app) | `/home/napol/oiezfh/blutter_out/asm/c2_app/` (483 files, 21,984 functions) |
| Blutter constant pool / objects | `/home/napol/oiezfh/blutter_out/pp.txt`, `objs.txt` |
| Ghidra project (21,984 imported `c2_app.*` functions) | `/home/napol/oiezfh/ghidrapro/` |
| Blutter run log (Dart 3.12.0, snapshot hash, exit 0) | `/home/napol/oiezfh/blutter_run.log` |
| Function maps | `/home/napol/oiezfh/blutter_out/ghidra_functions.tsv`, `ghidra_functions_c2_app.tsv` |
| Import script | `/home/napol/oiezfh/ghidra_scripts/ImportBlutterFunctions.java` |
| Live probes (2026-12-27) | `/home/napol/oiezfh/docs/90-appendix/probes/` |

## Claim → source map

### Build, bootstrap, runtime

| Claim | Source file | Raw address(es) |
|---|---|---|
| `main()` only awaits `bootstrap()` | `main.dart` | `main 0x10887ec` |
| Bootstrap order: binding, deferFirstFrame, portrait-only orientation, CUID/logger/language probe/JsonFileStore, language runtime, API state, AppCache, dreamie_sdk, push background, asset preload, image/media, locale pref, provider overrides, `runApp` | `bootstrap/app_bootstrap.dart` | `bootstrap 0x1088830`, `_configureApiRuntimeState 0x109ca58`, `_createBootstrapRuntimeContext 0x109edec`, `_loadInitialLocalePreference 0x109eefc` |
| Portrait-only (`DeviceOrientation.portraitUp`) | `bootstrap/app_bootstrap.dart` + `objs.txt` | `Obj!DeviceOrientation@124ccf1` |
| Language runtime files & packs | `bootstrap/l10n/language_runtime_composition.dart`, `core/l10n/*` | `LanguageRuntimeComposition.create` (strings `dreamie_language_initialization.json`, `dreamie_language_directory.json`, `/language_packs`) |
| Provider overrides list | `bootstrap/app_provider_overrides.dart` | `buildAppProviderOverrides 0x108981c` |
| `C2App` root widget, title `"C2"`, global wrappers | `bootstrap/app.dart` | `C2App.build 0xe62958` |
| `AuthNotifier` state machine / startup run | `features/auth/application/auth_notifier.dart` | `build 0xddfadc`, `_runStartup 0xddfb8c`, `refreshStartupGate 0x8e6744`, `_acceptUser 0x7d460c`, `_transitionToLoggedOut 0xaed714`, `_isPassportSessionInvalid 0xde0084` |
| `AuthState` fields | `features/auth/application/auth_state.dart` | `AuthState.copyWith 0x800dd0` (named params `accountUnavailable`, `isLoading`, `startupStatus`, `user`) |
| Route table & native aliases | `bootstrap/router/app_router.dart`, `routes.dart` | `appRouterProvider 0xe66d74`, `_withNativeEntryRoutes 0xe69b14`, `AppRoutes.*` in `routes.dart` |
| Bottom tabs Home / Chats / ME | `bootstrap/shell/app_shell.dart` | `_buildBottomNav 0xa877b8`, `_onTabTap 0xa87b04` |
| User-scoped cleanup scopes | `bootstrap/user_scoped_state_cleanup.dart` | `_clearUserScopedState 0xe63b30` (strings `chat`, `home`, `profile`, `search`, `wallet`) |
| Clarity project ID `xmm2di5g8h` | `bootstrap/observability/clarity/clarity_config.dart` | `ClarityBootstrapConfig.enabled 0xc3ca9c` |
| Dreamie SDK analytics URLs | `pp.txt` `Obj!InternalAnalyticsAppProfile@12280c1`, `core/attribution/attribution_backend_reporter.dart` | `report 0xb238f8` |

### Networking & auth transport

| Claim | Source file | Raw address(es) |
|---|---|---|
| API/Passport base URLs & `/session/` routing | `core/network/base_service.dart` | `ApiRuntimeConfig.fromEnvironment 0x7ff3b8`, `baseUrlForPath 0x7ff118` |
| Runtime base URL override normalisation | `core/network/runtime_network_config.dart` | `normalizedBaseUrl 0x7ff5a4` |
| DoH resolver JSON & `DioDoh.attach` | `core/network/base_service.dart` | `_createDio 0x808120`, `_parseDohResolvers 0x82afe4` |
| Dio timeouts 10 s / 30 s | `core/network/base_service.dart` | `_createDio 0x808120` (Duration constants `10000000`, `30000000`) |
| Interceptors ensured (session cookie, CookieManager, debug logging, error)` | `core/network/base_service.dart` | `_configureDio 0x807ea4` |
| Shared in-memory `CookieJar` | `core/network/base_service.dart` | `ApiServiceContext.fromEnvironment 0x82bf94`, `_sharedCookieJar 0x82c028` |
| Session cookie sync (value, path `/`, epoch expiry when empty) | `core/network/runtime_session_cookie_interceptor.dart` | `onRequest 0xf800dc`, `_syncRuntimeSessionCookie 0xf80154` |
| Static active session field (offset `0x10e4`) set/cleared | `features/auth/data/auth_local_datasource.dart`, `auth_repository_impl.dart` | `saveSession 0x7ed9e8`, `restoreSession 0x8fafa4`, `clearSession 0x7eb6b8`, `_completePassportLogin 0x7ed7dc` |
| `auth.session` MMKV key & non-empty rule | `features/auth/data/auth_local_datasource.dart`, `objs.txt` | `Obj!AppCacheKey@1256b11` (`auth.session`), `ArgumentError("Session must not be empty.")` |
| Common params keys & defaults | `core/network/api_common_params.dart` | `ApiRuntimeState.configure 0x109cd74`, `RuntimeApiCommonParamsProvider.commonParams 0xf8581c` |
| `requestId` merge logic & UUID v4 | `core/network/base_service.dart` | `_requestParamsFor 0x7ff958` |
| Headers by `RequestBodyType` | `core/network/base_service.dart` | `_headersFor 0x7ff804`, `_optionsFor 0x7ff6b8` |
| POST Map body merged with common params; multipart fields merged | `core/network/base_service.dart` | `_requestBodyFor 0x80065c`, `_multipartBodyFor 0xb90360` |
| Business error fields (`errNo`/`code`, `errMsg`/`errstr`/`msg`/`message`, `statusCode`, `"0"` success) | `core/network/network_error.dart` | `_messageFrom 0x7f3540`, `businessExceptionFromData 0x7f3768`, `_isSuccessCode 0x7f39a8` |
| DioException kind mapping (cancel→cancelled; timeouts→timeout; unknown; http) | `core/network/network_error.dart` + `pp.txt` objects | `_kindFromDioException 0x7f34a4` |
| `NetworkExceptionKind` values & codes | `objs.txt`, `network_error.dart` | `Obj!NetworkExceptionKind@12562b1/51/71/91/31` |
| Error interceptor handling once (`dreamie.network.errorHandled`) | `core/network/network_error.dart` | `onResponse 0xf871dc`, `onError 0xf87708`, `_handleOnce 0xf873ac` |
| Request error mapping / logging | `core/network/base_service.dart` | `_throwRequestError 0x7f206c`, `_request 0x7f1fc4` |
| SSE parser behaviour & JSON-instead-of-SSE errors | `core/network/sse_parser.dart` | `parseValidatedStream 0x9246a8`, `_throwForJsonStreamResponse 0x926afc`, `_parseFrame 0x926368` |
| Network connectivity probes `1.1.1.1` / `8.8.8.8` | `core/network/network_connectivity_probe.dart` | `_run 0x7f5578`, `_probe 0x7f5a44` |
| Hybrid bridge request shape, header sanitisation, `x-session` | `core/network/hybrid_api_client.dart`, `core/hybrid/hybrid_activity_handlers.dart` | `send 0xc4a444`, `_HybridHeaderOverrides.parse 0xc4bec4`, `replacesIdentity 0xf86228` |
| Debug redaction keys | `core/network/network_debug_observer.dart`, `core/logging/sensitive_log_redactor.dart` | `_isSensitiveLogKey 0x7f2e30`, `redactText 0x7d3dfc` |

### Auth endpoints, models & flows

| Claim | Source file | Raw address(es) |
|---|---|---|
| `/api/user/detail`, `countryCode`, AuthUser parse | `features/auth/data/auth_remote_datasource.dart` | `fetchUserDetail 0x7ee47c`, `_payloadFrom 0x7f1b64`, `_storefrontCountryCodeForUserDetail 0x7ffbf0` |
| `/session/submit/oauthlogin` form fields & conflict parsing | `features/auth/data/auth_remote_datasource.dart` | `loginWithOAuth 0x7ffca4`, `_passportFormFields 0x8009c0`, `_authLoginConflictFrom 0x7ffe78`, `_passportAuthResultFrom 0x8003b0` |
| `/session/submit/sendemailcode` fields | `features/auth/data/auth_remote_datasource.dart` | `sendEmailCode 0x8a3cd4` |
| `/api/app/startup` parsing & fields | `features/auth/data/auth_remote_datasource.dart` | `fetchStartup 0x8e8db8`, `_startupStatusFrom 0x8e8e28` |
| `/api/user/account/delete` `{confirm:true}` & `deleted` check | `features/auth/data/auth_remote_datasource.dart` | `deleteAccount 0xaed91c` |
| `/session/submit/emaillogin` fields | `features/auth/data/auth_remote_datasource.dart` | `loginWithEmail 0xb3bbc0` |
| `/api/user/profile/update` fields & completeProfileSetup | `features/auth/data/auth_remote_datasource.dart` | `updateProfile 0xb3fe34` |
| `/session/submit/logout` | `features/auth/data/auth_remote_datasource.dart` | `logout 0xbae0a4` |
| Session-first login flow, fetch detail, save session | `features/auth/data/auth_repository_impl.dart` | `_completePassportLogin 0x7ed7dc` |
| Refresh current user via cached session | `features/auth/data/auth_repository_impl.dart` | `refreshCurrentUser 0x8faf28` |
| Logout clears local session even on failure | `features/auth/data/auth_repository_impl.dart` | `logout 0xbadff4` |
| Delete account clears session & validates result | `features/auth/data/auth_repository_impl.dart` | `deleteAccount 0xaed848` |
| Google / Apple identity token providers | `features/auth/data/oauth_credential_provider.dart`, `features/auth/domain/oauth_provider.dart` | `identityTokenFor 0x83185c`, `_googleIdentityToken 0x8318bc`, `_appleIdentityToken 0x831e20`; `Obj!OAuthProvider@1255971` google, `@1255991` apple |
| AuthUser 21 keys / nested models / enums | `features/auth/domain/auth_session.dart` | `_$AuthUserToJson 0x72b20c`, `_$AuthUserFromJson 0x7ee594`, `_readGems 0x7f19b4`, `UserMembershipSnapshot.tryParse 0x7ef1c8`, `UserPushPreferences.tryParse 0x7eefc4`, `DailyTaskItem.toJson 0x72c63c`, `DailyTaskState.toJson 0x72c294`, `DailyCheckinReward.toJson 0x72cd68`, `DailyCheckinState.toJson 0x72c924` |
| Enum wire values | `objs.txt` | `Obj!DailyTaskJumpTarget@*`, `DailyTaskStatus`, `DailyTaskMetric`, `UserMembershipProvider`, `UserMembershipBillingCycle`, `UserMembershipPlanTier`, `UserMembershipTier`, `AuthLoginMethod` |
| StartupStatus fields/toString | `features/auth/domain/startup_status.dart` | `_StartupStatus.toString 0xdbaf3c` |
| Feedback GET user config aliases | `features/profile/data/daily_checkin_remote_datasource.dart` | `fromJson 0xe64148`, `fetchUserConfig 0xe640c0`, `claimDailyCheckin 0xb99428`, `claimDailyTask 0xb9787c` |

### Config, storage & other models

| Claim | Source file | Raw address(es) |
|---|---|---|
| `/api/common/v1/config` parse & required fields | `features/common_config/data/common_config_remote_datasource.dart` | `fetchConfig 0xab9cc4`, `_configFromResponse 0xab9d54`, `_chatModeFrom 0xabb568` |
| MembershipBenefitsConfig strict parsing | `features/common_config/domain/common_config_models.dart` | `MembershipTierBenefits.tryParse 0xaba18c`, `MembershipBenefitsConfig.tryParse 0xaba060` |
| `AppCacheKey` wire values | `core/cache/cache_key.dart`, `objs.txt` | `Obj!AppCacheKey@1256b11` … `@1256cd1` |
| MMKV cache façade | `core/cache/app_cache.dart`, `mmkv_cache_store.dart` | `AppCache.initialize 0x109c3e0`, `MmkvCacheStore.instance 0x109c438` |
| Secure storage CUID cache | `core/runtime/platform_cuid_cache_store.dart`, `platform_cuid_source.dart` | `writeFinalCuid 0xc6c6d0`, `readFinalCuid 0xc6ce08` |
| Push sync/unbind body | `core/push/push_models.dart`, `push_installation_remote_datasource.dart` | `toRequestBody 0xf89250`, `sync 0xf891d0`, `unbind 0xf8dcb0` |
| Payment request keys & membership operation models | `features/paywall/domain/payment_iap_api.dart`, `third_party_payment.dart`, `features/membership/domain/membership_subscription_api.dart` | `GooglePaymentVerificationRequest.toJson 0xb6b2f8`, `ApplePaymentVerificationRequest.toJson 0xb6b6ec`, `WebPaymentOrderRequest.toJson 0xb64b5c`, `MembershipOperationRequest.toJson 0xb1aea0`, `MembershipPurchaseOperation.fromJson 0xb1c5f4`, `MembershipChangeOperation.fromJson 0xb1a318` |
| Endpoint strings & call sites (all 87) | `*/data/*_remote_datasource.dart`, `*/data/http_*_api.dart`, `core/push/*`, `core/media/*`, `core/attribution/*` | see `endpoint-index.md` source column + `ghidra_functions_c2_app.tsv` |

### Live probes

| Claim | Evidence |
|---|---|
| `/api/app/startup` public response shape, 20 languages, CDN bundle URLs | `probes/startup.json` |
| `/api/common/v1/config` public response shape, tags/chatModes/membershipBenefits/costs | `probes/common-config.json` |
| `/api/user/detail` unauthenticated → `{"errNo":4001,"errMsg":"unauthorized","data":{}}` HTTP 200 | `probes/user-detail-unauthorized.json` + `.headers.txt` |
| Cloudflare headers & `request-id` format | `probes/user-detail-unauthorized.headers.txt` + probe run logs recorded in `probes/README.md` |

---

## Reproducing the analysis

1. Extract `blutter_out` from v1.7.11 arm64 `libapp.so` with Blutter (Dart 3.12.0 runtime).
2. Import names into Ghidra (`ghidra_functions.tsv` / `ghidra_functions_c2_app.tsv`) using `ImportBlutterFunctions.java` — Ghidra addresses = raw + `0x100000`.
3. Search asm with `/tmp/opencode/asmparse.py` pattern (see repository working notes) or `grep`; consult `pp.txt`/`objs.txt` for constants/enums.
4. Re-run probes with `probes/README.md` template only if needed; keep them unauthenticated and low-rate.
