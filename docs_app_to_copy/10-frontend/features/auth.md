# Feature Deep-Dive — Authentication & Account

Scope: login screen, email OTP flow, Google/Apple OAuth, Passport session lifecycle, profile completion/update, language update, logout, account deletion, login-conflict handling.

Sources: `features/auth/**`, `bootstrap/router/*`, `features/settings/**` (locale), `core/network/*`. `[code]` unless tagged otherwise. Shared startup/session-restore mechanics are in `10-frontend/bootstrap-and-runtime.md` and `10-frontend/networking.md`; this document focuses on the feature's screens, state and API contract.

---

## 1. Screens and widgets

| Screen / widget | File | Behaviour |
|---|---|---|
| Login method picker `/login` | `presentation/pages/login_page.dart` | Buttons for Google, Apple, Email; legal notice with links to `https://whispy.ai/terms` and `https://whispy.ai/privacy` (opened via URL launcher); starts OAuth or navigates to `/login/email`. Login-conflict dialog (`widgets/auth_login_conflict_dialog.dart`) can be shown here/after OAuth. |
| Email entry `/login/email` | `presentation/pages/email_login_page.dart` | Email input + validation; may carry `?email=` query via `AppRoutes.emailLoginWithEmail(email)`. Submits `sendEmailCode` then navigates to `/login/email-code?email=...` (`AppRoutes.emailCodeWithEmail`). Also accepts an OAuth retry flow (`email_conflict_retry` analytics) where a Google/Apple button is shown after an email conflict. |
| Email code `/login/email-code` | `presentation/pages/email_code_page.dart` | 6-digit code input (visual code boxes), resend timer/button that calls `sendEmailCode` again, "verify" calls `loginWithEmail(email, code, invitation?)`. |
| Profile setup gate | `presentation/widgets/profile_setup_gate.dart` | Blocks app shell when logged-in user has `profileSetupRequired == true`; collects name/gender/age (plus optional intro/avatar) and calls `completeProfileSetup`. |
| Login conflict dialog | `presentation/widgets/auth_login_conflict_dialog.dart` | Displays "Login method conflict" with the last-used method (`email` / `google` / `apple`) and routes the user to the right flow (e.g., email login or OAuth button). |
| Startup gate `/startup` | `bootstrap/startup/startup_page.dart` | Rendered when startup status is blocked / force-upgrade required; see bootstrap doc. |

Additional auth UI/state:
- `presentation/providers/auth_providers.dart` — providers: `authRemoteDataSourceProvider`, `authLocalDataSourceProvider`, `authRepositoryProvider`, `oauthCredentialProvider`, `authLoginOutcomeReporterProvider`, `authNotifierProvider`.
- `profile_setup_gate.dart` also contains the profile setup form validation/flow.
- `auth_error_presenter.dart` maps typed auth exceptions/codes to user-facing messages.
- `auth_analytics_recorder.dart` + `auth_analytics_catalog.dart/events.dart` record auth funnel events: `auth_view`, `auth_email_click`, `auth_google_click`, `auth_apple_click`, `auth_verification_view`; operation events (`authOperationStartDefinition` / `authOperationResultDefinition`) with `send_code`, `login`, etc. and stage/progress fields. `[code]`

### Legal & platform strings

- Terms: `https://whispy.ai/terms`; Privacy: `https://whispy.ai/privacy`; EULA (global legal links): `https://www.whispy.ai/EULA`. `[code]`
- Apple sign-in is unavailable on Android in practice (`SignInWithApple.isAvailable` false → `UnsupportedError("Sign in with Apple is not available on this platform.")`); the button/flow handles that gracefully. `[code]`
- Login page legal text and conflict dialog strings are localised (`l10n/*`). `[code]`

---

## 2. OAuth credential acquisition

`SdkOAuthCredentialProvider.identityTokenFor(OAuthProvider provider)` `[code]` `features/auth/data/oauth_credential_provider.dart`:

| Provider | Enum | Flow | Returns |
|---|---|---|---|
| Apple | `OAuthProvider.apple` (index 0) | `SignInWithApple.isAvailable()` → if false `UnsupportedError`; `SignInWithApple.getAppleIDCredential(...)`; user cancel → `null` | `credential.identityToken` (`String?`) |
| Google | `OAuthProvider.google` (index 1) | Lazily calls `GoogleSignIn.instance.initialize()` once, `supportsAuthenticate()` (if false / not supported → error/cancel path), `authenticate()`; maps `GoogleSignInExceptionCode` user-cancel-like codes to `null`; takes `account.authentication.idToken`; missing token → `OAuthCredentialException` | `String? idToken` |

- The provider uses the google_sign_in v7 singleton API; no server client ID is hardcoded in Dart — it comes from native Google Sign-In configuration (`google-services.json` / Info.plist equivalent). `[code]`/`[inferred]`
- Errors other than cancellation propagate as exceptions and are presented by the login page; `OAuthCredentialException` has a `toString()` of `OAuthCredentialException(...)`. `[code]`

---

## 3. Auth state & notifier API

`AuthState` fields (immutable, `copyWith`): `user: AuthUser?`, `startupStatus: StartupStatus`, `isLoading: bool`, `accountUnavailable: bool`. `[code]`

`AuthNotifier` (Riverpod `Notifier<AuthState>`) public methods and effects `[code]` `features/auth/application/auth_notifier.dart`:

| Method | Inputs | Behaviour |
|---|---|---|
| `build()` | — | Returns default `AuthState`; schedules `_runStartup()` in a microtask. |
| `_runStartup()` | — | Startup fetch → internal-user update → directory/language update → restore cached session → refresh user or logout/clear invalid session (see bootstrap doc §7.1). |
| `refreshStartupGate()` | — | Re-fetches `/api/app/startup`, updates `startupStatus`, internal-user state, directory, language observation. Does not touch login state. |
| `sendEmailCode(email, {loginNotice})` | email, loginNotice (default `"1"`) | Sets loading; calls repo `sendEmailCode`; propagates `AuthLoginConflictException`; updates loading state; records operation progress/analytics. |
| `loginWithEmail(email, code, {invitation})` | email, code, optional invitation code | Marks identity-changing for language coordinator; calls repo `loginWithEmail`; on success `_acceptUser(user, source: "login")`; reports Facebook completed-registration event if applicable (`_reportFacebookCompletedRegistration`); returns outcome. |
| `loginWithOAuth(token, provider, {countryCode, loginNotice})` | identity token, `OAuthProvider`, country, notice | Same as email login via repo `loginWithOAuth`; conflict (2031) surfaces as `AuthLoginConflictException`; on success `_acceptUser(..., "login")`. |
| `refreshCurrentUser({preserveAvatar?})` | — | Uses cached session → `GET /api/user/detail`; preserves current avatar if response avatar is empty; updates state/wallet. |
| `completeProfileSetup(...)` | profile fields | Calls repo `completeProfileSetup` (updateProfile with `completeProfileSetup` + refetch detail/merge) → `_acceptUser`. |
| `updateCurrentUserProfile(...)` | profile fields | repo update + refetch/merge; updates state; returns updated user. |
| `updateCurrentUserLanguage(language)` | language code | repo updateProfile(language) + refetch/merge; triggers language coordinator account refresh; throws if response language differs (`AuthRepositoryImpl` validates). |
| `updateMemoryReelFreeEntitlements(...)`, `updateInspirationFreeEntitlements(...)` | entitlement counters | Patches `AuthUser.freeEntitlements` in state after feature consumes/gains free actions. |
| `applyPushPreferences(prefs)`, `applyDailyCheckin(state/new values)` | nested state fragments | Patches `AuthUser` snapshots in state after notification setting / check-in claim. |
| `deleteAccount()` | — | Calls repo delete (validates deleted=true, clears session), `_transitionToLoggedOut()`. |
| `logout()` | — | Notifies push installation lifecycle (unbind), calls repo logout (server logout + clear local session even on failure), `_transitionToLoggedOut()`. |
| `observeOperation(progress)` | progress | Updates `AuthOperationProgress`/analytics stages (`send_code`, `login`, etc.) and logs stage durations. |
| `activeSessionGeneration` / `_canContinueStartup` | — | Generation counters/flags used to cancel superseded async startup/login work when identity changes. |

`_acceptUser(user, {source, isCurrent, isNew, languageSource, reconcileLanguage, refreshWalletFromUserDetail, observation})` does the post-login normalisation `[code]` (branch details partly `[inferred]`):
- aborts if a newer auth operation superseded this one (`isCurrent`);
- clears stale local state when switching accounts (e.g. previous cached session);
- notifies language coordinator (`identityChanging`, `acceptAccount(LocalePreference.fromAccountLanguage(user.language))` → downloads/activates account language if needed), `finishStartup`;
- sets observability identity (`DreamieObservabilityControl.setIdentity`);
- seeds/refreshes `walletNotifierProvider` from `AuthUser` (`seedFromUserDetail` / `refreshFromUserDetail`);
- sets `AuthState(user: user, startupStatus: ..., isLoading: false, accountUnavailable: false)`.

`_transitionToLoggedOut()` `[code]`: notifies language coordinator identity change; resets `AuthState` to logged-out defaults (startup status preserved); clears observability identity; user-scoped provider cleanup runs in the root widget listener.

### Operation progress & analytics

- `AuthOperationProgress` tracks named stages and stage durations (`stageDurations`); `ObserveOperation` in the notifier emits `authOperationStart` / `authOperationResult` events. `[code]`
- `AuthLoginOutcomes` / `AuthLoginOutcomeReporter` classify login results (success, cancelled, conflict, failure) for analytics and UI. `[code]`
- `auth_login_conflict.dart` defines `AuthLoginMethod` (`email`, `google`, `apple`, `unknown`) and `AuthLoginConflictException` fields (`message`, `code=2031`, `email`, `lastLoginMethod`, `loginNotice`, requested email/provider). `[code]`

---

## 4. Repository & datasource behaviour

### `AuthRepositoryImpl` (`features/auth/data/auth_repository_impl.dart`) `[code]`

| Method | Sequence |
|---|---|
| `loginWithOAuth(token, provider, {countryCode, loginNotice})` | `remote.loginWithOAuth(...)` → `_completePassportLogin(result)` |
| `loginWithEmail(email, code, {invitation})` | `remote.loginWithEmail(...)` → `_completePassportLogin(result)` |
| `_completePassportLogin(PassportAuthResult r)` | 1) set active static session = `r.session`; 2) `GET /api/user/detail?countryCode=<storefront>`; 3) log `"User detail fetched uid=<id> profileSetupRequired=<bool>. Saving session."`; 4) `AuthLocalDataSource.saveSession(r.session)` (MMKV `auth.session` + static field); 5) return `AuthLoginResult(user: user, isNewUser: r.isNewUser)`; on failure resets static session. |
| `sendEmailCode(email, loginNotice)` | `remote.sendEmailCode(email, loginNotice)` |
| `fetchStartupStatus()` | `remote.fetchStartup()` |
| `restoreCachedSession()` | `local.restoreSession()` → `String?` |
| `refreshCurrentUser()` | `local.restoreSession()` → must be non-null else `StateError("Cannot refresh user detail without a cached session.")`; `remote.fetchUserDetail()`. |
| `updateCurrentUserProfile/completeProfileSetup/updateCurrentUserLanguage` | require cached session (`StateError("Cannot ... without a cached session.")`), call `remote.updateProfile(...)`, then `remote.fetchUserDetail()`, then `_mergeUpdatedProfileFields(local, server, preserveAvatar: ...)`. Language update validates server-returned `language == requested` else error. |
| `logout()` | `remote.logout()`; `local.clearSession()` in success and catch (rethrow). |
| `deleteAccount()` | require cached session; `remote.deleteAccount()` (must return `deleted=true`), `local.clearSession()`. |
| `clearCachedSession()` | `local.clearSession()`. |

### `HttpAuthRemoteDataSource` (`features/auth/data/auth_remote_datasource.dart`) `[code]`

- `_payloadFrom(Map?)`: returns `body['data']` if it is a Map; else body itself if Map; else `FormatException`.
- `fetchUserDetail()`: `GET /api/user/detail` query `{countryCode: <storefront country code or "">}`; parse `AuthUser.fromJson`.
- `_storefrontCountryCodeForUserDetail()`: `readStorefrontCountryCodeOrEmpty()` from `core/platform/storefront_country_policy.dart` (platform billing/storefront country; empty when unavailable). `[inferred]` source of value: device/store storefront country.
- `loginWithOAuth(code, OAuthProvider, countryCode, loginNotice)`: body (form-urlencoded) `{code, oauthType: "google"|"apple", redirect_uri: "", loginNotice, country: countryCode?}` filtered by `_passportFormFields(map, allowEmpty: {country})`; POST `/session/submit/oauthlogin`; parse `PassportAuthResult`; on business error `2031` throw `AuthLoginConflictException` via `_authLoginConflictFrom`. Any other non-zero error → normal business `NetworkException`.
- `sendEmailCode(email, loginNotice)`: body form `{email: email.trim(), division: "1", loginNotice, validate: <caller/validate flag>}`, POST `/session/submit/sendemailcode`; map `2031` conflict.
- `fetchStartup()`: `GET /api/app/startup`; parse `_StartupStatus`.
- `loginWithEmail(email, code, invitation)`: body form `{email: email.trim(), code, invitation?}`, POST `/session/submit/emaillogin`; parse result (conflict mapping not attached to this call in code; server normally returns session or generic error).
- `updateProfile({name?, gender?, age?, introduction?, avatarUrl?, language?, invitationCode?, completeProfileSetup})`: body contains only fields provided (plus `completeProfileSetup` if set); POST `/api/user/profile/update`; parse `AuthUser`.
- `deleteAccount()`: POST `/api/user/account/delete` body `{"confirm": true}`; result `deleted` bool; expects true.
- `logout()`: POST `/session/submit/logout` (form-encoded, common params only).

### `AuthLocalDataSource` (`features/auth/data/auth_local_datasource.dart`) `[code]`

| Method | Behaviour |
|---|---|
| `saveSession(session)` | Throws `ArgumentError("Session must not be empty.")` for empty. Sets in-memory static active session (Blutter field-table offset `0x10e4`) and `AppCache.setString(AppCacheKey.authSession /* "auth.session" */, session)`. |
| `restoreSession()` | Reads `AppCache.getString("auth.session")`, trims; if non-empty sets static active-session field and returns it; else null. |
| `clearSession()` | `AppCache.remove("auth.session")`, sets static active-session to null. |

---

## 5. API contract (auth-relevant endpoints)

All `/session/*` are `application/x-www-form-urlencoded`; `/api/*` calls are JSON/cookie-auth (common params omitted below; they are always merged). Full envelope rules in `../20-backend/api-overview.md`.

### 5.1 `POST https://passport.whispy.ai/session/submit/sendemailcode`

Form fields `[code]`:

| Field | Type | Notes |
|---|---|---|
| `email` | string | trimmed |
| `division` | string | literal `"1"` |
| `loginNotice` | string? | notifier sends `"1"` |
| `validate` | dynamic | supplied by caller (`_passportFormFields` only requires non-null unless listed allowEmpty; client passes a value here) |

Success `data`: generic object (not read by client). Conflict `errNo=2031` → `{loginNotice, email, lastLoginMethod}`. `[inferred]` server semantics: sends OTP email; conflict if account exists with other provider.

### 5.2 `POST https://passport.whispy.ai/session/submit/emaillogin`

Form: `email` (trimmed), `code`, `invitation?`. Response `data`: `{ "session": "<opaque token>", "isNewUser": true|false }`. Client validates both types strictly. `[code]`

### 5.3 `POST https://passport.whispy.ai/session/submit/oauthlogin`

Form: `code` (Google/Apple ID token), `oauthType` (`google`|`apple`), `redirect_uri` (`""`), `loginNotice` (`"1"`), `country?` (empty/null omitted). Response `data` as 5.2. `2031` conflict payload: `{ "loginNotice": "...", "email": "...", "lastLoginMethod": "email"|"google"|"apple" }`. `[code]`

### 5.4 `POST https://passport.whispy.ai/session/submit/logout`

Form: common params only. Response envelope ignored (any result proceeds with local clear). `[code]`

### 5.5 `GET /api/user/detail`

Query: `countryCode` (may be empty). Headers: session cookie. Response `data` = `AuthUser` (see `../20-backend/data-models.md`). Without valid session: observed `{"errNo":4001,"errMsg":"unauthorized","data":{}}`. `[code]` `[probed]`

### 5.6 `POST /api/user/profile/update`

JSON body: `name`, `gender`, `age`, `introduction`, `avatarUrl`, `language`, `invitationCode`, `completeProfileSetup` (fields only included when provided; common params merged). Response `data` = updated `AuthUser`. `[code]`

### 5.7 `POST /api/user/account/delete`

JSON body `{ "confirm": true }`; response `data.deleted == true` required. `[code]`

---

## 6. Edge cases and client-side rules

- **Email normalisation:** only `trim()` on client; server should trim/lowercase. `[code]`
- **Session invalid on startup:** only business code `4001` triggers `_isPassportSessionInvalid` → clears cached session, finishes startup, logs out. Other errors during `refreshCurrentUser` leave state handling to error paths (user may remain logged out without clearing? See `_runStartup` flow). `[code]`/`[inferred]`
- **Cancellation:** OAuth cancellation returns `null` token → login flow treats as cancelled (no API call, no error toast). `[code]`
- **Login conflict:** server returns 2031 with last provider; client throws `AuthLoginConflictException` (code "2031") and UI shows dialog; no session is created. `[code]`
- **Logout failure:** local session is cleared regardless; user ends logged out. `[code]`
- **Account deletion:** if server returns `deleted=false` or non-bool, client throws `StateError("Account delete did not return deleted=true.")` and does **not** clear session. `[code]`
- **Profile update merge:** after `POST /api/user/profile/update` the repository refetches `/api/user/detail` and merges; commands that update partial profile must not wipe server fields. Preserve-avatar logic keeps the previous avatar URL if server returns an empty avatar during refresh. `[code]`
- **Language update consistency:** repository refuses if response user's `language` differs from requested value. `[code]`
- **Push unbind before logout:** `AuthNotifier.logout()` calls `pushInstallationLifecycleProvider` (coordinator) to unbind the installation before/around logout; failures are logged (`push_installation_unbind_failed`) and do not block logout. `[code]`
- **Profile setup required:** `profileSetupGate` checks `AuthUser.profileSetupRequired`; after completing profile setup the gate disappears once state is refreshed. `[code]`
- **New user flag:** `isNewUser` is in login result; used by analytics/new-user flows (`_reportFacebookCompletedRegistration`, login outcomes) — not persisted in AuthUser. `[code]`
- **Free entitlements & wallet updates:** auth notifier updates nested `AuthUser` snapshots (`walletNotifierProvider`, free entitlements) so screens stay in sync without refetching user detail. `[code]`

---

## 7. Rebuild pseudocode (client)

```dart
Future<void> loginWithEmail(String email, String code, {String? invitation}) async {
  final prev = state;
  state = state.copyWith(isLoading: true);
  try {
    final result = await repository.loginWithEmail(email, code, invitation: invitation);
    // repository already: POST /session/submit/emaillogin (form)
    // -> staticSession = data.session
    // -> GET /api/user/detail?countryCode=...
    // -> AppCache['auth.session'] = data.session
    await _acceptUser(result.user, source: 'login', isNew: result.isNewUser);
  } on AuthLoginConflictException catch (e) {
    state = prev.copyWith(isLoading: false);
    rethrow; // UI shows conflict dialog using e.lastLoginMethod / e.email
  } catch (e) {
    state = prev.copyWith(isLoading: false);
    rethrow;
  }
}
```

**Server side equivalent:** OTP issuance/verification, OAuth ID-token verification, provider-conflict detection (`2031`), session row creation, `GET /api/user/detail` composition, profile update/refetch semantics, logout revocation, account deletion with `deleted=true`.
