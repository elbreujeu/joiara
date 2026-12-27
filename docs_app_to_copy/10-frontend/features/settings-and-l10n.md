# Feature Deep-Dive — Settings, Feedback & Localisation Runtime

Scope: `features/settings`, `core/l10n`, `bootstrap/l10n`, `l10n`, legal/external links.

Sources: `features/settings/**`, `core/l10n/**`, `bootstrap/l10n/**`, `core/platform/app_legal_links.dart`, `bootstrap/app_bootstrap.dart`. `[code]` unless tagged otherwise.

---

## 1. Settings screens & actions

| Route / page | File | Contents |
|---|---|---|
| `/my/settings` — App settings | `app_settings_page.dart` | Header `Settings`; rows: Language Settings, Account, Notifications, About Us, Official Socials (Discord icon), App Version, Log Out. Language row opens a bottom sheet (`_LanguageSettingsSheet`) listing English / 繁體中文 etc. with selected/unselected icons, confirm → `localeControllerProvider`/language coordinator `selectLanguage` (stages `observation`, `saveAccount`, `resource_prepare`, `account_save`, `preference_persist`), error `"Language could not be saved. Please try again."`; analytics `settings_view`, `settings_language_select_selected/unselected`, `settings_media_click`. Log out asks confirmation → `authNotifier.logout()` → routes to `/login`. `initState` records settings view. |
| `/my/settings/account` — Account settings | `account_settings_page.dart` | Profile editing (name, gender, age, introduction, avatar via `ProfileAvatarUploadCoordinator`), profile form validation, save via `AuthNotifier.updateCurrentUserProfile`, delete account (confirm; `AuthNotifier.deleteAccount`), logout, account info. `[code]`/`[inferred]` |
| `/my/settings/notifications` — Notification settings | `notification_settings_page.dart` (feature notification) | Toggles for push preference categories (`productUpdate`, `eventPromotion`, `announcements`) via `POST /api/notification/preference/update`; requests system push permission via push runtime where needed; coordinator maps outcomes. |
| `/my/settings/about` — About | `about_settings_page.dart` | App version, EULA (`https://www.whispy.ai/EULA`), terms (`https://whispy.ai/terms`), privacy (`https://whispy.ai/privacy`), official socials (default Discord `https://discord.gg/vYb3d2x3wZ`), legal/account info. `[code]`/`[inferred]` |
| `/my/settings/feedback` — Feedback | `settings_feedback_page.dart` | Description input, screenshot attachments (pick + compress/validate + upload), submit; see §3. |
| Survey / notification pages | see `engagement.md` | — |

Legal/external links:
- `core/platform/app_legal_links.dart`: `kAppEulaUri = https://www.whispy.ai/EULA`. `[code]`
- Login page terms/privacy: `https://whispy.ai/terms`, `https://whispy.ai/privacy`. `[code]`
- `settings_external_links.dart`: `settingsDefaultOfficialSocialsUri = https://discord.gg/vYb3d2x3wZ` (may be overridden by server config via settings links model, `[unknown]`). `[code]`
- Opening links uses `url_launcher`; failure message `"Link could not be opened. Please try again."`. `[code]`

Settings state/providers: `settings_providers.dart` wires `settingsFileStoreProvider`, locale controller, external links; `settings_feedback_providers.dart` wires feedback notifier; analytics catalog `settings_analytics_catalog.dart/events.dart`.

---

## 2. Locale preference & language selection

### 2.1 `LocalePreference` model (`features/settings/domain/locale_preference.dart`)

- Immutable value object wrapping a code string (`LocalePreference._value(code)`); storage value normalises `zh-Hant` ↔ `zh_Hant` (`storageValue` outputs `zh-Hant`; `fromStorageValue` accepts `zh_Hant` and converts `_`→`-`).
- `fromAccountLanguage(String?)`: maps account language to a preference; recognises `en`, `en-*`, `english`, `zh`, `zh-*`, `中文`, `chinese` etc.; normalises separators `_`/`-`; unknown/empty → fallback/system/auto. `[code]` (full mapping table not fully traced)
- `toLocale()` converts to Flutter `Locale` (splits on `-`, e.g. `zh-Hant` → language `zh`, script/country `Hant`). `[code]`
- `LocalePreferenceResolver.resolveInitialLocalePreference`: if no stored preference, derives from device locales; `_isTraditionalChinese` maps device locales with `zh` + script/region (`Hant`, `TW`, `HK`, `MO`) to `zh-Hant`, other `zh` to simplified, else locale code; falls back to English/bundled locale. `[code]`
- Persistence: `readLocalePreference` / `writeLocalePreference` use `JsonFileStore` logical key `"settings"` (file `settings`), under field `localePreference`. `[code]`

### 2.2 Runtime language pipeline (`core/l10n`, `bootstrap/l10n`)

**Bundled vs runtime UI strings**
- Generated `l10n/app_localizations_*.dart` cover 20 locales (`en`, `zh-Hant`, `de`, `fr`, `it`, `es`, `pt`, `nl`, `cs`, `ru`, `fi`, `pl`, `hu`, `ro`, `nb`, `da`, `sv`, `tr`, `ja`, `ko`). `RuntimeLocalizationsDelegate` + `app_l10n.bundledLocaleFor` select bundled fallback. `[code]`
- Runtime message bundles (`RuntimeMessage`, `RuntimeArbBundle`) are loaded from `LanguageRuntime`, tracked by `languageRuntimeRevisionProvider`; `C2App` rebuilds MaterialApp on revision changes and supplies `runtimeLocalizationsDelegates` / `RuntimeLocalizationsDelegate.supportedLocales`. `[code]`

**Language directory & packs**
- Startup response `/api/app/startup` provides `supportedLanguages` and `languageResources` (`locale`, `nativeName`, `displayOrder`, `matchTags`, `bundle{url, sha256}`). `LanguageResourceDirectory.parse` validates entries: locale/nativeName/displayOrder/matchTags/bundle url https + sha256 64 lowercase hex; invalid entries dropped and directory flagged `hasRejectedEntries`. `[code]`
- Files/logical stores:
  - `dreamie_language_initialization.json` (`LanguageInitializationRecord`: `initializationCompleted`, `preferredLocale`, `preferenceSource`, `pendingAutoLocale`, `pendingSystemTag`, `autoIntentState`),
  - `dreamie_language_directory.json` (`LanguageResourceDirectoryStore`),
  - `/language_packs` directory (`LanguagePackStore` / `LanguageResourceDirectoryStore`).
  `[code]`
- `LanguagePackRepository.prepare(resource)`: cache read → (if missing/stale) download via `DioLanguagePackDownloader` → validate hash (`^[0-9a-f]{64}$` expected, SHA-256 match) → persist. Failure kinds: `cache_read`, `network_timeout`, `network_error`, `storage_error`, `validation_failed`, `unknown`; sources `cache` / `download` / `unavailable` / `superseded`. `[code]`
- `LanguageCoordinator` orchestrates: `updateDirectory(status, source)` (cold start / startup match / foreground refresh), `finishStartup()` (reasons `bundled`, `cache`, `startup_wait_timeout`, `catalog_unavailable`, `resource_unavailable`, `startup_match`), `acceptAccount(accountLanguage)` (`account_refresh`), `selectLanguage(...)` stages `observation`, `saveAccount`, `resource_prepare`, `account_save`, `preference_persist`; guards against concurrent/superseded selections (`"A language selection is already in progress or disposed."`, `"Language is not currently published."`, `"Language selection was superseded by an identity change."`, `"Language was withdrawn before saving."`, `"Account language response differs from the selected language."`); `identityChanging()` cancels in-flight selections. `[code]`
- Selecting a language for a logged-in user calls `AuthNotifier.updateCurrentUserLanguage(code)` which posts `language` to `/api/user/profile/update` and validates the returned user language; locale preference is persisted locally; the runtime switches to downloaded pack or bundled locale.
- **Behaviour when runtime degraded:** `LanguageRuntimeComposition.report` logs `"Language runtime degraded."`; app continues with bundled English/locale strings.

---

## 3. Feedback (`features/settings/application/settings_feedback_*`, `data/settings_feedback_*`)

### 3.1 State & notifier

- `SettingsFeedbackState`: `description` (string), `isPicking` (bool), `isSubmitting` (bool), `screenshots` (list of `SettingsFeedbackScreenshot` with `generation`/id, status enum `SettingsFeedbackScreenshotStatus`: `uploading`, `uploaded`, `failed`, plus local file/url metadata).
- `SettingsFeedbackNotifier`: `build()`, `pickScreenshots()` (image picker → local processor/compressor `LocalSettingsFeedbackImageProcessor` → validate with `SettingsFeedbackImagePolicy` → filename `feedback-screenshot.jpg/png`; uploads each screenshot immediately via `POST /api/upload/image` (multipart `file`) → updates status uploaded/failed; may be retried/removed by UI), `_performSubmit()` (requires description? validates; uploads any not-yet-uploaded screenshots or requires uploaded URLs; calls `POST /api/feedback/submit {description, screenshotUrls}`; success returns feedbackId; errors mapped).
- Server error mapping in `SettingsFeedbackRepositoryImpl.submitFeedback`: codes `4000` invalid request, `4001` auth expired, `5000` server error (mapped to failure types; exact user messages in l10n).
- UI (`settings_feedback_page.dart`): description field, screenshot thumbnails with loading/error/retry/delete states (`settings_feedback_screenshot[_loading|_error|_retry|_delete]` analytics), submit button with loading; on success toast/close.

### 3.2 API contract

| Endpoint | Request | Response `data` |
|---|---|---|
| `POST /api/upload/image` | multipart file part `file` (also common params as fields) | `{imageUrl: string}` (required trimmed non-empty via `_requiredString`) |
| `POST /api/feedback/submit` | JSON `{description: string, screenshotUrls: string[]}` | `{feedbackId: string}` (parsed via `_requiredString` with `^\d+$` decimal check allowed; numeric-string id) |

---

## 4. Rebuild notes

1. Serve `/api/app/startup` language resources with valid https bundle URLs + SHA-256; host immutable bundles under `https://cdn.whispy.ai/whispy/i18n/<locale>/<sha256>.json` (checksum must equal content hash).
2. Generate runtime bundle schema accepted by `RuntimeMessage`/`RuntimeArbBundle` (exact JSON schema to be pinned in a later l10n deep-dive; required behaviour observable by running client against a test bundle).
3. Support 20 locales; default `en`; exact mapping for `zh-Hant` vs simplified Chinese; account language update through `/api/user/profile/update`.
4. Feedback: accept `file` multipart upload and return `imageUrl`; submit stores description + URLs and returns a numeric-string `feedbackId` under `data.feedbackId`; use business codes `4000/4001/5000`.
5. Settings links: legal pages at `whispy.ai/terms`, `whispy.ai/privacy`, `www.whispy.ai/EULA`; official social default Discord; keep external URL launching HTTPS-only.
