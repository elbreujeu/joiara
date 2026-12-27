# Feature Deep-Dive — Invitations, Notifications & Push, Surveys

Scope: `features/invitation`, `features/notification`, `core/push` + `bootstrap/push`, `features/survey`.

Sources: feature folders, `objs.txt` enums, `bootstrap/app.dart` wrappers. `[code]` unless tagged otherwise.

---

## 1. Invitations (`features/invitation`)

### 1.1 Rules and models

- Invitation code format: **`^[A-Z0-9]{6}$`**; input formatter upper-cases/strips characters outside `[A-Z0-9]` (`InvitationCodeInputFormatter`: strips `[^A-Z0-9]`). `[code]`
- `GET /api/invitation/detail` response `data` (`InvitationMapper.detailFromResponse`):
  - `status` (string/enum), `countdownSeconds` (int, validated),
  - `inviteCard`: `{invitationCode, inviterRewardGems, todayRewardedCount, todayRewardLimit}` (all validated; strings/ints),
  - `redeemCard`: map (invitee-side card data; `_requiredMap` validates it; fields include status enum `InvitationRedeemStatus`),
  - `redeemedInvitationCode` (optional string; presence indicates the current user has already redeemed one).
- `POST /api/invitation/redeem` body `{invitationCode}` → `data` (`redeemResultFromResponse`): `{receivedGems, redGemsBalanceAfter}` (both ints; client updates wallet/auth after redeem).
- Redeem error codes mapped by `invitationRedeemErrorText`: `4105003`, `4105004`, `4105005`, `4105006`, `4105007`. The localisation keys for invitation errors are `invitationErrorExpired`, `invitationErrorIneligible`, `invitationErrorAlreadyUsed`, `invitationErrorSelf`, `invitationErrorInvalid`; the code → key order is not explicitly pinned in the mapper (likely the same order) `[inferred]`. `[code]`
- Repository maps failures to codes (`unknown` fallback) and notifier state.

### 1.2 State & UI

- `InvitationNotifier` / `InvitationState`: loads detail, manages copy/share actions, redeem submissions (code input, loading, success/error), countdown tick, and analytics exposures.
- `invitation_presentation_providers.dart`: derives cards/content for UI; `invitation_section.dart`: share card (invitation code + copy button → analytics `"Paywall invitation"` / clipboard), redeem card (code input + claim), countdown badge (`h/m/s`), reward counters (`todayRewardedCount/todayRewardLimit`), redeemed state. Used on ME/paywall/invitation screens.
- Analytics events in `invitation_analytics_catalog.dart/events.dart` (exposures/clicks/copy/redeem attempts).

**Server notes:** codes are 6-char uppercase alphanumeric; enforce self-invite, eligibility, already-used, expiry/invalid rules; return distinct business codes 4105003–4105007 and update inviter/invitee rewards atomically (daily reward limit fields). `[inferred]` for exact mapping of codes to meanings.

---

## 2. Notifications (`features/notification`)

### 2.1 Models (`notification_mapper.dart`, `official_notification.dart`)

- **Summary** (`GET /api/notification/summary`): `data: {unreadCount: int, latest: {summary, publishTime} | null}` (`latest` optional object). `unreadCount` required int.
- **List page** (`GET /api/notification/list?pageSize=&cursor=`): `data: {items: [...], cursor: string}` (client validates `items` array; `cursor` next page). Item fields:
  - `recipientId` (id required),
  - `notificationType`: wire `product_update` | `event_promotion` | `announcement` (enum `OfficialNotificationType`: `productUpdate`, `eventPromotion`, `announcement`, `unknown`),
  - `title`, `summary`, `publishTime`,
  - `isRead` (bool required).
- **Detail** (`POST /api/notification/detail {recipientId}`): `data: {notificationType, title, contentMarkdown, publishTime, cta}`; CTA optional `{type, text, target, params}` with `type`: `none` | `go_to_feature` | `open_link` (enum `OfficialNotificationCtaType`), `target`/`params` free-form. Detail marks read; not found business code `notification-recipient-not-found` (client `_isNotFound`).
- **Preference update** (`POST /api/notification/preference/update {category, enabled}`): response `data` must be an object (empty map ok) else `"Notification preference response missing data object."`. Preference categories enum: `productUpdate`, `eventPromotion`, `announcements` (wire likely snake_case `product_update`, `event_promotion`, `announcements`; matches `UserPushPreferences` fields `productUpdates`, `eventsPromotions`, `announcements` on AuthUser). `[code]`/`[inferred]` wire casing.
- **Summary/latest** used by `OfficialNotificationEntry` bell with unread badge (`assets/notification/official_bell.svg`, `_accent`, `_badge`), formatting time `HH:mm` / `MM/dd`.
- List/detail pages render type visuals: `assets/notification/product_update.svg`, `icon_events.svg`, `announcement.svg`; detail renders `contentMarkdown` (date format `MMM d yyyy  HH:mm`); CTA execution via `NotificationActionResolver.execute` → outcomes (`NotificationActionOutcome`) and navigation (go-to-feature route or external link via URL launcher), validating context (`context_changed`).

### 2.2 State & notifiers

- `notification_notifiers.dart`: summary (`unreadCount`, latest), list pagination (refresh/loadMore), detail loading/read state; preference coordinator (`NotificationPreferenceCoordinator` → outcomes enum, e.g. success/failure/unchanged `[unknown]`); analytics catalog/events; `notification_action_resolver.dart`.
- `notification_providers.dart`: providers wiring repository/datasources and preference updates; updates also sync `AuthUser.pushPreferences` via auth notifier (`applyPushPreferences`).
- Push notification tap routing: `PendingRouteBootstrap` (root wrapper) consumes push pending route signals and navigates to `/chat/system-notifications/:recipientId` via `_GoRouterPendingRouteNavigator.openNotificationDetail` when auth is ready; detail is guarded by `isCurrentNotificationDetail`.

---

## 3. Push (`core/push`, `bootstrap/push`)

### 3.1 Runtime components

| Component | Responsibility |
|---|---|
| `FirebaseMessaging` background handler (`push_background_handler.dart::firebaseMessagingBackgroundHandler`) | Registered in `main`/bootstrap before runApp (`FirebaseMessaging.onBackgroundMessage`). Handles background data messages. |
| `PushRuntimeComposition.production()` | Builds production push bindings: Firebase messaging platform (`FirebasePushPlatform`), installation coordinator, runtime store (JSON file `push_runtime`), refresh/opened-route signal streams, pending-route coordinator; injected via provider overrides. |
| `PushRuntimeBootstrap` / `PushRuntimeController` | Root lifecycle widget: starts on init, sets up Android notification channel (`push_notification_channel_setup_failed` log), reads initial message (`push_initial_message_read present=... messageId=... none route=... recipientId=...`; failures logged), requests/reads notification permission (`requestPermission`, `readPermission`, logs `push_permission_request_failed` / `push_permission_read_failed`), handles foreground messages (`PushMessageIngress.handleForeground`), opens routes from messages/taps (`_handleOpened`, `push_opened_route_observer_failed`), records analytics. |
| `PushInstallationCoordinator` | Builds snapshot `{fid, registrationToken, permissionState}` and syncs with backend (`POST /api/notification/installation/sync`), drains queued sync requests (`_runDrain`, logs `push_installation_sync_failed`), exposes `requestSync({registrationTokenOverride})`; `unbindBeforeLogout()` calls `POST /api/notification/installation/unbind {fid}` and logs `push_installation_unbind_failed` on failure. Logs snapshot ready with redacted registration token. |
| `PushRuntimeStore` (JSON file `push_runtime`) | Persists `pendingRoute`, `androidPermissionRequested`, `processedFingerprints` (dedup of handled message fingerprints `message:\|route:\|recipientId` style) via JsonFileStore. |
| `PushMessageIngress` | Parses incoming messages (`_parse`; invalid payload → log `push_message_ignored source=... reason=invalid_payload`), deduplicates via fingerprints, handles foreground display/refresh signals and opened route persistence. Sources enum `PushMessageSource` (`foreground`, `opened`, `initial`, etc.). |

### 3.2 Models and enums

- **`PushInstallationSnapshot`** → sync request body: `{fid, registrationToken, permissionState}`. `PushPermissionState` wire: `authorized`, `denied`, `notDetermined`, `unknown`; normalized from platform authorization status enum.
- **`PushPendingRoute`**: JSON `{route, recipientId, entrySource}`; `route` only recognised value in code: `"system_notification_detail"` (other routes → null/ignored); `entrySource`: `initial` (app opened from terminated state via notification) | `opened` (tap while running); `withEntrySource`, `fingerprintFor`, equality/hash. `tryParse` validates types; persisted as `pendingRoute`.
- **FCM message data contract** (derived from pending route parsing and initial/opened message logs): data payload includes at least a route discriminator mapping to `system_notification_detail`, `recipientId`, and optionally message id/title/body for display; exact key names beyond `route`/`recipientId`/`entrySource` are `[unknown]` (see `push_message_ingress.dart::_parse` for exact keys in a follow-up).
- **Sync/unbind endpoints:** `POST /api/notification/installation/sync` body snapshot; `POST /api/notification/installation/unbind` body `{fid}`. Both require session cookie in normal flow (`[inferred]`; sync is triggered by auth/init changes and unbind happens before logout).

### 3.3 Flow summary

1. App start: bootstrap registers background handler & push composition; `PushRuntimeBootstrap.initState` starts controller → channel setup, initial message read (if launched from notification → create pending route with `entrySource: initial`), permission read/request, token retrieval → `PushInstallationCoordinator.requestSync` posts snapshot when authenticated.
2. Token refresh / permission change / auth changes → request sync; failures logged and retried/drained.
3. Foreground message → ingress parses/dedupes → refresh signals (list/summary providers reload) and/or route signal.
4. Tap/opened → pending route stored/streamed → `PendingRouteBootstrap` navigates when router/auth ready; processed fingerprints prevent duplicate navigation.
5. Logout → `unbindBeforeLogout()` (best effort) then clear auth; on next login new sync binds `fid` to new user.

---

## 4. Surveys (`features/survey`)

### 4.1 API contract

| Endpoint | Request | Response `data` |
|---|---|---|
| `POST /api/survey/check` | JSON `{countryCode?}` (`_checkBody`: `countryCode` from storefront) | `{show: bool, invite?: {title, description, acceptText, declineText}, survey?: {questions: [...], navigation: {nextText, submitText}}}`. `show` determines if survey available; `invite` is the invitation dialog content; `survey` is the questionnaire definition (presence likely tied to `show`). |
| `POST /api/survey/submit` | JSON `{answers: [{questionId, answerId}]}` | submission result data object (required). |
| `POST /api/survey/action` | JSON `{action: string}` | empty/any object; records user action on invite (e.g. accept/decline). |

Question DTO: `{id, type, style, title, subtitle, options: [{id, text}]}` — all strings validated except `options` array. Tail DTO (`title, description, primary{text, action}, secondary{text, action}`) comes from mapper/domain models; tail button actions only `complete` or `share` (mapper throws `"Unsupported survey tail action: <x>."`). Navigation DTO `{nextText, submitText}`. `SurveyAnswer` JSON `{questionId, answerId}`.

### 4.2 Client state & flow

- `SurveyHomeCoordinator` / `SurveyHomeState`: status (`SurveyHomeStatus`), error, result; trigger source enum (`SurveyTriggerSource`, e.g. `system_home_gate`/home); checks whether to show survey on home via `/api/survey/check`, marks invite shown in MMKV `survey.inviteShown` (`AppCacheSurveyInviteMarkerStore.markShown`); presents invitation dialog; on accept navigates to `/survey`; on decline calls `/api/survey/action` with dismiss action (`[inferred]` exact action string) and stores marker.
- `SurveyQuestionnaireController` / `SurveyQuestionnaireState`: `answers`, `currentIndex`, `isSubmitting`, `submitError`; `selectAnswer(questionId?, answerId)` (rejects answers not belonging to current question: `"Answer does not belong to the current question."`); navigation next/back; final submit → `/api/survey/submit {answers}`; on success show tail (title/description + primary/secondary buttons: complete closes; share opens store review link).
- Store links (`survey_store_link.dart`): Android `https://play.google.com/store/apps/details?id=com.nexbase.whispy`; iOS `https://apps.apple.com/app/id6770413766?action=write-review`. `[code]`
- `survey_home_trigger.dart` widget listens on `/home` route, runs coordinator, presents dialog (`Survey` analytics), routes to `/survey`; survey page `/survey` (`SurveyQuestionnairePage`).
- Analytics catalog/events record survey views, invitation shown/accept/decline, answers/submissions, tail actions.

---

## 5. Rebuild notes

1. Invitation: implement strict code validation `[A-Z0-9]{6}`, distinct 4105003–4105007 business errors mapped to expired/ineligible/alreadyUsed/self/invalid semantics, atomic rewards with daily limits, `todayRewardedCount/todayRewardLimit`, countdown, optional `redeemedInvitationCode`.
2. Notifications: return exact `summary`/`list`/`detail` shapes; mark read on detail; CTA `type/text/target/params` and markdown content; preference update returns an object; categories aligned with AuthUser `pushPreferences`.
3. Push: accept `installation/sync` with `{fid, registrationToken, permissionState}`; associate installation with current user; unbind on logout; push data payloads should include route info (`route: system_notification_detail`, `recipientId`) so the client's pending-route handling opens notification detail.
4. Survey: implement `check` returning `show/invite/survey` with validated DTO shapes; store answers and action events; ensure `answers` use `{questionId, answerId}` and question ids match issued survey.
