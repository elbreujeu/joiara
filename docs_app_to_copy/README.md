# Whispy AI — Reverse-Engineering & Reproduction Documentation

This documentation set explains how the Android app **Whispy AI: Create Your Story** (`com.nexbase.whispy`) is built and how its back end behaves, so that the client can be understood and a compatible back end + front end can be recreated.

> **Target build:** v1.7.11 (versionCode `162`), `arm64-v8a`, Dart 3.12.0 AOT (`libapp.so`).
> **Analysis date:** 2026-12-27.
> **Source material:** client APK/XAPK only (no server code was available). All server-side behaviour is therefore reconstructed from the client contract and, where safe, unauthenticated live probes.

---

## Evidence legend

Every non-trivial statement in these docs is tagged with where it comes from:

| Tag | Meaning |
|---|---|
| `[code]` | Confirmed in decompiled Dart asm (Blutter) and/or strings/constants in `libapp.so`; or directly observed in a client-side data structure. |
| `[probed]` | Confirmed by an unauthenticated live HTTP request to the production host on 2026-12-27. |
| `[inferred]` | Deduced from call sites, field names, UI flows or cross-feature consistency; not directly provable from the client alone. |
| `[unknown]` | Not recoverable from the client (server internals, exact algorithms, hidden validation, etc.). |

**Sensitive values** (client IDs, keys, endpoints) are included verbatim for reproduction and marked **SENSITIVE (client-exposed)**. The app itself ships these values to every user; they must still be rotated / treated carefully in any public repository.

---

## Document map

### Batch 1 — core foundations (written)

| Document | What it covers |
|---|---|
| [00-overview/architecture.md](00-overview/architecture.md) | Product/build facts, system context, client layers, state/data-flow pattern, feature inventory, navigation, storage, hosts. |
| [10-frontend/bootstrap-and-runtime.md](10-frontend/bootstrap-and-runtime.md) | `main()` → `ProviderScope(C2App)` startup order, runtime context, startup gate, language runtime, global `MaterialApp` bootstrap wrappers. |
| [10-frontend/networking.md](10-frontend/networking.md) | Dio stack, base URLs, DoH, interceptors, session cookie mechanism, common params, request/response handling, error mapping, SSE/multipart, hybrid bridge. |
| [20-backend/api-overview.md](20-backend/api-overview.md) | Hosts, protocol conventions, envelope, auth/session model, error codes, pagination, uploads, SSE, live-probe results. |
| [20-backend/endpoint-index.md](20-backend/endpoint-index.md) | All **87** client-visible endpoints grouped by domain with method, host, source function, purpose and auth expectation. |
| [20-backend/data-models.md](20-backend/data-models.md) | Wire models for Auth/Session/User, membership, wallet counters, daily tasks/check-in, push prefs, startup status, common config, API error models, local cache keys. |
| [30-rebuild/backend-blueprint.md](30-rebuild/backend-blueprint.md) | Full compatible back-end design: services, auth, schema, chat/AI pipeline, payments, push, media, analytics, roadmap. |
| [90-appendix/dart-libraries.md](90-appendix/dart-libraries.md) | Every Dart/Flutter package observed in the AOT snapshot and its role. |
| [90-appendix/evidence-index.md](90-appendix/evidence-index.md) | Mapping from claims to Blutter files, Ghidra addresses and probe captures. |
| [90-appendix/probes/](90-appendix/probes/) | Raw unauthenticated probe responses and the probe request template. |

### Batch 2 — feature deep-dives (written)

| Document | What it covers |
|---|---|
| [10-frontend/features/auth.md](10-frontend/features/auth.md) | Login screens, Google/Apple OAuth, email OTP, `AuthNotifier` API, session/persistence flow, conflict 2031, account delete/logout, API schemas. |
| [10-frontend/features/home-search-config.md](10-frontend/features/home-search-config.md) | Remote config parsing, home feed state/notifier + first-page cache + activity cards, search with `sid` pagination and blocked-query handling. |
| [10-frontend/features/characters-and-profile.md](10-frontend/features/characters-and-profile.md) | Character creation/editing form rules & payload, drafts, uploads, text-audit rejection, character profile, ME lists, daily check-in/tasks, avatar upload, profile validation. |
| [10-frontend/features/chat.md](10-frontend/features/chat.md) | Chat list, formal chat state machine, streaming sends, candidates/regeneration, inner thought, inspiration, intimacy, memory config/custom memory/reels, personas, error codes, models. |
| [10-frontend/features/payments.md](10-frontend/features/payments.md) | Wallet, gem product catalog, paywall purchase state machine, IAP & Stripe web checkout, pending recovery, membership products, purchase/change/verify/restore flows. |
| [10-frontend/features/engagement.md](10-frontend/features/engagement.md) | Invitation codes/redeem, notification summary/list/detail/preferences + CTA, push runtime/installation sync/pending routes, survey check/submit/tail. |
| [10-frontend/features/settings-and-l10n.md](10-frontend/features/settings-and-l10n.md) | Settings pages, locale preference, language runtime/pack pipeline, feedback screenshots/submit, legal/social links. |
| [10-frontend/features/cross-cutting.md](10-frontend/features/cross-cutting.md) | Hybrid activities & JS bridge, attribution/analytics SDKs, observability/redaction, native navigation/deep links, age-assurance gate placeholder, CUID/runtime context, shell polling. |
| [20-backend/realtime-and-streaming.md](20-backend/realtime-and-streaming.md) | Complete SSE protocol: message, continuation/retry, regeneration and inner-thought event types, fields, error handling, server sketch. |
| [30-rebuild/frontend-blueprint.md](30-rebuild/frontend-blueprint.md) | How to rebuild the Flutter client: stack, structure, core infrastructure order, feature checklist, build config, testing. |
| [30-rebuild/compatibility-checklist.md](30-rebuild/compatibility-checklist.md) | End-to-end acceptance tests and fixtures for the rebuilt backend + client (global, auth, home, characters, chat, payments, engagement). |

### Batch 3 — remaining optional deep-dives (planned)

- `90-appendix/sensitive-client-config.md` — full extraction of Firebase/AppsFlyer/Facebook/Clarity keys, native resources and SDK configuration.
- `10-frontend/state-and-storage.md`, `10-frontend/navigation-and-ui.md` — provider map/theming/route graph reference.
- `20-backend/endpoints/<domain>.md` — optional standalone schema files; equivalent request/response details are currently embedded in the Batch 2 feature docs.
- Exact runtime language bundle JSON schema (`core/l10n/runtime_message.dart`), push message data payload keys (`push_message_ingress.dart`), and age-assurance protocol.
- Live authenticated probing of flows (requires a dedicated test account).

---

## TL;DR of how the app works

- **Client:** Flutter app compiled with Dart 3.12 AOT (`libapp.so`), package name `c2_app`, project codename **dreamie**. It uses **Riverpod** for state, **go_router** for navigation, **Dio** (+ `dio_doh`, `dio_cookie_manager`) for HTTP, **MMKV** for key-value cache, JSON files for settings/language packs, and a feature-first structure (`application` → `domain` → `data` → `presentation`). `[code]`
- **Identity:** two hosts. `https://passport.whispy.ai` serves `/session/*` endpoints (email code, email login, OAuth login, logout). Everything else goes to `https://api.whispy.ai`. A successful Passport login returns a **`session` string**; the client stores it locally (`auth.session` in MMKV), keeps it in a static field, and injects it as an HTTP **cookie** on every API request. There is no `Authorization` header on native REST calls. `[code]` (session/cookie name partly `[inferred]`, see networking doc)
- **API style:** HTTP/HTTPS JSON with the envelope `{"errNo": 0, "errMsg": "succ", "data": {...}}`. `errNo == 0` means success. Non-zero business codes (e.g. `4001 unauthorized`, `2031 login conflict`) can come back with HTTP 200 (observed for `4001`) or a non-2xx status, and are converted into typed exceptions client-side. Every request carries common query/body params: `appId=whispy`, `os=android`, `vc`, `av`, `cuid`, `channel=default`, `localLanguage`, `localTimezone`, `requestId` (UUID v4). `[code]` `[probed]`
- **Chat** is streamed over **SSE** (`POST /api/message/*-stream` with `Accept` stream handling), while mutations and reads are plain JSON. `[code]`
- **Content/config** (20 languages, chat modes, gem prices, membership benefits) is served by `/api/app/startup` and `/api/common/v1/config`; language bundles are fetched from `cdn.whispy.ai` and SHA-256 verified. `[code]` `[probed]`
- **Back end implementation** is not observable. `30-rebuild/backend-blueprint.md` gives a clean-room compatible server design; all server-internal choices there are recommendations, not claims about the original.

---

## Working with the analysis artifacts

| Artifact | Location |
|---|---|
| Extracted v1.7.11 splits (`arm64-v8a`) | `/home/napol/oiezfh/whispy_1711_arm64/` |
| Blutter output (`asm/c2_app/...`, `pp.txt`, `objs.txt`, `ida_script/addNames.py`) | `/home/napol/oiezfh/blutter_out/` |
| Ghidra project (v1.7.11 `libapp.so`, 21,984 imported `c2_app.*` functions) + GhidraMCP | `/home/napol/oiezfh/ghidrapro/` |
| Build/runtime log | `/home/napol/oiezfh/blutter_run.log` |

**Address conversion:** Blutter/IDA raw addresses are the ELF virtual addresses. Ghidra loaded the ELF at image base `0x100000`, so **Ghidra address = Blutter raw address + `0x100000`**.

Example: `AuthUser.toJson` raw `0x72b1dc` → Ghidra `0x82b1dc`.

**Searching the asm:** each `.dart` file under `/home/napol/oiezfh/blutter_out/asm/c2_app/` is a Dart library; class and function declarations are at column 0/2 and each function body contains annotated AArch64 disassembly with resolved strings, call targets and `[pp+...]` pool references. `pp.txt` and `objs.txt` hold the decoded constant pool and object graph (enums, defaults, model snapshots).

---

## Legal / usage note

This is interoperability / reproduction documentation for an app you are authorised to analyse. The extracted keys are already present in the distributed APK; nothing in this repository bypasses a server-side control — but payment verification, content moderation, age assurance and licensing obligations still apply to any rebuilt service.
