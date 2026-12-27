# joiara

Rewrite of the app documented in `docs_app_to_copy/` as:

- `backend/` — FastAPI + async SQLAlchemy + SQLite (`.sql` schema)
- `frontend/` — plain TypeScript PWA (Vite, no UI framework)
- LLM — OpenAI-compatible endpoint (default `https://api.deepseek.com`, model `deepseek-flash`)

Full plan and confirmed decisions: [`PLAN.md`](PLAN.md).

## Current status: Phase 0 — Foundations

Implemented:

- Backend skeleton: `/api/v1/health`, `/api/v1/startup`, `/api/v1/config`, plain error format, CORS, origin check, request-id + client-IP middleware, structured request logs.
- SQLite baseline `backend/app/db/schema.sql` with migration runner (`schema_migrations`) and CLI seed (`python -m app.cli init-db`).
- Audit service (`audit_events` table: event type, user/session id, IP, user agent, request id, method/path/status, CUID, locale/timezone, metadata, timestamp) + tests.
- Rate limiter and security helpers ready for Phase 1 auth.
- Frontend PWA skeleton: manifest + service worker + icons, dark mobile-first shell (Home / Chats / Me), router, reactive store, typed API client, POST-SSE stream parser, startup gate, boot flow, placeholder pages, i18n helper.
- Tests: 12 backend (pytest), 31 frontend (vitest).

`/api/v1/me` currently always answers `401 unauthorized`; auth endpoints land in Phase 1.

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

Useful env vars for Phase 0:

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
- `data/uploads/` — uploaded media (local storage interface, swap to S3 later)
- `data/requests/` — raw LLM request/response files (Phase 3)
