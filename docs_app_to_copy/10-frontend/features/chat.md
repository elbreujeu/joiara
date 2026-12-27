# Feature Deep-Dive — Chat (conversations, messages, personas, memory, reels, intimacy)

Scope: `features/chat/**` — chat list, formal chat screen, streaming send/continue/retry/regenerate, inner thought, inspiration, chat modes, enter actions, intimacy, memory config, custom memory, memory reels, chat personas, reports, local caches.

Sources: `features/chat/**` (domain/data/application/presentation), `core/network/sse_parser.dart`. `[code]` unless tagged otherwise. Endpoint transport basics are in `../10-frontend/networking.md`; the SSE event catalogue is in `../20-backend/realtime-and-streaming.md`.

---

## 1. Screens and routes

| Route | Page | Purpose |
|---|---|---|
| `/chat` (shell tab) | `chat_list_page.dart` | Conversation tabs: paginated list, pin/delete, search entry, new chat, last-message preview, character summary, empty/error states, pagination. |
| `/chat/conversations/:chatId` | `formal_chat_page.dart` | Conversation UI: messages with candidates/branching, streaming bubbles, failed-message retry, edit/delete/report, opening message, inner-thought entries, memory-reel message cards, intimacy entry/reward overlay, mode picker, inspiration sheet, composer, history pagination, scroll restoration. Extra route args (`source`, `characterName`, `createdAt`, `characterId`) accepted from create/entry flows. |
| `/chat/conversations/:chatId/search` | `chat_message_search_page.dart` | In-conversation message search (`/api/message/search`), jump to message result. |
| `/chat/conversations/:chatId/memory` | `chat_memory_settings_page.dart` | Memory config: enable/disable, max tokens slider/limits, preview cost/usage, global policy apply-all, save. |
| `/chat/conversations/:chatId/memory/about` | memory explainer/about page `[inferred]` | Static explanation of memory feature. |
| `/chat/conversations/:chatId/custom-memory` | `custom_memory_page.dart` | Edit custom memory (`content`) with character limit, audit errors, membership gate. |
| `/chat/conversations/:chatId/intimacy` | `chat_intimacy_detail_page.dart` | Intimacy levels/stages, progress, rewards/gifts, whispers/report. |
| `/chat/memory-reels?chatId=` | `memory_reel_list_page.dart` | Per-chat memory reel list, generating/ready/failed states, unlock/retry, pull/paginate. |
| `/chat/memory-reels/:memoryReelId` | `memory_reel_viewer_page.dart` | Playback of unlocked memory reel (`videoUrl`, `coverUrl`), generated animation while processing. |
| `/chat/system-notifications` (+ `/:recipientId`) | notification feature pages | Official notification list/detail (see `engagement.md`). |

Widgets of note: `message_input.dart`, `action_markup_text.dart` (renders action markup/links in assistant text), `formal_chat_inner_thought_entry.dart`, `formal_chat_intimacy_entry.dart`, `formal_chat_message_report_sheet.dart`, `chat_intimacy_gift_dialogs.dart`, `chat_intimacy_reward_overlay.dart`, `memory_reel_generating_animation.dart`, `chat_text_editing_controller.dart`, `chat_search_text.dart`.

---

## 2. Models (wire shapes)

### 2.1 Conversation tab (`chat_tab_mapper.dart` + cache store)

List response: `data: {conversations: [...], hasMore: bool}`. Client validates `hasMore`; list items must be valid. Item fields:

| Field | Type | Notes |
|---|---|---|
| `chatId` | id | |
| `characterId` | id | |
| `createdAt` | int/string | timestamp |
| `character` | object | `{characterId, name, avatar, cover, originalImage}` |
| `originalImage` | string? | legacy/top-level alias for character original image (cache includes it) |
| `lastMessage` | object? | `{messageId, talkerType, msgType, content, createTime}` |
| `intimacy` | int? | intimacy value/level |
| `intimacyLevel` | int? (positive) | cache also stores `intimacyLevel` |
| `intimacyStage` | string | stage key |
| `roundCount` | int | conversation rounds |
| `firstUserMessageTime` | timestamp? | optional |
| `canSend` | bool | can send message |
| `unavailableReason` | string? | wire values include `character_deleted`, `character_unavailable` (mapped by `ChatUnavailableReason.fromCode`); empty = available |
| `cursor` | string | per-item cursor |
| `isPinned` | bool | pinned state |
| `source` | string? | list item source (cache stores) |

- Pin response: `{chatId, isPinned, pinCount, pinLimit}` (client tracks pin limit and error per chat).
- Delete response: `{chatId, deleted}`.

### 2.2 Chat session detail (`detailSessionFromResponse`)

`data` fields:
- `messages` (array of messages, see §2.3)
- `chatId`, `characterId`, `createdAt`
- `character` (`FormalChatCharacter`: `characterId, name, avatar, profile, cover, originalImage`)
- `intimacy`, `intimacyLevel` (optional positive int), `intimacyStage`, `intimacyProgress`, `roundCount`, `firstUserMessageTime`
- `canSend` (bool), `unavailableReason` (string)
- `chatMode` (`{current, visible}` — `_chatModeFrom`)
- `memory` (`{visible, enabled}`)
- `memoryReel` (`{visible}`)
- `selectedPersona` (`{personaId, name, avatarUrl}`) or null

### 2.3 Message (`_messageFrom`)

| Field | Type | Notes |
|---|---|---|
| `messageId` | id | |
| `talkerType` | string | `user` \| `assistant` (search mapper enumerates these) |
| `msgType` | string | e.g. text, `memory_reel` (special payload branch) |
| `content` | string | Markdown/action markup rendered by `ActionMarkupText` |
| `createTime` | timestamp | |
| `cursor` | string | history cursor; may be unavailable/empty for some messages |
| `isOpening` | bool | opening message flag |
| `canRetry`, `canEdit`, `canDelete`, `canReport`, `canRegenerate` | bool | capability flags |
| `nextCandidateIndex` | int | next candidate index for regeneration |
| `candidates` | array | `{selectedMessageId, candidateIndex, content, createTime, innerThought}` |
| `innerThought` | object? | `{style, title, subTitle, unlockStatus, content}` |
| `memoryReel` | object? | `{memoryReelId, milestoneRound, status}` (required when `msgType == memory_reel`; identity consistency validated) |
| `clientRequestId` | string? | echoed for idempotency/pending mapping |
| local flags | `isStreaming`, `isFailed` | client-side only |

History response: `data: {messages: [...], hasMore: bool}` (mapper can parse history messages with/without candidates).

Search response: `data: {messages: [{messageId, createTime, talkerType, content}], nextCursor, hasMore}`.

### 2.4 Streaming stats, actions and drafts

- `FormalChatStats`: `intimacy`, `intimacyLevel?`, `intimacyStage`, `intimacyProgress`, `roundCount`, `firstUserMessageTime`.
- `FormalChatAction`: `type`, `amount`, `messageCostGems`, `gems` (enter-actions item and stream actions; text `intimacy_level_up` / `client_track` types in stream actions).
- `intimacyLevelUpActions`: `type: "intimacy_level_up"`, `rewardType`, `completedLevel`, `basicRewardGems`, `hasGift` (bool-like), etc.
- `clientTrackActions`: `type: "client_track"`, `channel`, `eventName`.
- `FormalChatStreamFailedMessage`: `{messageId, canRetry}`.

### 2.5 Inspiration, memory config, custom memory, reels, intimacy, personas

| Model | Fields |
|---|---|
| **Inspiration result** (`/api/chat/inspiration/generate`) | `items` (must contain **exactly 3** items `{inspirationId, content}`), `batchId`, `inspirationFreeRemaining`, `inspirationFreeTotal`. |
| **Enter actions** (`/api/chat/enter-actions`) | `chatId`, `actions[]` (each `{type, amount, messageCostGems, gems}`). |
| **Memory config** (`/api/chat/memory/config/detail`) | `enabled`, `maxTokens`, `usageTokens`, `chatMode`, `globalPolicy{applyAll}`, `limits{min,max,step}`, `price{base,memory,total}`. Preview response `{price{base,memory,total}}`. Save body `{chatId, enabled, maxTokens, globalPolicy, applyAll}` (globalPolicy sent as value `[unknown]` shape — pass through server input; `applyAll` bool). |
| **Custom memory** (`/detail`) | `content` (string), `effectiveLimit` (int). Save body `{chatId, content}`. Limits enforced client-side from `effectiveLimit`/membership (message `Custom Memory can contain at most N characters.`). |
| **Memory reel list** (`/list`) | `memoryReels[]`, `cursor`, `hasMore`; summary item `{memoryReelId, chatId, milestoneRound, coverUrl, characterName, durationMillis, publishedTime, status}`. |
| **Memory reel detail** (`/detail`) | `videoUrl`, `coverUrl`, `memoryReelId`, `memoryReelFreeRemaining`, `memoryReelFreeTotal`, state/status nested (`state/status` parsed by `_requiredMemoryReelDetailState`); ready state requires playback URLs (`Ready Memory Reel detail response missing playback URLs.`). |
| **Memory reel mutations** (`unlock`, `retry`) | `{memoryReelId, billingMode, memoryReelFreeRemaining, memoryReelFreeTotal}`. |
| **Intimacy detail** (`/intimacy/detail`) | `chatId`, `intimacy`, `currentLevel`, `currentStage`, `intimacyProgress`, `nextLevelIntimacyDelta`, `roundCount`, `firstUserMessageTime`, `stages[{stage, startLevel, endLevel, current, completed}]`, `levels[{level, stage, completed, completeIntimacy, basicRewardGems, hasGift, giftOpened, giftType, gemsAmount, whisper}]`. |
| **Intimacy gift open** (`/intimacy/open-gift`) | `{chatId, completedLevel, giftType, gemsAmount, whisper}`; whisper report result model `{chatId, completedLevel, reported}`. |
| **Persona** (`/persona/list`) | `data: {personas: [...], createLimit: int}`; persona `{personaId, name, age, gender, about, avatarUrl, isDefault}`. Save request `{personaId?, name, age, gender, about, avatarUrl, isDefault}`. Select response `{chatId, selectedPersonaId}`. Delete response `{deleted}`. Avatar upload response `{imageUrl\|avatarUrl, as}`. Gender wire `male\|female\|non_binary` (unsupported → error). Validation failures: `persona-name-required`, `persona-name-too-long`, `persona-about-too-long`, `persona-avatar-type` (`.jpg/.jpeg/.png`), `persona-avatar-too-small`, `persona-avatar-too-large`. |
| **Chat report** (`/api/report`) | Request `{targetType, targetId, reason, detail}`; response `data.reported` required; target types include `whisper` (e.g. intimacy whisper report) and message targets (see `ChatReportTargetType`). |

### 2.6 Failure codes

| Domain | Codes / messages |
|---|---|
| Persona wire failure codes (`ChatPersonaFailureCode.fromWireCode`) | `4000` invalid request, `4001` auth expired, `4101001` chat not found, `4101021` persona content audit rejected, `4101022` membership required, `4101023` benefit limit reached, `5000` system error, `5001` downstream error, else `persona-api-error`. Duplicate name detection: code `4000` + message heuristic (`duplicate`, `already exists`, `already in use`, words `name`/`persona`) → `persona-name-duplicate`. |
| Custom memory (`CustomMemoryMapper`) | `4000` invalid, `4001` auth expired, `4101001` chat not found, `4101021` content audit rejected, `4101022` membership required, `5000` system error, `5001` downstream error. Safe messages: `"Please revise the Custom Memory content and try again."`, `"A membership upgrade is required to edit Custom Memory."`, `"This conversation is no longer available."`, `"Custom Memory request failed. Please try again."` Issues parsed from `data.ta` (list of audit details). |
| Chat stream errors | `errNo`/`errMsg` in fail events; `network-timeout`, `network-unexpected-response` from repository `_mapStreamErrors`; client messages `"Inner thought request was cancelled."`, `"Inner thought stream ended before completion."`, `"Inner thought unlock failed."` |

---

## 3. Chat list (`ChatTabListNotifier` / `ChatTabListState`)

- State fields: `conversations`, `isInitialLoading`, `isRefreshing`, `isLoadingMore`, `hasLoadedInitialPage`, `hasMore`, `nextCursor`, `initialErrorCode`, `refreshErrorCode`, `loadMoreErrorCode`, `deletingChatId`, `deleteErrorCode`, `submittingPinChatIds`, `pinCount`, `pinLimit`, `pinErrorCode`, `pinErrorChatId`, `remoteSnapshotTrusted`, `lastRemoteFetchedAt`.
- Methods: `load({preferRemoteSnapshot, preserveLoadedWindow})`, `loadMore()`, `setConversationPinned(chatId, pinned)`, `deleteConversation(chatId)`, `clearPinError()`, `removeConversationLocally(chatId)`, `removeConversationsByCharacterId(characterId)`, `upsertConversationFromSession(session)`.
- First-page cache: MMKV `chat.list.firstPage` (`AppCacheKey.chatListFirstPage`) envelope `{schemaVersion, namespace, updatedAt, page}`, page `{conversations, hasMore}`; nested item/lastMessage/character JSON as in §2.1. Cleared on user-scoped cleanup (`chat` scope) and identity changes.
- Error behaviour: initial/refresh/load-more errors stored as error codes; pin failure carries `pinErrorChatId`; delete failure keeps `deleted` false; optimistic updates revert on failure. `[code]`/`[inferred]`
- Server-side create/delete handling: after `/api/chat/start` returns chatId, list can be updated via `upsertConversationFromSession`; deleting a character removes its conversations locally.

---

## 4. Formal chat state & flows (`FormalChatNotifier` / `FormalChatState`)

### 4.1 State structure

`FormalChatState` contains `[code]`:
- `status`, `session` (detail + messages), `readingWindow` (messages + generation + before/after load states), `locationToken`, `locationMessageId`, `readingPositionRestoreToken`, `scrollToLatestToken`, `latestRestoreInProgress`, `latestRestoreFailureCode`, `enterFailureCode`, `enterFailureMessage`;
- history: `historyStatus`, `historyAutoLoadSuspended`, `historyGeneration`, `historyFailureCode`, `historyFailureMessage`;
- streaming: `streamStatus`, `streamDraft`, `streamFailureCode`, `streamFailureMessage`, `pendingUserMessageId`, `continueRequestId`, `continueAccepted`, `continueOutcome`, `suppressedRetryableMessageIds`, `retryClientRequestIds`, `retrySelectedMessageIds`, candidate selections (`candidates`/`selectedCandidate` — see `copyWith` names);
- nested state objects: `FormalChatRegenerationState` (`status, targetMessageId, candidateIndex, streamDraft, paidPromptRequired, recoverable, failureCode, failureMessage`), `FormalChatInnerThoughtState` (`status, loadingCopy, streamContent, failureCode, failureMessage`), `FormalChatInspirationState` (`status, items, batchId, clientRequestId, paidPromptRequired, paidGenerationConsumed, failureCode, failureMessage`), `_FormalChatReadingWindow`, `_FormalChatPendingIntimacyReward` (`action, targetStage, usesFallbackTransitionCopy, stageTransitionSkipped, giftStatus, giftOpenResult, giftFailureCode, giftFailureMessage`), prepared location object.

### 4.2 Notifier responsibilities (method names) `[code]` `formal_chat_notifier.dart`

- Lifecycle: `open(chatId, ...)`, `openForPageEntry`, `restoreLatest`, `resetChat`, `startNewChat`, `selectChatMode(mode)`.
- Sending: `sendMessage(content, ...)`, `sendInspirationReply(inspirationId, ...)`, `retryMessage`, `continueChat`, `canSendMessage`, `canContinue`, `regenerateMessage(messageId, candidateIndex)`, `canRegenerateMessage`.
- Message ops: `editMessage`, `deleteMessage`, `reportMessage`, `reportInnerThought`.
- History: `loadOlderMessages`, `prepareSearchLocation`, `cancelSearchLocation`, `commitSearchLocation`, `completeSearchLocation`.
- Recovery: `recoverPendingStreamOnResume`, `recoverPendingContinueOnResume`, `recoverPendingRegenerationOnResume`, `recoverPendingInspirationOnResume`, `retryClientRequestIds`/`retrySelectedMessageIds` (retry idempotency), `suppressedRetryableMessageIds` (hide duplicates after user cancels).
- Inspiration/inner thought: `generateInspiration({allowPaid, dontRemindAgain})`, `unlockInnerThought(messageId, ...)`, `isInnerThoughtGenerationInProgress`, `dismissInspirationPaidPrompt`, `dismissRegenerationPaidPrompt`.
- Intimacy: `openPendingIntimacyGift`, `dismissPendingIntimacyReward`, `skipPendingStageTransition`.
- Memory: `updateMemoryEnabled`.
- Personas/search: `reconcilePersonaDetail`, etc.

`ChatSendCoordinator` (`chat_send_coordinator.dart`) serialises concurrent send/continue/retry submissions (`submit`, `reconcile`, `didStart`) and tracks optimistic user messages (`pendingUserMessageId`, `clientRequestId`) so streams reconcile with server-returned messages.

Local stores (all MMKV `AppCacheKey`s, see `data-models.md` §7): formal chat draft, candidate selection, grant actions shown, pay-prompt skipped users for inspiration/regeneration/inner-thought/memory-reel, viewed-user flags, memory-reel analytics.

### 4.3 Sending flow (normal completion)

```mermaid
sequenceDiagram
    participant U as User
    participant N as FormalChatNotifier
    participant R as FormalChatRepository
    participant S as api.whispy.ai

    U->>N: sendMessage(content)
    N->>N: guard canSend, mode limits, build clientRequestId (UUID)
    N->>N: state: streamStatus=streaming, draft clear, optimistic pending user message
    N->>R: sendMessage(chatId, content, clientRequestId, isRetry=false, inspirationId?, selectedMessageId?)
    R->>S: POST /api/message/completion-stream (JSON)
    S-->>R: SSE: message_stream_start {clientRequestId, sendMessageId, message}
    S-->>R: SSE: message_stream_delta {index, content} (repeated)
    S-->>R: SSE: message_stream_complete {duplicate?, clientRequestId, sendMessageId, message, stats, gems, actions, appendedMessages}
    R-->>N: typed events (FormalChatStreamStart/Delta/Complete/Fail)
    N->>N: update session messages, stats/intimacy, wallet gems, pay prompts, analytics actions
    N-->>U: final message + any intimacy reward overlay/gift prompt
```

Key behaviours:
- **Idempotency:** `clientRequestId` is reused for retry (`retryClientRequestIds`) and for continue (`continueRequestId`); `selectedMessageId`/`selectedCandidate` drive branching/candidate regeneration.
- **Duplicate completion:** if `duplicate` is true in start/complete/fail, the stream represents replay of an already-processed request; client reconciles message rather than appending twice. `[code]` (field + handling intent)
- **Fail event:** includes `errNo`, `errMsg`, optional failed message `{messageId, canRetry}`; state sets `streamFailureCode/Message`, shows retry UI; user cancellation suppresses retry via `suppressedRetryableMessageIds`.
- **Stats:** completion `stats` update session intimacy/stage/progress/roundCount/firstUserMessageTime; optional int `gems` is passed to wallet/pay logic (wallet source `chatStream`); `intimacyLevelUpActions` trigger reward overlay/gift prompts (`pendingIntimacyReward`); `clientTrackActions` forwarded to analytics; `appendedMessages` inserted (e.g., memory-reel message or opening additions).
- **Inspiration reply:** `sendInspirationReply(inspirationId)` sends completion-stream with `inspirationId`; paid generation path (`allowPaid`, `dontRemindAgain`) may show paid-prompt suppression stored per user.
- **Stream recovery on resume:** if app backgrounds mid-stream, notifier can recover pending stream/continue/regeneration via stored request ids when resumed (state flags `recoverable`, `continueAccepted`, etc.). `[code]` (recovery methods exist)

### 4.4 Regenerate, continue, inner-thought, inspiration, memory reels (client-side)

- **Regenerate (`/api/message/regenerate-stream`)**: body `{messageId, candidateIndex}`; SSE regeneration events (`regeneration_stream_*`); on complete stores candidate into message's `candidates`, updates `nextCandidateIndex`, selection; may require paid prompt (`paidPromptRequired`, skipped-users cache). Regeneration state keeps target message/candidate + draft content + recoverable flag.
- **Continue (`/api/message/continue-stream`)**: only when `canContinue` (message capabilities/state); body `{chatId, clientRequestId, selectedMessageId?}`; SSE continuation events (`message_stream_*`); tracks `continueRequestId`, `continueAccepted`, `continueOutcome`.
- **Inner thought unlock (`/api/chat/inner-thought/unlock`, SSE)**: body `{messageId, selectedMessageId?}`; events `inner_thought_stream_start/delta/complete/fail`; completion contains updated `message` or `innerThought{unlockStatus, content}`, free counters `innerThoughtFreeRemaining/Total`, stats; updates message's innerThought and free entitlements (`AuthNotifier.update...`). `style`/`title`/`subTitle`/`unlockStatus`/`content` from message model.
- **Inspiration (`/api/chat/inspiration/generate`, JSON)**: body `{chatId, clientRequestId, selectedMessageId?}`; requires exactly 3 `items`; stores `batchId`/`clientRequestId`; `paidPromptRequired`/`paidGenerationConsumed` control paid confirmation; `dontRemindAgain` stored in `formalChat.inspirationPayPromptSkippedUsers`; free counters from user entitlements/response.
- **Memory reels**: list/detail screens use `MemoryReelListNotifier` (`loadMore`, `refresh`, `open`, `retry`), state `{memoryReels, cursor, hasMore, status, isLoadingMore, failureCode, failureMessage}`. App shell polls pending memory reels globally (`_pollPendingMemoryReels`) and enqueues completion banners; tapping opens `/chat/memory-reels/:memoryReelId`. Unlock/retry calls mutation endpoints; generated reels may send a `memory_reel` message in chat with payload `{memoryReelId, milestoneRound, status}`. `[code]` (polling in `app_shell.dart`; exact worker semantics server-side `[unknown]`).

### 4.5 Intimacy

- Intimacy entry in chat shows current level/stage/progress; detail page shows stages/levels with rewards and gifts.
- On stream stats crossing a level, `intimacy_level_up` actions can carry `basicRewardGems`, `hasGift`, `completedLevel`; UI shows reward overlay; if `hasGift`, a gift prompt calls `openIntimacyGift(chatId, completedLevel)` → `{giftType, gemsAmount, whisper}` and may display whisper; gift is idempotent per completion (server tracks opened gift).
- Whispers can be reported (targetType `whisper` via `/api/report`).

### 4.6 Message history, search and edit/delete

- `loadOlderMessages()` uses `GET /api/message/history` with cursor/direction and `anchorMessageId` for jumps from search; `search_page` jumps via `prepareSearchLocation/commitSearchLocation/completeSearchLocation`; errors populate `historyFailureCode/Message`; auto-load suspended near search location (`historyAutoLoadSuspended`).
- Edit (`editMessage`): `POST /api/message/edit {messageId, selectedMessageId?, content}` → response parsed via `editedMessageFromResponse`; updates local message.
- Delete (`deleteMessage`): `POST /api/message/delete {messageId, selectedMessageId?}` → `{deleted}`; removes/updates local messages and reading window.

---

## 5. Chat personas (`chat_persona_list_notifier`, editor notifiers)

- `ChatPersonaListNotifier`: `refresh()`, `deletePersona(personaId)`, state `{personas, createLimit, status, isRefreshing, deletingPersonaIds, failure}`; failures mapped from wire codes (see §2.6).
- Editor notifier (`chat_persona_editor_notifier.dart` / state): fields personaId, name, age, gender, about, avatarUrl, isDefault; validation (`ChatPersonaValidation`); save calls `/api/chat/persona/save`; avatar upload via `/api/chat/persona/upload-image` (statuses pass/pending/reject/error); selection service calls `/api/chat/persona/select {chatId, personaId}` and updates chat detail's `selectedPersona`.
- Persona creation limit from `createLimit`; membership/business errors from wire codes (4101022 membership required, 4101023 benefit limit reached).

---

## 6. Custom memory & memory config

- `CustomMemoryNotifier`: `load({forceRefresh, silent})`, `save()`, `updateDraft(text)`; state `{draft, loadStatus, saveStatus, serverSnapshot}`. Client-side checks: not saving twice; loaded; length ≤ effective limit / membership limit; maps audit rejection to `CustomMemoryException(code, safeMessage, audits)`; displays field errors from `data.ta`.
- `ChatMemoryConfigNotifier` state (`ChatMemoryConfigState`): `config`, `draftEnabled`, `draftMaxTokens`, `draftApplyAll`, `preview`, `previewMaxTokens`, `previewStatus`, `previewFailureCode`, `previewFailureMessage`, `saveStatus`, `saveFailureCode`, `saveFailureMessage`, `status`, `failureCode`, `failureMessage`. Actions call detail/preview/save endpoints; `globalPolicy` + `applyAll` sent on save.

---

## 7. API contract summary

All endpoints are listed with source functions in `../20-backend/endpoint-index.md` §5; the requests/responses are in §2 above. Transport notes: every JSON POST map includes common params; SSE endpoints return event streams parsed by `SseFrameParser`; SSE failure before stream is a JSON business error; stream request/response events are specified in `../20-backend/realtime-and-streaming.md`.

**Server implementation priorities**

1. Enforce chat ownership and character availability; return `canSend=false` + `unavailableReason` for deleted/unavailable characters.
2. Implement `clientRequestId` idempotency for send/continue/retry/inspiration and gift-open; replay duplicate results with `duplicate=true` where appropriate.
3. Resolve message capabilities (`canRetry`, `canEdit`, `canDelete`, `canReport`, `canRegenerate`) and candidate state (`candidates`, `selectedMessageId`, `nextCandidateIndex`) consistently; emit matching `message` objects in stream events.
4. Emit SSE events exactly as named in the realtime doc with stable incremental `index`; always end with complete or fail; maintain stats/gems/actions fields.
5. Persona and custom-memory validation must return the documented business codes/messages; error details (`data.ta`) for audit issues.
6. Memory config: enforce min/max/step limits and compute preview price; support `applyAll`.
7. Memory reels: asynchronous generation with list/detail status polling and idempotent unlock/retry billing.
