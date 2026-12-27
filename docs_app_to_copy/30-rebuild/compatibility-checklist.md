# Compatibility Checklist & Test Fixtures

Use this as the acceptance suite for a rebuilt backend + rebuilt client. Each item is derived from client behaviour (`[code]`) or observed production behaviour (`[probed]`); pass criteria are explicit.

## 0. Global contract

| # | Test | Pass criteria |
|---|---|---|
| G1 | Every JSON response wrapper | `{errNo, errMsg, data}` present; success `errNo == 0`, `errMsg == "succ"`. |
| G2 | Common params merge | GET sends `appId, os, vc, av, cuid, channel, localLanguage, localTimezone, requestId` in query; JSON/form POST maps include them; multipart includes them as fields. `requestId` non-empty UUID; caller value preserved. |
| G3 | `/session/*` host & content type | Routed to `passport.whispy.ai`; accepts `application/x-www-form-urlencoded`; `/api/*` to `api.whispy.ai`. |
| G4 | Session cookie | Successful login yields `data.session`; subsequent `GET /api/user/detail` with `Cookie: session=<token>` returns `AuthUser`; missing/invalid token → `{"errNo":4001,"errMsg":"unauthorized","data":{}}` with HTTP 200. |
| G5 | Error mapping | Non-zero `errNo` → business error with code/message; fallback message when absent: `"Request failed. Please try again later."`; non-JSON/transport errors map to `http-*`/`network-*`. |
| G6 | Headers | Response includes JSON `content-type: application/json; charset=utf-8`, Cloudflare/TLS in front, `request-id` header; no secrets leaked. |
| G7 | CORS/HTTPS | HTTPS only for API/Passport/CDN; DoH resolvers configured if DoH parity desired. |

## 1. Startup & config

| # | Test | Fixture / expected |
|---|---|---|
| S1 | `GET /api/app/startup` unauthenticated | 200; `data`: booleans `blocked`, `forceUpgrade`, `internalUser` (`safeMode` recommended), strings `blockReason`, `forceUpgradeReason`, `supportedLanguages` (20 codes), `languageResources` with `bundle.url` https + 64-hex `sha256`. Use `probes/startup.json` shape. |
| S2 | Startup gate states | `blocked=true`/`forceUpgrade=true` routes client to `/startup` with reason text and store action; normal state proceeds to login/home. |
| S3 | Language bundle integrity | Bundle URL from startup downloaded; SHA-256 mismatch → rejected (`validation_failed`); cache fallback to bundled English if unavailable. |
| S4 | `GET /api/common/v1/config` unauthenticated | 200; `data` matches `probes/common-config.json` shape: `tags[]`, `chatModes[]` (required key + prices/replyLength/sort), gem costs, `membershipBenefits`, `trackSwitchInfo`; strict parser accepts. |

## 2. Auth & account

| # | Test | Pass criteria |
|---|---|---|
| A1 | Send email code | `POST /session/submit/sendemailcode` form `{email, division:"1", loginNotice, validate}` → envelope success; OTP delivered; rate limits. |
| A2 | Email login | `POST /session/submit/emaillogin` form `{email, code, invitation?}` → `data.session` non-empty string, `data.isNewUser` boolean; client fetches user detail and persists session. |
| A3 | OAuth Google/Apple | `POST /session/submit/oauthlogin` form `{code, oauthType, redirect_uri:"", loginNotice, country?}` verifies ID token audience/signature; returns session/isNewUser. |
| A4 | Login method conflict | Existing Google account tries email (or vice versa) → `errNo=2031`, `data.{loginNotice,email,lastLoginMethod}` (`email\|google\|apple`); client shows conflict dialog and does not log in. |
| A5 | Session invalid on startup | Cached `auth.session` exists but `/api/user/detail` returns 4001 → client clears `auth.session`, ends logged out. |
| A6 | Profile update | `POST /api/user/profile/update` with any subset of `{name,gender,age,introduction,avatarUrl,language,invitationCode,completeProfileSetup}`; subsequent `GET /api/user/detail` reflects merged changes, preserves avatar when omitted. |
| A7 | Language update consistency | Response user `language` equals requested code; mismatch causes client error. |
| A8 | Account deletion | Body `{confirm:true}`; response `data.deleted == true`; local session cleared and auth state logged out. `deleted` false/missing → client error and session remains. |
| A9 | Logout | `POST /session/submit/logout` invalidates token server-side; client clears local session even if request fails; old token → 4001. |

## 3. Home, search, characters, profile

| # | Test | Pass criteria |
|---|---|---|
| H1 | Home feed page | `GET /api/home/feed` returns `{list[], cursor, hasMore, empty, activityCards[]?}`; item fields validated (`characterId,name,profile,identity,image,avatar,cover,originalImage,tags,heat,favorited,recsid,sceneQueue`); pagination via `cursor` works; `activityCards` items include `position,title,imageUrl,displayStartAt,displayEndAt,target,type,value,params,countdown,enabled,endAt`. |
| H2 | Feed cache | Client persists first page under `home.feed.firstPage` with schemaVersion/namespace/updatedAt/page; invalid cached fields rejected; cleared on account switch. |
| S1 | Search initial/load-more | `GET /api/home/search?query=` returns `{list[],sid,cursor,hasMore,empty,total}`; load-more with `sid,cursor` returns same `sid`; mismatch triggers client error; blocked query maps to code 4101018 behaviour. |
| C1 | Create character | `POST /api/character/create` body = `CreateBotFormPayload` keys (`characterId?, name, gender, age, height, identity, customIdentity, tags, profile, openingMessage, background, visibility, language, imageUrl`) returns `{characterId,status,visibility}`. Audit rejection uses `errNo=4101017` with rejected fields (`name\|identity\|tags\|profile\|openingMessage\|background`). |
| C2 | Update/delete character | `POST /api/character/update` → `{characterId,status,visibility,updateTime}`; `POST /api/character/delete {characterId}` → `{deleted}`; ownership enforced. |
| C3 | Drafts | `save {..payload}` → `{draftId,updateTime}`; `get` → `{hasDraft,draft{draftId,updateTime,...form fields}}`; `clear` → `{cleared}`. |
| C4 | Image uploads | `POST /api/character/uploadimg`, `/api/userprofile/uploadimg`, `/api/chat/persona/upload-image` multipart file part key `fileName`; `POST /api/upload/image` key `file`; responses `{imageUrl, as}` (`pass\|pending\|reject\|error`). |
| C5 | Character detail | `GET /api/character/detail?characterId=` returns all detail fields (`characterId,name,avatar,cover,originalImage,tags,profile,gender,age,height,identity,customIdentity,heat,favorited,owner,status,deleteTime,canStartConversation,unavailableReason`); `gender` values parse (`male\|female\|non_binary\|other`). |
| C6 | Favorite toggles/lists | `favorite`/`unfavorite {characterId}` → `{favorited}`; `favorite/list`, `my-list` query `cursor,pageSize` → `{list[],total,cursor,hasMore}`; item `{characterId,originalImage,name,actions,moreActions,tags,profile,heat}`; actions `edit\|delete`. |
| C7 | Character report | `POST /api/character/report {characterId,reason,content}` → `{reported}`; reasons `sexual\|violence\|political\|copyright\|minor\|other`. |
| P1 | Daily config & claims | `GET /api/user/config` returns daily check-in enabled; `POST /api/user/daily-checkin/claim` → `{success,dailyCheckin,gems,redGems,blueGems}`; `POST /api/user/daily-task/claim {taskId}` → `{taskId,status,granted,rewardSapphire,blueExpireDays}`; client updates AuthUser snapshots. |

## 4. Chat & messages

| # | Test | Pass criteria |
|---|---|---|
| CH1 | Chat start/detail/list | `POST /api/chat/start {characterId,createNew}` → `{chatId,characterId,isNew}`; `GET /api/chat/detail?chatId=` returns detail fields from `chat.md` §2.2; `GET /api/chat/list?pageSize&cursor` → `{conversations[],hasMore}` with item fields from §2.1. |
| CH2 | Pin/delete/reset/mode | `pin {chatId,pinned}` → `{chatId,isPinned,pinCount,pinLimit}`; `delete {chatId}` → `{chatId,deleted}`; `reset {chatId}` returns session detail; `mode/select {mode}` returns `{chatMode{current,visible}}`. |
| CH3 | Completion SSE | `POST /api/message/completion-stream {chatId,content,clientRequestId,isRetry,inspirationId?,selectedMessageId?}` emits valid `message_stream_start/delta*/complete` (or fail with `errNo,errMsg,message{messageId,canRetry}`); complete contains `message` (full fields), `stats`, optional `gems`, `actions`, `clientTrackActions`, `intimacyLevelUpActions`, `appendedMessages`, `duplicate`. |
| CH4 | Continue/retry/regenerate SSE | `continue-stream {chatId,clientRequestId,selectedMessageId?}`, `retry-stream {chatId,clientRequestId}`, `regenerate-stream {messageId,candidateIndex}` emit matching event families; regenerate complete stores candidate and updates `nextCandidateIndex`; duplicate requests replay safely with `duplicate`. |
| CH5 | Inner thought SSE | `inner-thought/unlock {messageId,selectedMessageId?}` emits `inner_thought_stream_start/delta*/complete` containing updated `message`/innerThought + `innerThoughtFreeRemaining/Total` + stats; fail has `messageId,errNo,errMsg`. |
| CH6 | History/search/edit/delete | History query `chatId,cursor,pageSize,direction,anchorMessageId` returns `{messages,hasMore}`; `around` requires positive anchor and no cursor; search returns `{messages[{messageId,createTime,talkerType,content}],nextCursor,hasMore}`; edit returns updated message; delete returns `{deleted}`. |
| CH7 | Enter actions & inspiration | `enter-actions {chatId}` → `{chatId,actions[{type,amount,messageCostGems,gems}]}`; `inspiration/generate {chatId,clientRequestId,selectedMessageId?}` → `{items (exactly 3: inspirationId, content), batchId, inspirationFreeRemaining, inspirationFreeTotal}`. |
| CH8 | Intimacy | `intimacy/detail?chatId=` returns detail shape (`levels[]`, `stages[]`, progress); `intimacy/open-gift {chatId,completedLevel}` → `{giftType,chatId,completedLevel,gemsAmount,whisper}`; streaming stats/intimacy actions update UI. |
| CH9 | Memory config | `memory/config/detail?chatId=` returns `{enabled,maxTokens,usageTokens,chatMode,globalPolicy{applyAll},limits{min,max,step},price{base,memory,total}}`; preview `{chatId,maxTokens}` → `price`; save `{chatId,enabled,maxTokens,globalPolicy,applyAll}` persists. |
| CH10 | Custom memory | detail `?chatId=` → `{content,effectiveLimit}`; save `{chatId,content}`; errors `4101021` content audit rejected, `4101022` membership required, `4101001` chat not found; failure details `data.ta`. |
| CH11 | Memory reels | list `?chatId,cursor,pageSize` → `{memoryReels[],cursor,hasMore}` summary fields; detail `?memoryReelId=` → `{videoUrl,coverUrl,memoryReelId,memoryReelFreeRemaining,memoryReelFreeTotal,state/status}`; unlock/retry `{memoryReelId}` → `{memoryReelId,billingMode,memoryReelFreeRemaining,memoryReelFreeTotal}`. |
| CH12 | Personas | list → `{personas[{personaId,name,age,gender,about,avatarUrl,isDefault}],createLimit}`; save request keys `{personaId?,name,age,gender,about,avatarUrl,isDefault}`; select `{chatId,personaId}` → `{chatId,selectedPersonaId}`; delete → `{deleted}`; wire error codes per `chat.md` §2.6. |
| CH13 | Chat report | `POST /api/report {targetType,targetId,reason,detail}` → `data.reported` required; missing → client error. |
| CH14 | Stream error behaviour | JSON error response on SSE endpoints (e.g., 4001 or business code) parsed as business error; malformed SSE/unknown event type → `network-unexpected-response` type failure shown as retryable error. |

## 5. Payments & membership

| # | Test | Pass criteria |
|---|---|---|
| P1 | Gem catalog | `GET /api/payment/products?countryCode=` → `{items: GemsProduct[], discountPercent}`; fields include `productId, platformProductId, baseGems/gemsAmount, bonusGems, price..., discountPercent, isFirstPurchaseOffer, isBestValue, sort, thirdPartyOption`. |
| P2 | Subscription catalog | `GET /api/payment/subscription/products?bundleId&countryCode` → `{items: MembershipProduct[]}` with fields from `payments.md` §3.1. |
| P3 | IAP order create | `POST /api/payment/order/create {productId,clientRequestId,countryCode}` → `{orderId, productId, platformProductId, iapId, payInfo{obfuscatedAccountId,obfuscatedProfileId}, payChannel, createTime}`; idempotent per `(user, clientRequestId)`. |
| P4 | Receipt verify (paywall) | Google body `{orderId,productId,purchaseToken,packageName,googleOrderId}` / Apple `{orderId,receipt,payload,transactionId}` → `{orderId,productId,orderStatus,status,deliverStatus}`; delivered only once per transaction; polling status reaches delivered. |
| P5 | Membership create/change | `POST /api/membership/order/create` → `{statusCheckMode,orderId,productId,platformProductId,iapId,payInfo{platformProductId,appAccountToken,obfuscatedAccountId,obfuscatedProfileId,replacementMode},payChannel,createTime}`; `/api/membership/change` → change-operation fields incl. `changeRequestId,changeType,effectivePolicy,pendingEffectiveTime,currentPlan/currentBillingCycle,targetPlan/targetBillingCycle`. |
| P6 | Membership verify/status | Google body `{purchaseToken,packageName,googleOrderId,obfuscatedAccountId,obfuscatedProfileId,productId}` / Apple `{receipt,payload,transactionId}` (plus `orderId`/`changeRequestId` if applicable) → `{accepted,orderId,changeRequestId,status}`; `GET /api/payment/order/status?orderId=` → `{orderStatus,status}` with states `pending\|paid_pending_delivery\|delivering\|delivered\|refunded\|failed\|closed`; `AuthUser.membership` updates (`tier/provider/billingCycle/expireTime/autoRenew/pendingChange`). |
| P7 | Web payment (Stripe) | `POST /api/web/payment/order/create {source:"app_third",appType:"wap",os:"web",productId,clientRequestId,returnUrl,failUrl,countryCode}` → `{orderId,productId,checkOutUrl,status,orderStatus,payChannel,currencyType,payPriceMicro,createTime}` with https checkout URL on allowed origin; `GET /api/web/payment/order/status?orderId&os=web` → `{status,orderStatus}`; deep link return with `orderId` resolves; webhook transitions to delivered. |

## 6. Engagement & settings

| # | Test | Pass criteria |
|---|---|---|
| E1 | Invitation detail/redeem | `GET /api/invitation/detail` → `{status,countdownSeconds,inviteCard{invitationCode,inviterRewardGems,todayRewardedCount,todayRewardLimit},redeemCard{...},redeemedInvitationCode?}`; `POST /api/invitation/redeem {invitationCode}` → `{receivedGems,redGemsBalanceAfter}`; errors 4105003–4105007 for expired/ineligible/alreadyUsed/self/invalid (mapping per l10n order). |
| E2 | Notifications | summary `{unreadCount, latest{summary,publishTime}?}`; list `{items[{recipientId,notificationType,title,summary,publishTime,isRead}],cursor}`; detail `{notificationType,title,contentMarkdown,publishTime,cta{type,text,target,params}}` with types `product_update\|event_promotion\|announcement`, CTA `none\|go_to_feature\|open_link`; not found code `notification-recipient-not-found`; preference update `{category,enabled}` returns object. |
| E3 | Push installation/pending routes | `POST /api/notification/installation/sync {fid,registrationToken,permissionState}` (`authorized\|denied\|notDetermined\|unknown`); `unbind {fid}`; push data route `system_notification_detail` + `recipientId` persists/navigates pending route with entry sources `initial\|opened`. |
| E4 | Survey | `POST /api/survey/check {countryCode?}` → `{show,invite{title,description,acceptText,declineText}?,survey{questions[{id,type,style,title,subtitle,options[{id,text}]}],navigation{nextText,submitText}}?}`; submit `{answers:[{questionId,answerId}]}` → data object; action `{action}` accepted. |
| E5 | Feedback | Upload screenshot `POST /api/upload/image` multipart `file` → `{imageUrl}`; submit `{description,screenshotUrls}` → `{feedbackId}` string; codes 4000/4001/5000 mapped. |
| E6 | Hybrid & deep links | `GET https://www.whispy.ai/events/static/pageMap.json` schema accepted; `/activity/:pageId` loads; JS bridge GET/POST with sanitised headers (`x-forwarded-*`/`proxy-*` stripped, `x-session`/cookie/authorization only if consistent); native navigation allow-list enforced. |
| E7 | Attribution | `POST /api/track/report` accepts fields `actionName,actionTime,osVersion,afId,appInstanceId,anonId,firebaseId,gaid/gaId,idfa,idfv,extraFields`; failures never block UI. |

## 7. Suggested automated fixtures

- Use `90-appendix/probes/startup.json` and `common-config.json` as golden snapshots for config mappers.
- For every mapper in `chat.md` §2, build JSON fixtures with minimum required fields and assert round-trip; error fixtures for missing `data`, wrong types, unknown enums, and business codes (`2031`, `4001`, `4101017`, `4101018`, `4101021`, `4101022`, `4101023`, `4101001`, `4105003`–`4105007`).
- SSE fixtures: split each event family across arbitrary chunk boundaries (mid-JSON, mid-`\n\n`, `\r\n`), assert parser emits exact typed events and fails on unknown `type` / incomplete stream.
- Contract tests: run the client's `BaseService` against a mock HTTP server implementing these checks, then against the rebuilt backend.
