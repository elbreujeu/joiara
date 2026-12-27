# Endpoint Index — All 87 Client-Visible Endpoints

Complete inventory of every API path found in the v1.7.11 Dart AOT code (`c2_app`). Sources are the datasource methods that call `BaseService`; raw addresses (add `0x100000` for Ghidra) are in the Blutter asm files.

## Conventions

- **Host:** paths starting with `/session/` → `https://passport.whispy.ai`; all other paths → `https://api.whispy.ai`. `[code]`
- **Envelope:** every JSON response uses `{"errNo":0,"errMsg":"succ","data":...}`; errors use non-zero `errNo` with `errMsg` (see `api-overview.md`).
- **Auth column:**
  - `public [probed]` — reachable without session (confirmed 2026-12-27).
  - `passport` — auth endpoints on Passport host (no session cookie needed to call; logout uses it).
  - `session` — expected to require a valid Passport session cookie (`[inferred]` from feature flow; client handles `4001` by logging out).
  - `app` — app-level telemetry, no user session expected (`[inferred]`).
- **Common params are omitted from the tables** — every request also carries `appId`, `os`, `vc`, `av`, `cuid`, `channel`, `localLanguage`, `localTimezone`, `requestId` as described in `api-overview.md` §2. For POST endpoints with body maps, these are merged into the JSON/form body; for GET they are query params; for multipart they are form fields.
- **Request highlights** list business fields explicitly seen in the client code. `?` = optional / nullable in client. Responses marked `data.*` are the payload inside the envelope.
- Methods: `GET`, `POST` (JSON by default), `POST(form)` = `application/x-www-form-urlencoded`, `POST(multipart)`, `POST(SSE)` = Server-Sent Events stream.

---

## 1. Startup & remote config — 2 endpoints

| Method | Path | Source (`file :: method`) | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| GET | `/api/app/startup` | `auth_remote_datasource.dart :: HttpAuthRemoteDataSource::fetchStartup` | No business query. `data`: `blocked`, `blockReason`, `forceUpgrade`, `forceUpgradeReason`, `internalUser`, `safeMode`, `supportedLanguages[]`, `languageResources[]` (`locale`, `nativeName`, `displayOrder`, `matchTags[]`, `bundle{url,sha256}`). Drives startup gate + language runtime. | public `[probed]` |
| GET | `/api/common/v1/config` | `common_config_remote_datasource.dart :: HttpCommonConfigRemoteDataSource::fetchConfig` (also `create_bot_remote_datasource.dart :: fetchConfig` for `tags`) | No business query. `data`: `tags[]`, `chatModes[]` (`key`,`title`,`subtitle`,`iconUrl`,`price{gems,unit,display}`,`memoryFeeRate`,`replyLength{min,max,unit,display}`,`sort`), `membershipBenefits{plus,ultra}`, `innerThoughtCostGems`, `inspirationGenerateCostGems`, `memoryReelGenerateCostGems`, `trackSwitchInfo{mainSwitch,purchase}` (live probe also returns `minorExperimentHit`). | public `[probed]` |

---

## 2. Authentication & account — 11 endpoints

| Method | Path | Source | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| POST(form) | `/session/submit/sendemailcode` | `auth_remote_datasource.dart :: HttpAuthRemoteDataSource::sendEmailCode` | Send email verification code. Form fields: `email` (trimmed), `division: "1"`, `loginNotice` (`"1"`), `validate` (caller-provided). Returns generic success; `2031` if login-method conflict. | passport |
| POST(form) | `/session/submit/emaillogin` | `auth_remote_datasource.dart :: HttpAuthRemoteDataSource::loginWithEmail` | Exchange email code for a session. Form: `email` (trimmed), `code`, `invitation?`. `data`: `session` (non-empty string), `isNewUser` (bool). May return `2031` login conflict. | passport |
| POST(form) | `/session/submit/oauthlogin` | `auth_remote_datasource.dart :: HttpAuthRemoteDataSource::loginWithOAuth` | Google/Apple login. Form: `code` (ID token), `oauthType` (`google`\|`apple`), `redirect_uri` (`""`), `loginNotice` (`"1"`), `country?` (storefront country). `data`: `session`, `isNewUser`. May return `2031` conflict (`data.email`, `data.lastLoginMethod`, `data.loginNotice`). | passport |
| POST(form) | `/session/submit/logout` | `auth_remote_datasource.dart :: HttpAuthRemoteDataSource::logout` | Invalidate session; no business fields. Client clears local session in success and error paths. | passport/session |
| GET | `/api/user/detail` | `auth_remote_datasource.dart :: HttpAuthRemoteDataSource::fetchUserDetail` | Query: `countryCode` (storefront country or empty string). `data`: `AuthUser` object (see `data-models.md`). Returns `errNo 4001` without/invalid session (`[probed]`). | session |
| POST | `/api/user/profile/update` | `auth_remote_datasource.dart :: HttpAuthRemoteDataSource::updateProfile` | Body (only non-null fields sent): `name`, `gender`, `age`, `introduction`, `avatarUrl`, `language`, `invitationCode`, `completeProfileSetup` (bool). `data`: updated `AuthUser`. | session |
| POST | `/api/user/account/delete` | `auth_remote_datasource.dart :: HttpAuthRemoteDataSource::deleteAccount` | Body: `confirm: true` (literal). `data`: `deleted` (must be `true`). | session |
| GET | `/api/user/config` | `daily_checkin_remote_datasource.dart :: HttpDailyCheckinRemoteDataSource::fetchUserConfig` | User feature flags, parsed fields include `dailyCheckin` / `enabled` (client accepts aliases `enable`,`isEnabled`,`show`,`visible`,`isShow`,`showDailyCheckin`,`showDailyCheckIn`,`dailyCheckinEnabled`,`dailyCheckinEnable`,`dailyCheckinShow`,`isShowDailyCheckin`,`isShowDailyCheckIn`). | session |
| POST | `/api/user/daily-checkin/claim` | `daily_checkin_remote_datasource.dart :: HttpDailyCheckinRemoteDataSource::claimDailyCheckin` | Claim daily check-in reward; no business fields. `data`: `success`, updated `dailyCheckin` state, `gems`, `redGems`, `blueGems` (server returns refreshed counters). | session |
| POST | `/api/user/daily-task/claim` | `daily_checkin_remote_datasource.dart :: HttpDailyCheckinRemoteDataSource::claimDailyTask` | Body: `taskId`. `data`: `taskId`, `status`, `granted`, `rewardSapphire`, `blueExpireDays`. | session |
| POST(multipart) | `/api/userprofile/uploadimg` | `core/media/remote_image_upload.dart :: HttpRemoteImageUploadDataSource::uploadImage` | Avatar/user image upload. File part key `fileName`, form field `fileName`. `data`: `imageUrl`, `as` (`pass`\|`pending`\|`reject`\|`error`). | session |

---

## 3. Home & search — 2 endpoints

| Method | Path | Source | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| GET | `/api/home/feed` | `home_feed_remote_datasource.dart :: HttpHomeFeedRemoteDataSource::fetchFeed` | Query: `cursor` (optional/empty for first page). `data`: `list[]`, `cursor`, `hasMore`, `empty`, `activityCards[]` (`position`, `title`, `imageUrl`, `displayStartAt`, `displayEndAt`, `target`, `type`, `value`, `params`, `countdown`, `enabled`, `endAt`). Character items carry `characterId`, `name`, `profile`, image variants (`image`/`avatar`/`cover`/`originalImage`), `identity`, `recsid?`, `sceneQueue?`, `heat`, `tags[]`. | session |
| GET | `/api/home/search` | `search_remote_datasource.dart :: HttpSearchRemoteDataSource::search` / `::loadMore` | Initial: query `query` (optional cursor). Load-more: query `sid`, `cursor`. `data`: `list[]`, `sid`, `cursor`, `hasMore`, `empty`, `total`. Character item: `characterId`, `name`, `profile`, `avatar`, `cover?`, `age`, `identity`, `tags[]`. Client checks returned `sid` matches requested. | session |

---

## 4. Characters — 12 endpoints (+ report in §12)

| Method | Path | Source | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| GET | `/api/character/detail` | `character_profile_remote_datasource.dart :: HttpCharacterProfileRemoteDataSource::fetchDetail`; also `create_bot_remote_datasource.dart :: fetchCharacterDetail` | Query: `characterId`. `data`: `characterId`, `name`, `avatar`, `cover`, `originalImage`, `tags[]`, `profile`, `gender` (`male`\|`female`\|`non_binary`\|`other`), `age`, `height`, `identity`, `customIdentity`, `heat`, `favorited`, `owner`, `status`, `deleteTime`, `canStartConversation`, `unavailableReason`. Second consumer also reads `owner`, `deleteTime`, `canStartConversation`, `unavailableReason`. | session (`[inferred]`; might be public) |
| POST | `/api/character/create` | `create_bot_remote_datasource.dart :: HttpCreateBotRemoteDataSource::createCharacter` (via `_postCharacterMutation`) | Body: `CreateBotFormPayload.toJson()` (draft/form fields such as `name`, `identity`, `gender`, `age`, `height`, `profile`, `openingMessage`, `background`, `tags`, `visibility`, `language`, `imageUrl`, etc. — exact payload in Batch 2). `data`: `characterId`, `status`, `visibility` (`private` special-cased); unknown text field rejections thrown as `CharacterTextRejectedException`. | session |
| POST | `/api/character/update` | `create_bot_remote_datasource.dart :: HttpCreateBotRemoteDataSource::updateCharacter` | Body: `CreateBotFormPayload.toJson()` (+ character identity). `data`: `characterId`, `status`, `visibility`, `updateTime`. | session |
| POST | `/api/character/delete` | `profile_character_remote_datasource.dart :: HttpProfileCharacterRemoteDataSource::deleteCharacter` | Body: `characterId`. `data`: `deleted`. | session |
| GET | `/api/character/draft/get` | `create_bot_remote_datasource.dart :: HttpCreateBotRemoteDataSource::fetchDraft` | No business query. `data`: `hasDraft`, `draft` (`draftId`, `updateTime`, form fields). | session |
| POST | `/api/character/draft/save` | `create_bot_remote_datasource.dart :: HttpCreateBotRemoteDataSource::saveDraft` | Body: `CreateBotFormPayload.toJson()`. `data`: `draftId`, `updateTime`. | session |
| POST | `/api/character/draft/clear` | `create_bot_remote_datasource.dart :: HttpCreateBotRemoteDataSource::clearDraft` | No business fields. `data`: `cleared`. | session |
| POST(multipart) | `/api/character/uploadimg` | `create_bot_remote_datasource.dart :: HttpCreateBotRemoteDataSource::uploadImage` | File part key `fileName`, field `fileName`. `data`: `imageUrl`, `as` (`pass`\|`pending`\|`reject`\|`error`). | session |
| GET | `/api/character/favorite/list` | `profile_character_remote_datasource.dart :: HttpProfileCharacterRemoteDataSource::fetchFavoritedCharacters` | Query: `cursor?`, `pageSize?`. `data`: `list[]`, `total`, `cursor`, `hasMore`; item: `characterId`, `originalImage`, `name`, `actions`, `moreActions`, `tags`, `profile`, `heat`. | session |
| GET | `/api/character/my-list` | `profile_character_remote_datasource.dart :: HttpProfileCharacterRemoteDataSource::fetchMyCharacters` | Query: `cursor?`, `pageSize?`. Same page shape as favorite/list. | session |
| POST | `/api/character/favorite` | `profile_character_remote_datasource.dart :: favoriteCharacter`; also `character_profile_remote_datasource.dart :: favorite` | Body: `characterId`. `data`: `favorited` (bool). | session |
| POST | `/api/character/unfavorite` | `profile_character_remote_datasource.dart :: unfavoriteCharacter`; also `character_profile_remote_datasource.dart :: unfavorite` | Body: `characterId`. `data`: `favorited` (bool). | session |

---

## 5. Chat, messages, personas & memory — 34 endpoints

### 5.1 Chat lifecycle & state (12)

| Method | Path | Source (`formal_chat_remote_datasource.dart`, `chat_tab_remote_datasource.dart`) | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| POST | `/api/chat/start` | `formal_chat_remote_datasource.dart :: HttpFormalChatRemoteDataSource::startChat` | Body: `characterId`, `createNew` (bool). Starts or resumes a conversation; mapped by `FormalChatMapper.startResultFromResponse`. | session |
| GET | `/api/chat/detail` | `formal_chat_remote_datasource.dart :: fetchDetail` | Query: `chatId`. Returns chat session detail (`FormalChatMapper.detailSessionFromResponse`). | session |
| GET | `/api/chat/list` | `chat_tab_remote_datasource.dart :: HttpChatTabRemoteDataSource::fetchConversations` | Query: `pageSize`, `cursor`. Paginated conversation tabs. | session |
| POST | `/api/chat/pin` | `chat_tab_remote_datasource.dart :: pinConversation` | Body: `chatId`, `pinned` (bool). | session |
| POST | `/api/chat/delete` | `chat_tab_remote_datasource.dart :: deleteConversation` | Body: `chatId`. | session |
| POST | `/api/chat/reset` | `formal_chat_remote_datasource.dart :: resetChat` | Body: `chatId`. Returns a fresh session detail (`detailSessionFromResponse`). | session |
| POST | `/api/chat/mode/select` | `formal_chat_remote_datasource.dart :: selectChatMode` | Body: `mode` (chat mode key from common config: e.g. `immersive`, `story`, `companion`, `daily`). Response mapped by `chatModeFromSelectResponse`. | session |
| POST | `/api/chat/enter-actions` | `formal_chat_remote_datasource.dart :: fetchEnterActions` | Body: `chatId`. Returns actions available when entering/typing; mapped by `FormalChatMapper.enterActionsFromResponse`. | session |
| POST | `/api/chat/inspiration/generate` | `formal_chat_remote_datasource.dart :: generateInspiration` | Body: `chatId`, `clientRequestId`, `selectedMessageId?`. JSON (not SSE); mapped by `inspirationResultFromResponse`. | session |
| POST(SSE) | `/api/chat/inner-thought/unlock` | `formal_chat_remote_datasource.dart :: unlockInnerThought` | Body: `messageId`, `selectedMessageId?`. Streams SSE events (postSse). | session |
| GET | `/api/chat/intimacy/detail` | `formal_chat_remote_datasource.dart :: fetchIntimacyDetail` | Query: `chatId`. Intimacy progress/stages. | session |
| POST | `/api/chat/intimacy/open-gift` | `formal_chat_remote_datasource.dart :: openIntimacyGift` | Body: `chatId`, `completedLevel`. Mapped by `intimacyGiftOpenResultFromResponse`. | session |

### 5.2 Messages (8, including 4 message SSE streams)

| Method | Path | Source (`formal_chat_remote_datasource.dart`) | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| POST(SSE) | `/api/message/completion-stream` | `sendMessage` | Send a user message + stream the assistant reply. Body: `chatId`, `content`, `clientRequestId`, `isRetry`, `inspirationId?`, `selectedMessageId?`. | session |
| POST(SSE) | `/api/message/continue-stream` | `continueChat` | Continue generation. Body: `chatId`, `clientRequestId`, `selectedMessageId?`. | session |
| POST(SSE) | `/api/message/retry-stream` | `retryMessage` | Retry a failed generation. Body: `chatId`, `clientRequestId`. | session |
| POST(SSE) | `/api/message/regenerate-stream` | `regenerateMessage` | Regenerate a specific candidate. Body: `messageId`, `candidateIndex`. | session |
| GET | `/api/message/history` | `fetchHistory` | Query: `chatId`, `cursor?`, `pageSize?`, `direction?`, `anchorMessageId?`. Client rule: `around` direction requires positive `anchorMessageId` and no `cursor`. | session |
| GET | `/api/message/search` | `searchMessages` | Query: `chatId`, `keyword`, `cursor?`, `pageSize?`. Paginated in-conversation message search. | session |
| POST | `/api/message/edit` | `editMessage` | Body: `messageId`, `selectedMessageId?`, `content`. | session |
| POST | `/api/message/delete` | `deleteMessage` | Body: `messageId`, `selectedMessageId?`. | session |

### 5.3 Chat personas (5)

| Method | Path | Source (`chat_persona_remote_datasource.dart`) | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| GET | `/api/chat/persona/list` | `HttpChatPersonaRemoteDataSource::fetchList` | No business query. List user personas (`ChatPersonaMapper`). | session |
| POST | `/api/chat/persona/save` | `save` | Body from `ChatPersonaMapper.saveRequest` (persona fields; exact schema Batch 2). Response mapped by `personaFromResponse`. | session |
| POST | `/api/chat/persona/delete` | `delete` | Body: `personaId`. Response mapped by `deletedFromResponse`. | session |
| POST | `/api/chat/persona/select` | `select` | Body: `chatId`, `personaId`. Response mapped by `selectionFromResponse`. | session |
| POST(multipart) | `/api/chat/persona/upload-image` | `uploadAvatar` | File part key `fileName`, field `fileName`. Response mapped by `avatarUploadFromResponse`. | session |

### 5.4 Custom memory, memory config, memory reels (9)

| Method | Path | Source | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| GET | `/api/chat/custom-memory/detail` | `custom_memory_remote_datasource.dart :: HttpCustomMemoryRemoteDataSource::fetch` | Query: `chatId`. Returns custom memory state/entries (mapper `CustomMemoryMapper`). | session |
| POST | `/api/chat/custom-memory/save` | `custom_memory_remote_datasource.dart :: save` | Body from `CustomMemoryMapper.saveRequest` (chatId + memory content). Response mapped by `_memoryFromResponse`; uses failure codes `5000`/`5001` in mapper. | session |
| GET | `/api/chat/memory/config/detail` | `formal_chat_remote_datasource.dart :: fetchMemoryConfig` | Query: `chatId`. Returns memory config (`enabled`, `maxTokens`, `usageTokens`, policy etc. — mapper `memoryConfigFromResponse`). | session |
| POST | `/api/chat/memory/config/preview` | `formal_chat_remote_datasource.dart :: previewMemoryConfig` | Body: `chatId`, `maxTokens`. Preview token usage. | session |
| POST | `/api/chat/memory/config/save` | `formal_chat_remote_datasource.dart :: saveMemoryConfig` | Body: `chatId`, `enabled`, `maxTokens`, `globalPolicy`, `applyAll`. | session |
| GET | `/api/chat/memory-reel/list` | `memory_reel_remote_datasource.dart :: HttpMemoryReelRemoteDataSource::fetchList` | Query: `chatId`, `cursor?`, `pageSize?`. | session |
| GET | `/api/chat/memory-reel/detail` | `memory_reel_remote_datasource.dart :: fetchDetail` | Query: `memoryReelId`. | session |
| POST | `/api/chat/memory-reel/unlock` | `memory_reel_remote_datasource.dart :: unlock` | Body: `memoryReelId`. | session |
| POST | `/api/chat/memory-reel/retry` | `memory_reel_remote_datasource.dart :: retry` | Body: `memoryReelId`. | session |

> Section totals: Chat lifecycle 12 + Messages 8 + Personas 5 + Custom memory 2 + Memory config 3 + Memory reels 4 = **34**. The chat feature's 35th endpoint reference is `/api/report` (chat report), listed in §12.

---

## 6. Invitation — 2 endpoints

| Method | Path | Source (`invitation_remote_datasource.dart`) | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| GET | `/api/invitation/detail` | `HttpInvitationRemoteDataSource::fetchDetail` | No business query. Returns invitation/inviter info & stats (mapper `InvitationMapper`). | session |
| POST | `/api/invitation/redeem` | `HttpInvitationRemoteDataSource::redeem` | Body: `invitationCode`. Redeems an invite code. | session |

---

## 7. Payments & membership — 10 endpoints

| Method | Path | Source | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| GET | `/api/payment/products` | `paywall/data/payment_remote_datasource.dart :: HttpPaymentRemoteDataSource::fetchProductCatalog` | Query: storefront `countryCode` (maybe empty). Returns gem product catalog (`PaymentProductCatalog.fromJson`). | session |
| GET | `/api/payment/subscription/products` | `membership/data/membership_remote_datasource.dart :: HttpMembershipRemoteDataSource::fetchProductCatalog` | Returns membership subscription product catalog (+ country query). | session |
| POST | `/api/payment/order/create` | `paywall/data/http_paywall_iap_payment_api.dart :: HttpPaywallIapPaymentApi::createOrder` | Body: `productId`, `clientRequestId`, `countryCode` (`PaymentOrderCreateRequest`). Returns order data object. | session |
| GET | `/api/payment/order/status` | `http_paywall_iap_payment_api.dart :: fetchOrderStatus`; also `http_membership_subscription_api.dart :: fetchOrderStatus` | Query: `orderId`. Returns order status (`orderStatus` etc.) for gem IAP order or membership order. | session |
| POST | `/api/payment/google/receipt/verify` | `http_paywall_iap_payment_api.dart :: verifyGoogleReceipt`; also `http_membership_subscription_api.dart :: verifyGoogle` | Paywall body: `orderId`, `productId`, `purchaseToken`, `packageName`, `googleOrderId`. Membership body: `purchaseToken`, `packageName`, `googleOrderId`, `obfuscatedAccountId`, `obfuscatedProfileId`, `productId`. Returns verification object. | session |
| POST | `/api/payment/apple/receipt/verify` | `http_paywall_iap_payment_api.dart :: verifyAppleReceipt`; also `http_membership_subscription_api.dart :: verifyApple` | Paywall body: `orderId`, `receipt`, `payload`, `transactionId`. Membership body: `receipt`, `payload`, `transactionId`. Returns verification object. | session |
| POST | `/api/membership/order/create` | `http_membership_subscription_api.dart :: HttpMembershipSubscriptionApi::createPurchaseOperation` | Body: `MembershipOperationRequest` (`productId`, `countryCode`, `bundleId`, `clientRequestId`). Response parsed as `MembershipPurchaseOperation` (`statusCheckMode`, `orderId`, `productId`, `platformProductId`, `iapId`, `payInfo{platformProductId,appAccountToken,obfuscatedAccountId,obfuscatedProfileId,replacementMode}`, `payChannel`, `createTime`). | session |
| POST | `/api/membership/change` | `http_membership_subscription_api.dart :: createChangeOperation` | Body: `MembershipOperationRequest`. Response parsed as `MembershipChangeOperation` (`statusCheckMode`, `orderId`, `changeRequestId`, `changeType`, `effectivePolicy`, `pendingEffectiveTime`, `currentPlan`, `currentBillingCycle`, `targetPlan`, `targetBillingCycle`, `payChannel`, `payInfo`). | session |
| POST | `/api/web/payment/order/create` | `payment_remote_datasource.dart :: createWebPaymentOrder` | Body (`WebPaymentOrderRequest.toJson`): `source: "app_third"`, `appType: "wap"`, `os: "web"`, `productId`, `clientRequestId`, `returnUrl`, `failUrl`, `countryCode`. `data` (`WebPaymentOrder`): `orderId`, `productId`, `checkOutUrl`, `status`, `orderStatus`, `payChannel`, `currencyType`, `payPriceMicro`, `createTime`. | session |
| GET | `/api/web/payment/order/status` | `payment_remote_datasource.dart :: fetchWebPaymentOrderStatus` | Query: `orderId`, `os: "web"`. Returns `WebPaymentOrderStatus`. | session |

---

## 8. Notifications & push — 6 endpoints

| Method | Path | Source | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| GET | `/api/notification/summary` | `notification_remote_datasource.dart :: HttpNotificationRemoteDataSource::fetchSummary` | No business query. Unread counts/summary. | session |
| GET | `/api/notification/list` | `notification_remote_datasource.dart :: fetchNotifications` | Query: `pageSize`, `cursor`. Paginated official notifications. | session |
| POST | `/api/notification/detail` | `notification_remote_datasource.dart :: fetchDetail` | Body: `recipientId`. Marks/loads one notification detail. | session |
| POST | `/api/notification/preference/update` | `notification_remote_datasource.dart :: updatePreference` | Body: `category`, `enabled`. Preference categories match `UserPushPreferences` (`productUpdates`, `eventsPromotions`, `announcements`) or server category keys. | session |
| POST | `/api/notification/installation/sync` | `core/push/push_installation_remote_datasource.dart :: HttpPushInstallationRemoteDataSource::sync` | Body (`PushInstallationSnapshot.toRequestBody`): `fid`, `registrationToken`, `permissionState`. Registers/updates this install's FCM token & notification permission state. | session (`[inferred]`) |
| POST | `/api/notification/installation/unbind` | `push_installation_remote_datasource.dart :: unbind` | Body: `fid`. Unbinds installation (e.g. on logout/account switch). | session (`[inferred]`) |

---

## 9. Surveys — 3 endpoints

| Method | Path | Source (`survey_remote_datasource.dart`) | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| POST | `/api/survey/check` | `HttpSurveyRemoteDataSource::check` | No business fields. Returns survey availability/invite state (`Survey Check response missing data object.` when absent). | session |
| POST | `/api/survey/submit` | `HttpSurveyRemoteDataSource::submit` | Body: `answers` (list/map of question answers; mapper `SurveyMapper`). Returns submission data object. | session |
| POST | `/api/survey/action` | `HttpSurveyRemoteDataSource::action` | Body: `action` (e.g. dismiss/later/open; exact values in Batch 2 `survey_models.dart`). | session |

---

## 10. Feedback & uploads — 2 endpoints

| Method | Path | Source (`settings_feedback_remote_datasource.dart`) | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| POST | `/api/feedback/submit` | `HttpSettingsFeedbackRemoteDataSource::submitFeedback` | Body: `description`, `screenshotUrls` (array). `data`: `feedbackId`. | session |
| POST(multipart) | `/api/upload/image` | `HttpSettingsFeedbackRemoteDataSource::uploadScreenshot` | File part key `file`. `data`: `imageUrl` (required trimmed string). | session |

---

## 11. Attribution — 1 endpoint

| Method | Path | Source (`core/attribution/attribution_backend_reporter.dart`) | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| POST | `/api/track/report` | `HttpAttributionBackendReporter::report` | App-install/attribution event report. Body includes `actionName`, `actionTime`, `osVersion`, `afId` (AppsFlyer ID), `appInstanceId`, `anonId`, `firebaseId`, `gaid`/`gaId`/`idfa`/`idfv` (optional identifiers), `extraFields`; logs warning `missing_required_ids` if none. Sent via normal API client (common params included). | app `[inferred]` |

---

## 12. Reports — 2 endpoints

| Method | Path | Source | Purpose & request highlights | Auth |
|---|---|---|---|---:|
| POST | `/api/character/report` | `character_profile_remote_datasource.dart :: HttpCharacterProfileRemoteDataSource::report` | Body: `characterId`, `reason`, `content`. `data`: `reported`. | session |
| POST | `/api/report` | `chat/data/chat_report_remote_datasource.dart :: HttpChatReportRemoteDataSource::report` | Body: `targetType`, `targetId`, `reason`, `detail`. Response: `data.reported` (boolean/truthy) required; otherwise throws `Chat report response missing reported result.` / `network-unexpected-response`. | session |

---

## Count reconciliation

| Section | Endpoints |
|---|---:|
| 1 Startup & config | 2 |
| 2 Auth & account | 11 |
| 3 Home & search | 2 |
| 4 Characters | 12 |
| 5 Chat, messages, personas & memory (5.1: 12, 5.2: 8, 5.3: 5, 5.4: 9) | 34 |
| 6 Invitation | 2 |
| 7 Payments & membership | 10 |
| 8 Notifications & push | 6 |
| 9 Surveys | 3 |
| 10 Feedback & uploads | 2 |
| 11 Attribution | 1 |
| 12 Reports | 2 |
| **Total** | **87** |

> This index is canonical for path-to-source mapping; `api-overview.md` §5 uses the same totals.

---

## Notes on shared/duplicated endpoints

- `/api/character/detail`, `/api/character/favorite`, `/api/character/unfavorite` are called by two features each (same path/body; only response mapping differs slightly). `[code]`
- `/api/payment/order/status`, `/api/payment/google/receipt/verify`, `/api/payment/apple/receipt/verify` serve both gem paywall and membership subscriptions with different request body shapes. A rebuilt server can distinguish by fields (`orderId` present for paywall; membership body lacks `orderId` and carries subscription product IDs). `[code]` `[inferred]`
- `/api/common/v1/config` is called by `common_config` and `create_bot` (latter parses `tags`). `[code]`
- `/api/debug` is **not** an endpoint; it is a reserved path prefix checked in request analytics to skip diagnostics. `[code]`
- `/session/` itself is only the routing prefix helper. `[code]`
