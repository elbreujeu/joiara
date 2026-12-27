# joiara

Rewrite of the app documented in `docs_app_to_copy/` as:

- `backend/` — FastAPI + async SQLAlchemy + SQLite (`.sql` schema)
- `frontend/` — plain TypeScript PWA (Vite, no UI framework)
- LLM — OpenAI-compatible endpoint (default `https://api.deepseek.com`, model `deepseek-flash`)

Full plan and confirmed decisions: [`PLAN.md`](PLAN.md).

## Current status: Phases 0–3 complete

Implemented so far:

- **Phase 0 — Foundations:** FastAPI app skeleton, SQLite `.sql` schema + migration runner, config seed, audit logging, request-id/client-IP/structured logs, PWA shell/offline cache, router, store, API client, POST-SSE parser, startup gate.
- **Phase 1 — Auth & account:** email OTP (dev log + SMTP), password register/login/change/reset, Google/Apple OAuth start/callback (configure keys to enable), cookie sessions, profile setup/update, avatar upload, account deletion/anonymization, audit events with IP/UA/context, settings screens.
- **Phase 2 — Home, search, characters:** paginated feed with 8 seeded sample characters + placeholder images, search with server `sid` sessions, character detail/create/edit/delete, drafts + autosave, image upload, favorites, my/favorites lists, reports, profile setup form.
- **Phase 3 — Chat core + LLM:** chat lifecycle (start/list/detail/pin/mode/delete/reset), SSE streaming send/continue/retry/regenerate, inner thought, inspiration, message edit/delete/search/history, personas, memory config + custom memory, intimacy/gifts, wallet charging + free entitlements, and the LLM gateway.
- **LLM logging:** every LLM call (chat/continue/retry/regenerate, inspiration, inner thought, stub or real, success/error/cancelled) saves raw request + raw response JSON to `data/requests/<user_id>/<request_id>/{request,response}.json` and metadata (user, chat/message, tokens in/out/reasoning, model, status, latency, IP/UA/cuid/locale, file paths) to `llm_requests`.
- **Frontend PWA:** dark mobile-first UI covering auth, discover feed, search, character profile/editor, chat list, streaming conversation UI with Markdown rendering, inspiration panel, inner thought, regenerate/continue/retry, memory/custom memory pages, intimacy page, personas list/editor, Me/settings/account pages.
- **Tests:** 41 backend (pytest), 42 frontend (vitest); typecheck + production build pass. Real DeepSeek calls verified via Chrome MCP E2E.

Next phases: 4 (economy/paywall/Stripe), 5 (engagement/admin/surveys/memory reels), 6 (hardening/deployment).

## Run locally

Backend (from `backend/`):

```bash
../venv/bin/python -m app.cli init-db
../venv/bin/uvicorn app.main:app --reload --port 8000
```

Frontend (from `frontend/`):

```bash
npm install
npm run dev        # http://localhost:5173 (proxies /api and /uploads to :8000)
```

Production-style PWA check:

```bash
npm run build
npm run preview    # http://localhost:4173
```

## Tests

```bash
cd backend && ../venv/bin/python -m pytest -q
cd frontend && npm test && npm run typecheck && npm run build
```

## Configuration

Copy `backend/.env.example` to `backend/.env` and fill keys as needed. Every value has a safe dev default, so the app runs without any keys (dev OTP logs, stub LLM, mock Stripe in later phases).

Useful env vars:

- `PUBLIC_BASE_URL`, `FRONTEND_URL`, `COOKIE_SECURE`
- `TRUST_PROXY_MODE` — `none` | `cloudflare` | `any`
- `DATA_DIR`, `DATABASE_PATH`, `UPLOADS_DIR`, `REQUESTS_DIR`
- `DEV_SHOW_OTP`, OTP rate-limit settings
- `GOOGLE_*`, `APPLE_*`, `SMTP_*`, `LLM_*`, `STRIPE_*`, `ADMIN_TOKEN`

## Layout

```
backend/
  app/
    main.py            # app factory, middleware, error handlers
    config.py          # pydantic-settings
    db/                # schema.sql, migrate.py, database.py, migrations/
    core/              # errors, request context/IP, security helpers, rate limit, deps
    repositories/      # SQL data access (config, audit)
    services/          # config seed/read, audit writer, defaults
    routers/           # health, config, users placeholder
  tests/
frontend/
  public/              # manifest, sw.js, icons, robots.txt
  src/
    api/               # client.ts, sse.ts (+ tests)
    core/              # store, router, dom, storage, i18n (+ tests)
    app/               # state/boot, shell, app router wiring
    features/          # startup gate, login placeholder, home, chat, me, settings, 404
    styles/main.css
```

## Data directory

`data/` is gitignored and holds:

- `data/joiara.db` — SQLite database
- `data/uploads/` — uploaded media (avatars, character images, personas, seeded placeholders)
- `data/requests/<user_id>/<request_id>/` — raw LLM `request.json` + `response.json`

LLM config in `backend/.env`: `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_STUB`
(if `LLM_API_KEY` is empty the gateway automatically runs in stub mode and still logs).
