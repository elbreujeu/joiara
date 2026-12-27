# Realtime & Streaming — Chat SSE Protocol

Five endpoints use `BaseService.postSse` and return Server-Sent Events:

| Endpoint | Client mapper | Event `type` family |
|---|---|---|
| `POST /api/message/completion-stream` | `FormalChatMapper.streamEventFromSseEvent` | `message_stream_*` |
| `POST /api/message/continue-stream` | `FormalChatMapper.continueEventFromSseEvent` | `message_stream_*` |
| `POST /api/message/retry-stream` | `FormalChatMapper.streamEventFromSseEvent` (same as completion; retry reuses `chatId` + `clientRequestId`) | `message_stream_*` |
| `POST /api/message/regenerate-stream` | `FormalChatMapper.regenerationEventFromSseEvent` | `regeneration_stream_*` |
| `POST /api/chat/inner-thought/unlock` | `FormalChatMapper.innerThoughtStreamEventFromSseEvent` | `inner_thought_stream_*` |

All facts in this document are from `features/chat/data/formal_chat_mapper.dart`, `formal_chat_remote_datasource.dart`, `formal_chat_models.dart`, `features/chat/data/formal_chat_repository_impl.dart` and `core/network/sse_parser.dart`. `[code]` unless tagged otherwise.

---

## 1. Transport and framing

- Request: `POST` with JSON body (common params merged) and normal session cookie. `Content-Type: application/json`.
- Success response: an SSE stream. Client parser classifies the first bytes:
  - SSE prefix → parse frames delimited by blank lines (accepts `\r\n` and `\n`, normalises `\r\n` to `\n`);
  - JSON prefix (`{` or `[`) → treated as a non-stream business error (see §5).
- Frame fields supported: `id:`, `event:`, `data:` (multiple `data:` lines concatenated with `\n`). The client ignores comments (`: ...` / heartbeat) and unknown fields.
- Event JSON: the JSON object inside `data:` carries a string field **`type`** that determines the event shape. `event:` and `id:` are not required for dispatch (the mapper switches on `data.type`); `[inferred]` from mapper code.
- Logging strings in `SseFrameParser`: `POST_SSE stream classified as SSE/JSON prefix=...`, `POST_SSE event #... event=... id=... data=...`, `POST_SSE complete event #... full_data`, `POST_SSE stream completed events=...`. Full data is logged only for `type == message_stream_complete`.
- Ordering: events are processed in arrival order; `delta.index` is an integer chunk index (assumed 0-based and monotonic; server should send 0,1,2,...). `[inferred]`
- Termination: stream ends on `*_stream_complete` or `*_stream_fail`; closing TCP without either is treated by the client as incomplete (e.g., inner thought: `"Inner thought stream ended before completion."`). `[code]`
- Cancellation: cancelling the subscription triggers Dio stream cancel → mapped to cancelled/`network-error`; the notifier marks the request cancelled/suppressed and may ignore late retry. `[code]`/`[inferred]`
- On HTTP/auth/business error (bad JSON, `errNo != 0`, `4001`, etc.) before streaming, return a normal JSON envelope with non-2xx/200 as appropriate; the parser raises a business `NetworkException` using `errMsg`/`msg`/`message`/`error` and `errNo` if present. `[code]`

Example frame (illustrative):

```
event: message
data: {"type":"message_stream_delta","index":3,"content":"…next tokens…"}

```

---

## 2. Message stream events — completion / continue / retry

Used by `/api/message/completion-stream`, `/api/message/continue-stream`, `/api/message/retry-stream` (the repository maps continue's events to continuation types; retry uses the completion stream pipeline with `chatId` + `clientRequestId`).

### 2.1 `type: "message_stream_start"`

| Field | Type | Notes |
|---|---|---|
| `type` | string | `"message_stream_start"` |
| `clientRequestId` | string | Echo of the request's `clientRequestId` (completion/continue). |
| `sendMessageId` | id | Server id assigned to the message being generated (may be used to reconcile optimistic pending user message). |
| `message` | object? | Optional initial message object (partial assistant/user message, fields as in `chat.md` §2.3); start event in mapper requires `clientRequestId` and accepts message. |

### 2.2 `type: "message_stream_delta"`

| Field | Type | Notes |
|---|---|---|
| `type` | string | `"message_stream_delta"` |
| `index` | int | Chunk index |
| `content` | string | Incremental text chunk appended to `streamDraft` |

### 2.3 `type: "message_stream_complete"`

| Field | Type | Notes |
|---|---|---|
| `type` | string | `"message_stream_complete"` |
| `duplicate` | bool? | True when this is a replay of an already-completed request (idempotency) |
| `clientRequestId` | string? | Present for completion/continue |
| `sendMessageId` | id? | |
| `message` | object | Final assistant message (fields in `chat.md` §2.3); may include candidates/innerThought/memoryReel |
| `stats` | object | `{intimacy, intimacyLevel?, intimacyStage, intimacyProgress, roundCount, firstUserMessageTime}` |
| `gems` | int? | Optional integer (`_optionalInt`); gem amount/cost delivered to wallet/pay logic |
| `actions` | array? | `FormalChatAction[]`: `{type, amount, messageCostGems, gems}` (enter/next actions) |
| `clientTrackActions` | array? | `[{type: "client_track", channel, eventName}]` — client forwards to analytics |
| `intimacyLevelUpActions` | array? | `[{type: "intimacy_level_up", rewardType, completedLevel, basicRewardGems, hasGift, ...}]` |
| `appendedMessages` | array? | Additional messages to append (e.g., opening/memory reel notifications) |

### 2.4 `type: "message_stream_fail"`

| Field | Type | Notes |
|---|---|---|
| `type` | string | `"message_stream_fail"` |
| `duplicate` | bool? | Replay marker |
| `clientRequestId` | string? | |
| `sendMessageId` | id? | |
| `errNo` | int/string | Business error code |
| `errMsg` | string | Error message |
| `message` | object? | Failed message placeholder: `{messageId, canRetry}` |

**Client state effects:** start initialises `streamStatus`/draft/pending message; deltas append; complete replaces message, updates history window, stats (intimacy), wallet (`chatStream` source), pay prompts, track analytics, appended messages, and finishes; fail sets `streamFailureCode/Message`, marks failed message, keeps retry ids. Unknown `type` → mapper error `"Unknown chat stream event type: <type>."` → `network-unexpected-response`.

### 2.5 Continue-specific notes

`continueChat` maps the same `message_stream_*` types into `FormalChatContinueEvent` variants (start/delta/complete/fail). `message_stream_fail` may include `canRetry`; complete includes message/stats; the repository tracks `continueRequestId`, `continueAccepted`, `continueOutcome`, and suppresses duplicate retries.

---

## 3. Regeneration stream events — `/api/message/regenerate-stream`

Request body: `{messageId, candidateIndex}`. The mapper reads top-level `operation` (must be `"regenerate"` if present) and `type`. Events:

| `type` | Fields | Meaning |
|---|---|---|
| `regeneration_stream_start` | `targetMessageId`, `candidateIndex` | Regeneration begins for target message/candidate index |
| `regeneration_stream_delta` | `index` (int), `content` (string) | Incremental candidate text chunk |
| `regeneration_stream_complete` | `targetMessageId`, `candidateIndex`, `nextCandidateIndex`, `candidate` | Candidate finished; `candidate` is message candidate object (`selectedMessageId`, `candidateIndex`, `content`, `createTime`, `innerThought`); client validates `candidateIndex` consistency |
| `regeneration_stream_fail` | `targetMessageId`, `candidateIndex`, `errNo`, `errMsg` | Failure; no candidate stored |

Unknown event type → `"Unknown regeneration stream event type: <type>."`. State updates `FormalChatRegenerationState` (status, targetMessageId, candidateIndex, draft, paidPromptRequired, recoverable, failure codes).

---

## 4. Inner-thought stream events — `/api/chat/inner-thought/unlock`

Request body: `{messageId, selectedMessageId?}`. Events:

| `type` | Fields | Meaning |
|---|---|---|
| `inner_thought_stream_start` | `messageId` | Unlock streaming starts for message |
| `inner_thought_stream_delta` | `index` (int), `content` (string) | Incremental inner thought text |
| `inner_thought_stream_complete` | `messageId` (target), `message` (updated message object) OR nested innerThought fields, `innerThoughtFreeRemaining`, `innerThoughtFreeTotal`, `stats`? | Completion; mapper reads `message.innerThought` (or equivalent `unlockStatus`/`content`) and free counters; validates `messageId`/`innerThought`; updates message + `AuthUser.freeEntitlements` counters |
| `inner_thought_stream_fail` | `messageId`, `errNo`, `errMsg` | Failure |

Unknown type → `"Unknown inner thought stream event type: <type>."`. Client messages: `"Inner thought request was cancelled."`, `"Inner thought stream ended before completion."`, `"Inner thought unlock failed."`.

---

## 5. JSON-business-error responses instead of SSE

If the server responds with JSON (e.g., auth expired, insufficient gems, invalid payload):

- Parser inspects JSON prefix; extracts error code (`errNo`/`code`), message (`errMsg`/`msg`/`message`/`error`).
- Non-zero business code → business `NetworkException` with that code/message; logs `POST_SSE JSON business error code=... message=... body=...`.
- Otherwise → `NetworkException(code: "network-unexpected-response", message: "SSE request returned JSON instead of event stream.")` (or unexpected JSON response). `[code]`
- The repository maps stream exceptions via `_mapStreamErrors` / `_streamErrorKind` into chat failure codes (including `network-timeout`, `network-unexpected-response`, cancelled) for the notifier state.

**Recommended server contract:** for any error before streaming starts, return normal JSON envelope (e.g. `{"errNo":4001,...}` or business codes for insufficient balance/membership). Once the SSE stream has started, signal logical failures with a `*_stream_fail` event (HTTP status already 200). `[design]`

---

## 6. Minimal server implementation sketch `[design]`

```python
async def completion_stream(request):
    body = merge_common_params(await json(request))
    auth = require_session(request)
    # validate chat, content, idempotency, balance...
    start_sse_response()  # headers: text/event-stream, no-cache, X-Accel-Buffering: no
    send_event({"type": "message_stream_start", "clientRequestId": body["clientRequestId"],
                "sendMessageId": assistant_id, "message": initial_message})
    index = 0
    async for chunk in llm_stream(prompt):
        send_event({"type": "message_stream_delta", "index": index, "content": chunk})
        index += 1
    final = finish_message(assistant_id, collected_text, ...)
    send_event({"type": "message_stream_complete", "clientRequestId": body["clientRequestId"],
                "sendMessageId": assistant_id, "message": final.message,
                "stats": final.stats, "gems": final.gems, "actions": final.actions,
                "clientTrackActions": final.client_track_actions,
                "intimacyLevelUpActions": final.intimacy_actions,
                "appendedMessages": final.appended_messages})
```

Notes: every frame is `data: <json>\n\n` (adding `event:`/`id:` is optional/harmless); keep `delta.index` strictly increasing; send a completion or fail event exactly once; if the client disconnects, cancel generation and settle billing per policy; for duplicate `clientRequestId`, replay stored final result with `duplicate: true`.
