# Feature Deep-Dive — Characters, Creation & Profile (ME)

Scope: `features/create_bot` (character creation/editing), `features/character_profile` (public/owned character profile), `features/profile` (ME page, my/favorited characters, daily check-in/tasks, avatar upload, profile validation).

Sources: `features/create_bot/**`, `features/character_profile/**`, `features/profile/**`, `features/home/**`, `core/media/**`. `[code]` unless tagged otherwise.

---

## 1. Character creation & editing (`create_bot`)

### 1.1 Routes

- `/create` — create mode (`CreateBotMode.create`, enum index 0).
- `/create/characters/:characterId/edit` — edit mode (`CreateBotMode.edit`, index 1), only for owned characters (`CharacterDetail.isEditable` rejects status `deleted`, `offline`, `down`).
- Created character entry can open `/my/bots/:characterId` (owned profile) or `/home/bots/:characterId`; `CreatedCharacterResult` carries `characterId`, `status`, `visibility` (client special-cases `visibility == "private"` to add a local chat entry).

### 1.2 Form model — `CreateBotFormPayload.toJson` (`create_bot_models.dart`) `[code]`

| JSON key | Notes |
|---|---|
| `characterId` | included for update/draft when editing (`characterId` omitted for create) |
| `name` | required, ≤ 20 characters; disallowed characters `@#￥%&<>/';:~。"` (client `_blacklistedNameCharacters`) |
| `gender` | required; wire values `male`, `female`, `non_binary` (UI may show more labels; `other` exists in profile display parser) |
| `age` | string, digits only, ≤ 5 chars, must parse as integer ≥ 18 |
| `height` | string, digits only, ≤ 5 chars (optional? validation only digit/length; empty allowed unless required) |
| `identity` (occupation) | required; length between identityMinLength / identityMaxLength (values from state/config; client messages `Enter an occupation`, `Identity must be at least N characters`, `Identity must be N characters or fewer`) |
| `customIdentity` | string, used when identity is custom |
| `tags` | array of strings; require 1..10 tags, no duplicates, each ≤ 30 chars |
| `profile` | required, ≤ 2000 characters |
| `openingMessage` | required, ≤ 500 characters |
| `background` | optional? ≤ 3000 characters (empty allowed) |
| `visibility` | `public` \| `private` (default from state; `public` index 0, `private` index 1) |
| `language` | default `"en"` (`toFormPayload` defaults to `en`) |
| `imageUrl` | uploaded avatar URL (required to publish/upload) |

Client error-state fields (`CreateBotState`) `[code]`: `name/gender/age/height/identity/profile/openingMessage/background/tags/avatar` errors; `rejectedTextFields`; `showValidationErrors`; `copyrightConfirmed` (must be checked to publish, message `Confirm copyright ownership`); `hasUserEditedForm`; `draftLoadFailed`; `selectedAvatarPath`; `createdChatEntry`; `updatedCharacterId`; flags `isInitializing`, `isConfigLoading`, `isDraftLoading`, `isSavingDraft`, `isUploadingImage`, `isPublishing`, `isSavingEdit`, `isClearingDraft`; `mode`, `editingCharacterId`, `errorMessage`, `fatalErrorMessage`.

Local prefs: copyright confirmation persisted via `AppCacheKey.createBotCopyrightConfirmed` (`createBot.copyrightConfirmed`). `[code]`

### 1.3 Notifier flows (`CreateBotNotifier`)

| Method | Behaviour |
|---|---|
| `initializeCreate()` | Loads remote config tags (`GET /api/common/v1/config` via create-bot datasource) and existing draft (`GET /api/character/draft/get`); loads local copyright confirmation; hydrates form; `draftLoadFailed=true` if draft fetch fails but creation remains possible ("Draft could not be loaded. You can still create a character."). |
| `initializeEdit(characterId)` | `GET /api/character/detail` via create-bot datasource (`fetchCharacterDetail` reads ownership/status/deleteTime/canStartConversation/unavailableReason); rejects if not editable/owned ("This character cannot be edited from the current account.", "Character details could not be loaded."); hydrates form. |
| `updateName/Age/Height/Identity/SelectGender/UpdateTags/UpdateProfile/UpdateOpeningMessage/UpdateBackground/UpdateVisibility/UpdateCopyrightConfirmed` | State updates with `markUserEditedForm`. |
| `pickAvatar()` | Pick/crop image, validate size/format, upload via `POST /api/character/uploadimg` (multipart `fileName`); handle moderation `as`: `pass`/`pending` accepted, `reject` → "Image did not pass review. Please choose another image.", other errors → "Image upload failed. Please try again."; on success sets `imageUrl` (and clears avatar error). |
| `saveDraft()` | Requires non-empty form; `POST /api/character/draft/save` with `CreateBotFormPayload.toJson()`; failure "Draft could not be saved. Please try again."; updates draft state. Auto-save may be triggered by page lifecycle `[inferred]`. |
| `clearDraft()` | `POST /api/character/draft/clear`; failure "Draft could not be cleared. Please try again." |
| `publish()` | Validate all fields + copyright; `POST /api/character/create` with payload; on success stores `createdChatEntry` (and optionally clears draft server-side); on text-audit rejection (see `4101017`) maps rejected fields into `rejectedTextFields` with message "Some content did not pass review. Please revise it and try again."; other failure "Character could not be created. Please try again." |
| `saveEdit()` | Validate; `POST /api/character/update` with payload (includes `characterId`); stores `updatedCharacterId`; failure "Character could not be updated. Please try again." |
| `retryCreateInitialization()` | Re-runs create initialization after config/draft failure. |
| `clearCreatedChatEntry()` | Clears transient create result after navigation. |

- **Text audit rejection `4101017`**: response `data` contains rejected fields (list/array or map with `field`/`ta` keys) mapped to `CharacterTextField` wire values: `name`, `identity`, `tags`, `profile`, `openingMessage`, `background` (Dart enum `characterName` serialises to `name`). `[code]` `CharacterTextRejectedException.fromWire`.
- `CharacterImageStatus` wire values: `pass` (0), `pending` (1), `reject` (2), `error` (3), `unknown` (4). `[code]`
- `CharacterVisibility`: `public`, `private`. `[code]`

### 1.4 API contract (`create_bot_remote_datasource.dart`)

| Endpoint | Request | Response `data` / errors |
|---|---|---|
| `GET /api/character/detail?characterId=` | query `characterId` | Used by create-bot with parser reading `characterId`, `owner`, `status`, `deleteTime`, `canStartConversation`, `unavailableReason`. Full detail shape in §2.2. |
| `POST /api/character/create` | JSON `CreateBotFormPayload.toJson()` | `characterId`, `status`, `visibility`. `4101017` → `data` rejected fields. |
| `POST /api/character/update` | JSON `CreateBotFormPayload.toJson()` + `characterId` | `characterId`, `status`, `visibility`, `updateTime` (int). `4101017` possible. |
| `POST /api/character/draft/save` | JSON payload | `draftId`, `updateTime` (int). |
| `GET /api/character/draft/get` | common params only | `hasDraft` (bool), `draft` object `{draftId, updateTime, ...form fields}`; parser `_formFrom` recognises `name, gender, age, height, identity, customIdentity, tags, profile, openingMessage, background, visibility, language, imageUrl` with defaults (visibility default/private handling, language default `en`). |
| `POST /api/character/draft/clear` | common params | `cleared` (bool). |
| `POST /api/character/uploadimg` | multipart file part `fileName`, form field `fileName` | `imageUrl`, `as` (`pass\|pending\|reject\|error\|unknown`). |

**Rebuild notes:** enforce all validation limits server-side; return field-level audit rejections using the same wire field names; make draft save idempotent per user; `update` must verify ownership; default `language = "en"`.

---

## 2. Character profile (`character_profile`)

### 2.1 State & notifier (`CharacterProfileNotifier` / `CharacterProfileState`)

State fields `[code]`: `characterId`, `detail` (`CharacterProfileDetail?`), `isLoading`, `isRefreshing`, `isFavoriteSubmitting`, `isReportSubmitting`, `selectedReportReason`, `reportContentDraft`, `hasEditedDuringSession`, `errorMessage`, `operationMessage`.

Methods `[code]`:
- `build(characterId)` / `load()`: loads `GET /api/character/detail`; error `"Character details could not be loaded."` (code `character-profile-load-failed`).
- `refresh()`: re-fetch; error `"Character details could not be refreshed."` (`character-profile-refresh-failed`).
- `toggleFavorite()`: optimistic or guarded call to favorite/unfavorite; updates `detail.favorited`; failure `"Favorite status could not be updated."` (`character-profile-favorite-failed`).
- `submitReport()`: requires selected reason (+ content); `POST /api/character/report`; sets `CharacterProfileReported` pop result on success; failure `"Report could not be submitted."` (`character-profile-report-failed`).
- `handleEditReturn(updatedCharacterId?)`: when returning from edit screen, marks `hasEditedDuringSession` and refreshes/updates detail.
- `resultForBack()`: returns `CharacterProfilePopResult` (`CharacterProfileEdited(characterId)` or `CharacterProfileReported(characterId)`) so previous screens (home/search/profile lists) can update.

### 2.2 API contract — `GET /api/character/detail`

Query: `characterId`. Response `data` (strict parser `_detailFrom`):

| Field | Type / wire values | Notes |
|---|---|---|
| `characterId` | id | |
| `name`, `avatar`, `cover`, `originalImage`, `tags[]`, `profile` | string / string[] | |
| `gender` | string | parser recognises `male`, `female`, `non_binary`, `other` (empty allowed) |
| `age`, `height` | string | |
| `identity` | string | default/built-in identity display |
| `customIdentity` | string | custom identity text |
| `heat` | int | popularity |
| `favorited` | bool | relative to current user |
| `owner` | bool | whether current user owns this character (or owner flag/id `[unknown]` type; parser stores value) |
| `status` | string | e.g. `active`/`deleted`/`offline`/`down`; `CharacterProfileDetail.isDeleted` checks `"deleted"` |
| `deleteTime` | int? | deletion timestamp |
| `canStartConversation` | bool | whether chat can start |
| `unavailableReason` | string? | reason if chat unavailable |

Favorite endpoints: `POST /api/character/favorite` / `unfavorite` body `{characterId}` → `data.favorited`.
Report endpoint: `POST /api/character/report` body `{characterId, reason, content}` → `data.reported`.
`CharacterReportReason` wire values `[code]`: `sexual`, `violence`, `political`, `copyright`, `minor`, `other`.

### 2.3 UI

- `character_profile_page.dart`: portrait/cover header, name, tags, identity/age/gender, profile text, heat/favourite; favourite toggle; report sheet with reason list + free-text content; start chat button gated by `canStartConversation`/`unavailableReason`; for owned character edit/delete actions; custom back swipe page (`_ProfileRouteBackGestureDetector` via router) returning pop result. `[code]`/`[inferred]`
- `character_profile_preview.dart` supports preview cards from list screens. `[code]`

---

## 3. Profile / ME (`profile`)

### 3.1 My & favorited characters lists

State (`ProfileCharacterListsState`, `ProfileCharacterListSlice`) `[code]`:
- `activeTab` (`ProfileCharacterTab`: my | favorited), `myCharacters`, `favorited` slices each with `items`, `cursor`, `hasMore`, `hasLoadedInitial`, `isInitialLoading`, `isLoadingMore`, `isEmpty`, `initialError`, `loadMoreError`; plus `isDeleting`, `deletingCharacterId`, `deleteError`.

Notifier (`ProfileCharacterListsNotifier`) methods `[code]`:
- `loadInitial(tab, {preserveExisting})`: loads `GET /api/character/my-list` or `GET /api/character/favorite/list` with `cursor?`, `pageSize?`.
- `loadMore(tab)`: append next page.
- `refreshStale()` / `markStale()`: refresh when returning from profile edits/favorites.
- `setFavorite(characterId, favorited)`: updates local lists after favorite changes elsewhere.
- `deleteCharacter(characterId)`: `POST /api/character/delete` `{characterId}` → `deleted`; removes item from lists; failure sets `deleteError`.
- `handleEditReturn(updatedCharacterId?)`: refresh after returning from edit.
- `selectTab(tab)`.

Response page shape `[code]`: `data: {list: [...], total: int, cursor: string, hasMore: bool}`. Item fields: `characterId`, `originalImage` (and alias image?), `name`, `actions[]` (wire `edit`, `delete`), `moreActions[]`, `tags[]`, `profile`, `heat`. `ProfileCharacter` domain toString: `characterId, image, originalImage, name, messageCount, actions, tags, profile, heat`. `ProfileCharacterAction` wire: `edit`, `delete`.

### 3.2 Daily check-in & daily tasks

- `GET /api/user/config` (`fetchUserConfig`) → `DailyCheckinUserConfig` parsing `dailyCheckin` boolean-ish or map; enabled aliases (`enabled`, `enable`, `isEnabled`, `show`, `visible`, `isShow`, `showDailyCheckin`, `showDailyCheckIn`, `dailyCheckinEnabled`, `dailyCheckinEnable`, `dailyCheckinShow`, `isShowDailyCheckin`, `isShowDailyCheckIn`) default false. Used to decide whether to show check-in entry. `[code]`
- `POST /api/user/daily-checkin/claim` → `data`: `success`, `dailyCheckin` (updated `DailyCheckinState`), `gems`, `redGems`, `blueGems`. Client updates auth user wallet and `dailyCheckin` snapshot (`AuthNotifier.applyDailyCheckin` / `walletNotifier` source `dailyCheckinClaim`). `[code]`
- `POST /api/user/daily-task/claim` body `{taskId}` → `data`: `taskId`, `status`, `granted` (bool?), `rewardSapphire`, `blueExpireDays`. Updates daily task state in `AuthUser.dailyTask`. `[code]`
- Daily task item fields/enums and check-in state/reward fields are in `../20-backend/data-models.md` §3.7–3.8.

### 3.3 Avatar upload & profile form validation

- `ProfileAvatarUploadCoordinator.pickCropAndUpload()`: picks image, crops, validates (`ProfileAvatarImagePolicy`), uploads `POST /api/userprofile/uploadimg` (multipart `fileName`), processes moderation `as`; outcome statuses/failures include `avatar_image_invalid`, `avatar_image_upload_rejected`, `avatar_image_processing_failure`; logs diagnostics with `stage`, `format`, `width`, `height`, `bytes`. Returns new URL (or failure) to profile editor. `[code]`
- `ProfileFormValidator` `[code]`:
  - Name: allowed pattern `^[\p{L}\p{N} '-]+$` (letters, numbers, spaces, apostrophe, hyphen), no emoji; errors enum `ProfileNameValidationError`: `required`, `invalidCharacters`, `tooLong`, `padded` (and perhaps others from objs).
  - Bio: emoji pattern `[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]`; errors `ProfileBioValidationError`: `tooLong` (and others).
  - Exact max lengths for name/bio are UI/state constants (`[unknown]` values; check `profile_form_validator.dart` constants if needed in Batch 3 follow-up).
- Update flow: profile edit calls `AuthNotifier.updateCurrentUserProfile(...)` → `POST /api/user/profile/update` + `GET /api/user/detail` merge (see `features/auth.md` §4).

### 3.4 UI (`me_page.dart`)

Sections: user header (avatar/name/uid/edit), membership entry (`profile_membership_entry.dart`), wallet/balance entry, daily check-in & tasks, my characters / favorited tabs (`profile_persona_section.dart` for personas), invitation entry, paywall/shop entries, settings & notifications entries, survey triggers. Actions: change avatar, edit name/bio, favorite toggle, delete character, claim check-in/task, navigate to membership/paywall/personas/settings. `[code]`/`[inferred]`

---

## 4. Rebuild checklist

1. Enforce character form constraints and text audit rejection format; persist drafts per user; validate ownership on update/delete; honor visibility and availability flags in detail responses.
2. Return complete detail object for public and owned views (favorited per-user, owner flag, status/deleteTime/canStartConversation/unavailableReason).
3. Character list endpoints: `list`, `total`, `cursor`, `hasMore`; item `actions` values `edit`/`delete` for owned list.
4. Daily config + claim endpoints must return refreshed wallet counters and `dailyCheckin`/`dailyTask` snapshots that the client applies to `AuthUser`.
5. Profile updates always go through `profile/update` then `user/detail`; ensure server returns merged, up-to-date user.
6. Avatar/image uploads return `imageUrl` + moderation `as`; client treats `pass`/`pending` as usable.
