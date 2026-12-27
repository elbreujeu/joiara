# joiara

Rewrite of the app documented in `docs_app_to_copy/` as:

- `backend/` — FastAPI + async SQLAlchemy + SQLite (`.sql` migrations)
- `frontend/` — plain TypeScript PWA (Vite, no UI framework, installable, offline shell)
- LLM — OpenAI-compatible endpoint (default `https://api.deepseek.com`, model `deepseek-flash`)

Full plan and confirmed decisions: [`PLAN.md`](PLAN.md). Deployment/operations:
[`DEPLOYMENT.md`](DEPLOYMENT.md).

## Status: Phases 0–6 complete

- **Phase 0 — Foundations:** FastAPI skeleton, SQLite `.sql` schema/migrations, config seed, audit logging, request-id/client-IP/structured logs, PWA shell/offline cache, router, store, API client, POST-SSE parser, startup gate.
- **Phase 1 — Auth & account:** email OTP (dev log + SMTP), password register/login/change/reset, Google/Apple web OAuth (configure keys to enable), cookie sessions, profile setup/update, avatar upload, account delete/anonymize, settings/account pages.
- **Phase 2 — Home/search/characters:** feed with 8 seeded sample characters + generated placeholder images, search with `sid` pagination, character create/edit/delete, drafts + autosave, image upload, favorites, my/favorites lists, reports.
- **Phase 3 — Chat + LLM:** chat list/lifecycle, SSE streaming send/continue/retry/regenerate, inner thought, inspiration, message history/search/edit/delete, personas, memory config/custom memory, intimacy/gifts, gem charging + free entitlements + refunds; LLM gateway logs every call.
- **Phase 4 — Economy/payments:** daily check-in & tasks, gem wallet/ledger, gem pack catalog, membership plans (Plus/Ultra monthly/yearly), Stripe Checkout + signed webhook, dev mock checkout, pending order recovery, membership snapshot + benefits.
- **Phase 5 — Engagement/admin:** invitations (codes + redeem + gem rewards), in-app notifications + preferences + push subscription storage, feedback with screenshot upload, survey invite/questionnaire, memory reels placeholder + milestone reels, admin API + `/admin` web UI (overview/users/audit/LLM log viewer/reports/feedback/notifications/config), legal/about pages.
- **Phase 6 — Hardening/delivery:** rate limits (LLM/uploads/feedback/reports/invites), moderation hooks, security headers + body size limit, LLM log pruning CLI, backup script, Docker Compose + Caddy + cloudflared quick-tunnel setup, CI workflow, expanded tests + docs.

## LLM logging

Every LLM call (chat/continue/retry/regenerate, inspiration, inner thought — real or stub, success/error/cancelled) goes through `services/llm.py`:

- Raw request JSON + raw response JSON (content, reasoning, raw chunks, usage) saved to
  `data/requests/<user_id>/<request_id>/request.json` and `response.json`.
- Metadata stored in `llm_requests`: user/chat/message ids, kind, provider/model/status, tokens
  in/out/reasoning/total, latency, HTTP status, error, IP, user-agent, CUID, locale/timezone,
  file paths, timestamps.
- Admin viewer at `/admin` → **LLM logs** shows metadata and raw request/response.

## Run locally

Backend (from `backend/`):

```bash
../venv/bin/python -m app.cli init-db   # optional: startup runs migrations automatically
../venv/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Frontend (from `frontend/`):

```bash
npm install
npm run dev              # http://localhost:5173 (proxies /api and /uploads to :8000)
# or production-style PWA:
npm run build && npm run preview   # http://localhost:4173
```

Docker Compose + Caddy + cloudflared instructions are in [`DEPLOYMENT.md`](DEPLOYMENT.md).

## Tests

```bash
cd backend && ../venv/bin/python -m pytest -q
cd frontend && npm run typecheck && npm test && npm run build
```

Latest: **59 backend tests** and **49 frontend tests** passing.

## Configuration

Copy `backend/.env.example` to `backend/.env`. Every value has a safe dev default, so it runs
without keys (dev OTP shown on screen, stub LLM when `LLM_API_KEY` empty, mock payments when
`STRIPE_SECRET_KEY` empty). See [`DEPLOYMENT.md`](DEPLOYMENT.md) for the full env reference.

## Data directory

`data/` is gitignored and holds:

- `data/joiara.db` — SQLite database
- `data/uploads/` — avatars, character images, persona avatars, feedback screenshots, seeded placeholders
- `data/requests/<user_id>/<request_id>/` — raw LLM `request.json` + `response.json`

Admin UI is at `/admin` (token = `ADMIN_TOKEN` in `backend/.env`; dev default
`dev-admin-token-change-me`). Backup with `./scripts/backup.sh`; prune old LLM logs with
`python -m app.cli prune-llm-logs --days 90`.

## Layout

```
backend/
  app/
    main.py            # FastAPI app factory, middleware, routers, lifespan
    config.py          # pydantic-settings
    db/                # schema.sql, migrations/0002..0006, migrate.py, database.py
    core/              # errors, request context/IP/origin/security headers, rate limit, deps
    repositories/      # SQL data access (users, sessions, characters, chat, config, audit)
    services/          # auth, oauth, profile, characters, chat, llm, prompts, economy,
                       # daily, payments, engagement, memory_reels, moderation, seeds
    routers/           # health, config, auth, oauth, users, characters, chat, economy,
                       # engagement, admin
  tests/               # 59 pytest integration/unit tests
frontend/
  public/              # manifest, sw.js, icons, robots.txt
  src/
    api/               # client.ts, sse.ts
    core/              # store, router, dom, storage, i18n
    app/               # state/boot, shell, app routes
    features/          # auth, home, search, characters, chat, economy, engagement, admin,
                       # me, settings, startup, login, not-found
    ui/                # forms, modal, toast
    styles/main.css
  Dockerfile, Caddyfile
docker-compose.yml, scripts/backup.sh, .github/workflows/ci.yml, DEPLOYMENT.md
```
