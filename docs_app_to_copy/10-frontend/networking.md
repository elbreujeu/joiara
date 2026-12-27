# Front-End Networking

All native HTTP traffic goes through one small class hierarchy in `core/network/`: **`BaseService`** (Dio wrapper) + **`ApiServiceContext` / `ApiRuntimeConfig`** + interceptors + **`NetworkErrorMapper`** + **`SseFrameParser`**. A separate **`HybridApiClient`** serves JavaScript bridge requests from hybrid web activities.

Primary evidence: `core/network/base_service.dart`, `api_common_params.dart`, `runtime_network_config.dart`, `runtime_session_cookie_interceptor.dart`, `network_error.dart`, `network_debug_observer.dart`, `request_analytics.dart`, `sse_parser.dart`, `hybrid_api_client.dart`, `core/network/network_connectivity_probe.dart`, `core/runtime/platform_client_runtime_context_provider.dart`, `features/auth/data/auth_remote_datasource.dart`. `[code]` unless tagged otherwise.

---

## 1. Hosts and base URL resolution

```
ApiRuntimeConfig.fromEnvironment()
  apiBaseUrl      = runtimeOverride.apiBaseUrlOverride || "https://api.whispy.ai"
  passportBaseUrl = runtimeOverride.passportBaseUrlOverride || "https://passport.whispy.ai"

baseUrlForPath(path):
  if path.startsWith("/session/") -> passportBaseUrl
  else                            -> apiBaseUrl
```

- All `/session/*` paths are sent to **`passport.whispy.ai`**; every other path (including `/api/...`) goes to **`api.whispy.ai`**. `[code]` `ApiRuntimeConfig.baseUrlForPath` (raw `0x7ff118`).
- `RuntimeNetworkConfig` holds `apiBaseUrlOverride` / `passportBaseUrlOverride`; `_effectiveBaseUrl` trims, requires a URI scheme pattern (`^[a-zA-Z][a-zA-Z0-9+.-]*://`), prepends `https://` if missing, and strips trailing `/` (`/+$`). Defaults are used when overrides are empty. `[code]` `runtime_network_config.dart`.
- `_requestPathFor` builds `normalizedBase + (path startsWith "/" ? path : "/" + path)` and rewrites any trailing slashes on the combined path. `[code]` `BaseService._requestPathFor` (raw `0x7ff188`).

### DNS-over-HTTPS

`BaseService._createDio` creates a Dio instance and attaches **`dio_doh`** with this embedded resolver config (`[code]` raw string in base_service.dart; **SENSITIVE infra detail**):

```json
[
  {"id":"internal","endpoint":"https://httpdns.whispy.ai/dns-query",
   "bootstrapIps":["43.130.170.31","43.130.170.247","47.253.100.144","47.253.42.72"]},
  {"id":"cloudflare","endpoint":"https://cloudflare-dns.com/dns-query",
   "bootstrapIps":["1.1.1.1","1.0.0.1"]}
]
```

- Resolver objects are parsed by `_parseDohResolvers` (`id`, `endpoint`, `bootstrapIps`; endpoint must be `https`), wrapped in `DohConfig`, and attached via `DioDoh.attach(dio, config)`. `[code]`
- On connection failures, `NetworkErrorMapper.fromDioException` reads the dio_doh observation from `error.requestOptions.extra['dio_doh.connectionObservation']` and can produce a diagnostic message `"DNS resolution failed (<resolver1> then <resolver2>). "`. `[code]`
- `NetworkConnectivityProbe` performs raw TCP reachability probes against **`1.1.1.1`** (Cloudflare) and **`8.8.8.8`** (Google) and reports `probe_result`, `probe_network_type`, `probe_cloudflare`, `probe_google`, `probe_ms` with values `reachable` / `no_interface` / `unknown` / `unreachable`; used for network diagnostics/analytics. `[code]`

---

## 2. `BaseService` surface

`BaseService` is an abstract-ish base class that feature datasources extend (e.g. `HttpAuthRemoteDataSource extends BaseService`, `HttpChat...`, `_HybridService extends BaseService`). `[code]`

Public helpers (all wrap `dio` and `_requestWithMock`/`_request`):

| Method | Request body | Notes |
|---|---|---|
| `get<T>(path, {query})` | none | `query` map run through `_requestParamsFor` (common params + `requestId`) → `queryParameters`. |
| `post<T>(path, {body, bodyType = RequestBodyType.json})` | Map or raw object | If `body` is a `Map`, `_requestBodyFor` merges common params + `requestId`. `bodyType` controls `Content-Type`: `json` → `application/json`; `formUrlEncoded` → `application/x-www-form-urlencoded`. |
| `postMultipart<T>(path, Map<String, MultipartFile> files, {fields})` | `FormData` (fields + files) | Fields run through `_requestParamsFor` (common params added as form fields); files added under their map keys; per-part content-type derived from file/media type. `Content-Type: multipart/form-data` with boundary. |
| `postSse(path, {body})` → `Stream<...>` | JSON body (merged common params) | Uses `_requestStream` + `SseFrameParser`; POST with SSE response. |

`[code]` method list raw addresses: `get 0x7f1d3c`, `_requestWithMock 0x7f1e84`, `post 0x8004a8`, `postMultipart 0xb90034`, `postSse 0x923dec`, `_requestStream 0x923e74`.

### 2.1 Dio construction

- `BaseService._createDio` creates `BaseOptions(baseUrl: <api base>, connectTimeout: 10 s, receiveTimeout: 30 s)` and `createDio()` from `dio_for_native`, then attaches DoH. `[code]` (durations `10000000` µs and `30000000` µs).
- No custom `User-Agent`, no global default headers beyond what interceptors/Options set. `[code]`
- **Mock hook:** `_requestWithMock` calls `loadApiMockResponse(...)` before sending a request; in production this resolves to nothing; it exists for local/demo mock responses. `[code]`/`[inferred]` (mock loader rules not fully traced).
- **Analytics hook:** every request is wrapped by `RequestAnalytics.track(...)`; this records timing/outcome and can report failure diagnostics through `dreamie` observability (never to `/api/debug`; that path is treated as debug and skipped). `[code]` `request_analytics.dart`.

### 2.2 Interceptors (shared by all `BaseService` instances)

`_configureDio` ensures the shared Dio's interceptor list contains, in this effective order `[code]` (raw `0x807ea4`; order `[inferred]` from the ensure/insert logic):

1. **`RuntimeSessionCookieInterceptor`** — before request, syncs the current Passport session into the shared in-memory `CookieJar` for the request URI.
2. **`CookieManager`** (`dio_cookie_manager` + `cookie_jar`) — loads matching cookies from the jar and sets the `cookie` request header; on responses stores `set-cookie` values back into the jar.
3. **`NetworkDebugLoggingInterceptor`** — logs compact request/response summaries with sensitive headers/fields redacted.
4. **`NetworkErrorInterceptor`** — checks response envelope / errors, converts non-success business responses to rejected `DioException`s and invokes global error handlers once.

All services share one static `ApiServiceContext` (created via `ApiServiceContext.fromEnvironment()`) containing the runtime config, the common-params provider, and **`_sharedCookieJar` (single `CookieJar()` instance)**. `[code]` `ApiServiceContext.fromEnvironment` (`0x82bf94`), `_sharedCookieJar` (`0x82c028`).

### 2.3 Session cookie mechanics (the "auth token")

The client does **not** send `Authorization` on native API calls. Authentication is an opaque **session cookie**:

1. Passport login responses contain `data.session` (string) and `data.isNewUser`. `[code]`
2. On successful login, `AuthRepositoryImpl._completePassportLogin` sets the static active-session field to the new session **before** calling `GET /api/user/detail`; then `AuthLocalDataSource.saveSession` persists it. `[code]` (static field at field-table offset `0x10e4`).
3. Persistence: `AppCache.setString(AppCacheKey.authSession, session)` → MMKV key **`auth.session`**; value must be non-empty, otherwise `ArgumentError("Session must not be empty.")`. `[code]` `auth_local_datasource.dart` (`0x7ed9e8`).
4. On every request, **`RuntimeSessionCookieInterceptor.onRequest`** gets the active session (or `""` if null), builds a `Cookie`, sets `path = "/"`, and writes it into the shared jar for the request URI; then `CookieManager` turns jar contents into the `Cookie` header. If the active session is null/empty it stamps the cookie with `expires = DateTime(0)` (epoch) so the jar overwrites/removes it; if a non-empty session is present no expiry is set (session cookie). `[code]` `_syncRuntimeSessionCookie` (`0xf80154`), `_configureDio` (`0x807ea4`).
5. **Cookie name:** the synthetic cookie is parsed as **`session`** `[inferred]` — the raw value is the Passport session string; the hybrid-side cookie parser explicitly looks for a cookie named `session` `[code]` and Passport returns the token under key `session` `[code]`. (The constructor call site loads only the value; the name literal is not visible in the pool.)
6. `CookieManager` also stores any `Set-Cookie` returned by the server into the shared in-memory jar. The jar itself is **not persisted** across process restarts; the session survives via `auth.session` in MMKV and is restored into the in-memory static field and re-synced on the first request. `[code]`
7. Clearing session: `clearSession` removes MMKV key `auth.session` and nulls the static active-session field. `[code]`
8. **Hybrid/WebView only:** the JS bridge exposes `x-session` and can pass `authorization` / `cookie` / `x-session` headers (sanitised; see §8). These are *not* used for native REST calls. `[code]`

**Implication for a rebuilt server:** accept the session token from **both** a `Cookie: session=<token>` header and (for compatibility with any hybrid/controlled clients) treat `X-Session: <token>` as the same credential. `[inferred]` recommendation.

---

## 3. Common parameters and `requestId`

`BaseService._requestParamsFor(inputMap)` (`0x7ff958`) implements:

```dart
Map<String, Object?> params = LinkedHashMap.of(commonParams); // from RuntimeApiCommonParamsProvider
if (inputMap != null) params.addAll(inputMap);                // caller wins over defaults
String? rid = (inputMap?['requestId'] as String?)?.trim();
if (rid == null || rid.isEmpty) rid = const Uuid().v4();
params['requestId'] = rid;
return params;
```

`[code]`

| Param | Value | Default / notes |
|---|---|---|
| `appId` | `"whispy"` | constant |
| `os` | `"android"` | constant (Android build) |
| `vc` | versionCode integer (e.g. `162`) | `0` on init failure |
| `av` | versionName (e.g. `"1.7.11"`) | `"0.0.0"` on init failure |
| `cuid` | 32-char lowercase hex device CUID | `"00000000000000000000000000000000"` fallback |
| `channel` | `"default"` | constant |
| `localLanguage` | language tag from device, e.g. `en`, `pt-BR`, `und` | `"und"` fallback |
| `localTimezone` | IANA/offset timezone string from `flutter_timezone`, fallback `"unknown"` | `"unknown"` |
| `requestId` | UUID v4 per request; caller may supply one via the query/body map (trimmed non-empty) | always set last |

**Where params go:**

- `GET`: all params become **query string** parameters.
- `POST` JSON/form with a **Map** body: all params are merged into the **body** (so JSON request bodies include `appId`, `os`, `vc`, `av`, `cuid`, `channel`, `localLanguage`, `localTimezone`, `requestId` alongside business fields). `[code]` `_requestBodyFor 0x80065c`. If a non-Map body (e.g. raw string/bytes) is passed, it is sent untouched. `[code]`/`[inferred]`
- `POST` multipart: all params are added as **form fields** in `FormData`; file parts added separately. `[code]` `_multipartBodyFor 0xb90360`.

---

## 4. Headers and request encoding

`_headersFor(bodyType, extra)` (`0x7ff804`) `[code]`:

```dart
Map<String,String> headers = {};
if (bodyType == RequestBodyType.json)          headers['Content-Type'] = 'application/json';
if (bodyType == RequestBodyType.formUrlEncoded) headers['Content-Type'] = 'application/x-www-form-urlencoded';
headers.addAll(extra);
```

- All four `/session/submit/*` auth calls use `RequestBodyType.formUrlEncoded`. All other JSON posts omit explicit bodyType → default **`json`**. `[code]` `auth_remote_datasource.dart` call sites.
- Multipart requests let Dio set `Content-Type: multipart/form-data; boundary=...`; `_multipartBodyFor` only sets per-part content types from file paths. `[code]`/`[inferred]`
- Other headers are injected by interceptors: `cookie` (CookieManager), debug-only logs. No custom device headers. `[code]`

### Multipart field names seen in client

| Endpoint | File map key | Extra fields |
|---|---|---|
| `POST /api/userprofile/uploadimg` | `fileName` → `MultipartFile` | — |
| `POST /api/character/uploadimg` | `fileName` → `MultipartFile` | field `fileName` also present |
| `POST /api/chat/persona/upload-image` | `fileName` (same pattern) | — |
| `POST /api/upload/image` (feedback screenshot) | `file` | — |

All multipart requests also include the common params as form fields. `[code]`

### `ApiServiceContext` fields and shared defaults

`ApiServiceContext` fields include runtime config, common-params provider, shared cookie jar, and a closure/runtime config resolver. `BaseService` stores `dio`, runtime config, common-params provider, shared cookie jar, SSE parser. `[code]`/`[inferred]` field layout.

---

## 5. Response handling and errors

### 5.1 Success envelope

The API convention is a JSON envelope `[probed]` `[code]`:

```json
{ "errNo": 0, "errMsg": "succ", "data": { ... } }
```

- `errNo == 0` (client checks string `"0"` too via `_isSuccessCode`) → success. `[code]`
- Most datasources extract the payload with a helper `_payloadFrom(body)`:
  - if the decoded body is a `Map` and `body['data']` is a `Map`, use `body['data']`;
  - otherwise if the decoded body is a `Map`, use the body itself;
  - otherwise throw `FormatException` (client message e.g. `"Settings feedback response was invalid."`).
  `[code]` `auth_remote_datasource.dart::_payloadFrom 0x7f1b64` and many duplicates/precise validators per feature.
- Some feature datasources perform stricter parsing and throw typed errors (`network-unexpected-response`, messages like `"Common config response missing data object."`, `"Payment products response missing data object."`, `"Chat report response missing reported result."`). `[code]`

### 5.2 Non-zero `errNo` (business errors)

`NetworkErrorInterceptor` is both a response and error interceptor `[code]` `network_error.dart`:

- **onResponse:** if the response body is a Map and not a success code → builds `NetworkException` via `businessExceptionFrom(response)` → rejects the response (converted to a DioException) after invoking `_handleOnce`. If success → `next(response)`.
- **onError:** maps the `DioException` through `NetworkErrorMapper.fromDioException` → invokes `_handleOnce` → rejects with a mapped DioException.
- `_handleOnce` marks `error.requestOptions.extra['dreamie.network.errorHandled'] = true` (so a failure is handled/logged once) and calls `NetworkErrorHandlers.handle(networkException)` (global handlers registered by key). `[code]` (`0xf873ac`).
- `BaseService._request` awaits the Dio future; on any exception it calls `_throwRequestError`, which:
  - if already a `NetworkException`: logs `NetworkException code=... kind=... message=...`, calls global handlers, rethrows with stack trace;
  - if mapped to a `NetworkException` from a DioException: logs `DioException mapped code=... kind=... message=... status=... path=... response=<safe summary>`, calls handlers, throws;
  - otherwise maps unknown exception → logs `Unknown network error mapped ...`, calls handlers, throws.
  `[code]` `_throwRequestError 0x7f206c`.

**Business error extraction fields** `[code]` `_messageFrom`, `businessExceptionFromData`:

- Code = `data['errNo'] ?? data['code']`; success when code == `"0"` / `0`.
- Message = first non-empty of `data['errMsg']`, `data['errstr']`, `data['msg']`, `data['message']`.
- HTTP/status code = map `statusCode` if present, else transport HTTP status.
- Fallback message when none: `"Request failed. Please try again later."`.
- Default message for transport failures: `"Network request failed. Please try again later."`.

### 5.3 `NetworkException` model

`NetworkException` extends `AppException` with fields `[code]` `NetworkErrorMapper`, `objs.txt` `Obj!NetworkException`:

| Field | Type | Notes |
|---|---|---|
| `message` | `String` | from envelope or fallback |
| `code` | `String` | e.g. `"4001"`, `"http-500"`, `"network-error"`, `"network-timeout"`, `"network-unknown"`, `"network-unexpected-response"`, or raw business code |
| `kind` | `NetworkExceptionKind` | `business` (0), `http` (1), `timeout` (2), `cancelled` (3), `unknown` (4) |
| `statusCode` | `int?` | HTTP status when available |
| `response` / `cause` | dynamic | original response / error / stack (`[inferred]` field names from `safeValueSummary` logs) |

**Kind mapping from DioException** `[code]` `_kindFromDioException 0x7f34a4` + enum constants:

| DioExceptionType | kind |
|---|---|
| `cancel` | `cancelled` |
| `connectionTimeout`, `sendTimeout`, `receiveTimeout` | `timeout` |
| other, with HTTP status present | `http` (code `http-<status>`) |
| other, no status (`connectionError`, `unknown`) | `unknown` (code `network-unknown`) or `network-error` for connection failure / DNS observation path |

`fromDioException` builds `code` as: `business` path → original business code; HTTP response with non-success body code → that code; otherwise `"http-<status>"`; transport/DNS failure → `"network-error"`; unknown → `"network-unknown"`. `[code]`/`[inferred]`.

**Special business codes used by feature code** `[code]`:

| Code | Meaning in client | Where handled |
|---|---|---|
| `4001` | Passport session invalid/expired | `AuthNotifier._isPassportSessionInvalid` → clears cached session on startup, ends logged out |
| `2031` | Login method conflict (a different login provider was previously used for this email) | `HttpAuthRemoteDataSource._authLoginConflictFrom` throws `AuthLoginConflictException(message: "Login method conflict.", code: 2031, data: {loginNotice, email, lastLoginMethod, ...})`; UI shows conflict dialog and can route to the correct provider |
| any non-zero | generic business failure | `NetworkErrorMapper.businessExceptionFromData` |

Login-conflict payload (`statusCode` 2031) `[code]` `_authLoginConflictFrom`:
- body `data` contains `loginNotice`, `email`, `lastLoginMethod`;
- `lastLoginMethod` decoded via `AuthLoginMethod.fromWireValue`: `email` / `google` / `apple`; unknown wire values → `unknown` (wire `""`).
- The exception also carries the *requested* provider/email arguments for the UI to present.

### 5.4 SSE stream errors

`SseFrameParser` handles both SSE and non-SSE responses from `postSse` `[code]` `sse_parser.dart`:

- Parses stream prefix to classify as **SSE** (starts with `data:` / `event:` / `id:` / `:` comment etc.) or **JSON** (starts with `{` or `[`).
- If the server returns plain JSON instead of an event stream, it extracts `errMsg` / `msg` / `message` / `error` to build a business error; if JSON has a non-zero business code it logs `POST_SSE JSON business error code=... message=... body=...` and throws a business `NetworkException`; if JSON is not a recognised business error it throws `NetworkException(code: "network-unexpected-response", message: "SSE request returned JSON instead of event stream.")`.
- SSE frames are normalised (`\r\n` → `\n`, `\n\n` separators), fields `id:`, `event:`, `data:` parsed; multiple `data:` lines are joined; logs `POST_SSE event #... event=... id=... data=...` (complete-event data logged in full only for `type == message_stream_complete`); completion logged `POST_SSE stream completed events=...`.
- Transport failures/cancellation from the stream are mapped through the same `_throwRequestError` logic. `[code]` `_requestStream 0x923e74`.

The full chat event catalogue is planned for `20-backend/realtime-and-streaming.md`; for the transport layer, any named SSE events with JSON `data:` are passed upward to the feature's mapper.

### 5.5 Debug logging and redaction

- `NetworkDebugLoggingInterceptor` logs request/response summaries (`logRequest`, `logResponse`) only through `DebugLogger` when debug logging is enabled; headers considered sensitive: `authorization`, `cookie`, `set-cookie`; sensitive key detection includes `cookie`, `set-cookie`, `token`, `secret`; values are summarised via `NetworkDebugLogging.safeValueSummary` (never raw bodies). `[code]`
- `SensitiveLogRedactor.redactText` redacts `Authorization: Bearer ...`, keys containing `cookie|token|session|password|secret|checkouturl|returnurl|failurl`, Stripe checkout URLs `https://checkout.stripe.com/...`, and redirect links `https://(link-build-wp.suanshubang.cc|link.whispy.ai)/jump?...`. `[code]`
- `RequestAnalytics._safeText` similarly strips `authorization|cookie|token|session|password|secret|code|email|receipt|payload|verificationdata` keys and nested values before reporting. `[code]`
- `recordNetworkFailure` checks if path starts with `/api/debug` and exits early; otherwise builds a diagnostic payload (`request_diagnostic_id`, `btn_text`, `request_method`, `error_kind`, `request_host`, DNS params, etc.) and records it via the dreamie observability provider (does **not** make an HTTP `/api/debug` request in the code we traced). `[code]`

---

## 6. Timeouts, retries and cancellation

- Connect timeout 10 s, receive timeout 30 s on the shared Dio `BaseOptions`. `[code]`
- No automatic retry interceptor in `BaseService`; retries are feature-driven (e.g. chat retry endpoints, payment polling policies, feedback retry buttons, refresh actions). `[code]`/`[inferred]`
- Cancellation: chat send coordinators/payment polling manage their own cancellation tokens; Dio `cancel` maps to `NetworkExceptionKind.cancelled` (`network-error` with `cancelled` kind in analytics). `[code]` (Dio mapping) / `[inferred]` (feature tokens)
- `SseFrameParser` rejects concurrent `next()` waits with `StateError("Already waiting for next.")`. `[code]`

---

## 7. Language pack downloads (separate HTTP path)

`DioLanguagePackDownloader` uses its own `Dio` (not `BaseService`) to download i18n bundle JSON from the URL supplied by `/api/app/startup` (`https://cdn.whispy.ai/whispy/i18n/<locale>/<sha256>.json` `[probed]`). It checks SHA-256, timeout/error categories, and stores the bundle via `LanguagePackStore`. `[code]` `core/l10n/language_pack_downloader.dart`, `language_pack_repository.dart`.

---

## 8. Hybrid activity bridge (`HybridApiClient`)

Hybrid activities are in-app web pages (hosted under `www.whispy.ai` / partner pages) that can call native APIs through a validated bridge. `[code]` `core/network/hybrid_api_client.dart`, `core/hybrid/*`, `bootstrap/hybrid/*`.

- **Request shape from JS:** map with keys `method`, `path`, `query`, `body` (only these are read; rest ignored). Only `GET` and `POST` supported; only `https` URLs of a pinned origin are accepted (`_requirePinnedOrigin`). `[code]` `HybridApiClient.send`.
- **Owner/session binding:** each client is bound to the owning activity/session; `_requireOwner` and a `valid` closure ensure requests are only processed while the owning page/session is still alive and the active session matches the owner's session; otherwise false / rejected. `[code]`
- **Header overrides:** JS may pass `headers` inside the request; `_HybridHeaderOverrides.parse` sanitises them: RFC HTTP token names, no control chars, rejects hop-by-hop/proxy headers (`x-forwarded-*`, `proxy-*`), restricts to supported headers; `content-type` is normalised to `application/json` on POST; identity headers (`authorization`, `x-session`, `cookie`) are only allowed if the browser-provided value is consistent with the current session cookie (`__tips__`/`session` handling). `replacesIdentity` returns true when identity headers are present. `[code]` (`0xc4bec4`, `0xf86228`).
- **Auth propagation:** native side injects the active session as `x-session` (and a cookie) into the outgoing request; success returns `{status, data}` to JS; failures produce `HybridBridgeException` with codes like `timeout`, `network_error`, message `"Activity request could not complete."`. `[code]`
- **Security validations in handlers** (`validateHybridActivityRequest`, `hybrid_activity_handlers.dart`): allow-listed headers include `session`, `cookie`, `authorization`, `host`, `baseurl`, `__tips__`, `x-session`; validates request params, origin/pinning, request monitor. `[code]`
- **Request monitoring:** `HybridRequestMonitor` tracks in-flight requests per page, cancels pending on `HybridApiClient.cancelPending`/`close`, logs finish. `[code]`

For a rebuilt client, the native API does not need the hybrid bridge; for a rebuilt hybrid web host, implement the page → native `postMessage`/JS-channel protocol expected by `hybrid` package and the `x-session` header contract.

---

## 9. Rebuild reference: compatible HTTP client (pseudocode)

```dart
// API client contract
class ApiClient {
  final Dio dio; // baseUrl = https://api.whispy.ai, connectTimeout 10s, receiveTimeout 30s
  final CookieJar jar; // single shared in-memory jar
  String? session;     // persisted in MMKV 'auth.session', restored at boot

  Future<Response<T>> get<T>(String path, {Map<String, dynamic>? query});
  Future<Response<T>> post<T>(String path, {Object? body, BodyType bodyType = BodyType.json});
  Future<Response<T>> postMultipart<T>(String path, Map<String, MultipartFile> files, {Map<String,Object?>? fields});
  Stream<SseEvent> postSse(String path, {Map<String, dynamic>? body});

  Uri resolve(String path, Map<String, Object?> params) {
    final base = path.startsWith('/session/') ? 'https://passport.whispy.ai' : 'https://api.whispy.ai';
    final p = params.entries.map((e) => '${Uri.encodeQueryComponent(e.key)}=${Uri.encodeQueryComponent('${e.value}')}').join('&');
    return Uri.parse('$base$path${p.isEmpty ? '' : '?$p'}');
  }

  Map<String, Object?> params(Map<String, Object?>? input) {
    final m = <String, Object?>{...commonParams}; // appId, os, vc, av, cuid, channel, localLanguage, localTimezone
    if (input != null) m.addAll(input);
    final rid = (input?['requestId'] as String?)?.trim();
    m['requestId'] = (rid == null || rid.isEmpty) ? uuid.v4() : rid;
    return m;
  }

  // beforeRequest: cookie(session) = session ?? '' with path=/ and expires=epoch when absent
  // afterResponse: handle Set-Cookie via jar; envelope errNo != 0 -> BusinessError(code,message,status)
}
```

**Server side must:**

- Accept `Cookie: session=<token>` for all authenticated `/api/*` endpoints (and optionally `X-Session` for hybrid parity).
- Return `Set-Cookie: session=<token>; Path=/; HttpOnly; Secure; SameSite=Lax` after successful `/session/submit/*` login (if the real server relies on cookies) and `data.session` + `data.isNewUser` in the JSON body. `[inferred]` — the client explicitly reads `data.session` and stores it locally, so the JSON field is mandatory for client compatibility; the `Set-Cookie` header may also be present but the client does not rely on it (it already has the token in the body).
- Always include `errNo`, `errMsg`, `data` for JSON responses; use `errNo=4001` + HTTP 200 (or non-2xx; client handles both, but `[probed]` shows HTTP 200 for 4001) for unauthenticated/expired session.
- Echo/accept the common params and `requestId` without requiring them for public endpoints (`[probed]` requests included them; server's tolerance of missing params is `[unknown]`).
