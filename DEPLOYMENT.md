# Deployment & operations

## Option A — Docker Compose + Caddy (recommended for the first cloudflared deploy)

The stack has two containers plus an optional quick-tunnel helper:

- `backend` — FastAPI on `:8000` (internal only), data volume `./data:/app/data`
- `web` — multi-stage build of the PWA, served by Caddy on `${WEB_PORT:-8080}`; Caddy proxies `/api/*` and `/uploads/*` to `backend:8000` and falls back to `index.html` for SPA routes
- `cloudflared` — optional `--profile tunnel` quick tunnel (`trycloudflare.com`)

### 1. Prepare env

```bash
cp backend/.env.example backend/.env
# edit backend/.env: LLM_API_KEY, ADMIN_TOKEN, SMTP, Google/Apple OAuth, Stripe, SECRET_KEY
```

Compose reads deployment variables from a root `.env` (next to `docker-compose.yml`) or the shell:

```env
# root .env — change these when using a tunnel/domain
WEB_PORT=8080
PUBLIC_BASE_URL=http://localhost:8080
FRONTEND_URL=http://localhost:8080
COOKIE_SECURE=false
TRUST_PROXY_MODE=cloudflare
```

`PUBLIC_BASE_URL` is used to build uploaded/seed media URLs and OAuth redirect URIs;
`FRONTEND_URL` is used for OAuth redirects and checkout return URLs.

### 2. Start

```bash
docker compose up -d --build
curl -fsS http://localhost:8080/api/v1/health
```

Open `http://localhost:8080`, sign up with email OTP (dev code shown on screen),
complete the profile and explore.

### 3. Cloudflared quick tunnel (initial deploy)

Either run cloudflared on the host (already installed):

```bash
cloudflared tunnel --url http://localhost:8080
```

or use the compose helper:

```bash
docker compose --profile tunnel up -d
docker compose logs cloudflared | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com'
```

Take the `https://<random>.trycloudflare.com` URL and update the root `.env`:

```env
PUBLIC_BASE_URL=https://<random>.trycloudflare.com
FRONTEND_URL=https://<random>.trycloudflare.com
COOKIE_SECURE=true
TRUST_PROXY_MODE=cloudflare
# optional but harmless:
EXTRA_ALLOWED_ORIGINS=https://<random>.trycloudflare.com
```

Then recreate the backend so it picks up the new env:

```bash
docker compose up -d backend
```

Notes for quick tunnels:

- The temporary hostname changes on each restart; update `.env` and restart backend when it does.
- Same-host origins (including `*.trycloudflare.com`) and any localhost port in dev are
  accepted automatically by the CSRF origin check; `EXTRA_ALLOWED_ORIGINS` is there for
  extra hosts.
- Google OAuth redirect URI: `https://<host>/api/v1/auth/oauth/google/callback`.
  Apple Sign-In requires a verified HTTPS domain (quick tunnel hostnames change, so test
  Apple after attaching a stable domain).
- With `COOKIE_SECURE=true`, use the HTTPS tunnel URL (not plain `http://localhost:8080`)
  in the browser.
- For a stable domain + HTTPS, point a Cloudflare named tunnel or DNS record to the `web`
  container (`http://localhost:8080`) or add a TLS site block to `frontend/Caddyfile` and
  publish ports 80/443.

### Stripe

- Without `STRIPE_SECRET_KEY`, checkout uses the built-in **mock payment** flow (dev only;
  the mock-complete endpoint is disabled automatically once a Stripe key is set).
- With a real/test key, `POST /api/v1/payment/orders` creates a Stripe Checkout Session and
  returns its URL; the browser redirects there.
- Webhook endpoint: `POST https://<host>/api/v1/webhooks/stripe`, events
  `checkout.session.completed`, `checkout.session.async_payment_succeeded`,
  `checkout.session.expired`. Put the signing secret in `STRIPE_WEBHOOK_SECRET`.
- For local webhook testing: `stripe listen --forward-to localhost:8080/api/v1/webhooks/stripe`.

### Admin

- Open `/admin`, enter `ADMIN_TOKEN` from `backend/.env` (change the dev default!).
- Tabs: Overview, LLM logs (metadata + raw request/response viewer), Users, Audit,
  Reports (change status), Feedback, Notifications (broadcast), Config (edit
  `startup` / `common_config` etc. live).

## Backups

```bash
./scripts/backup.sh            # writes backups/joiara-<timestamp>.tar.gz
```

The archive contains a consistent SQLite copy (`sqlite3 .backup` when available),
`uploads/`, and `requests/`. To restore: stop the backend, extract the archive contents
into `./data/` (so `data/joiara.db`, `data/uploads`, `data/requests` are back), start again.
Keep backups private — they contain chats and raw LLM logs.

## Log retention / pruning

Raw LLM request/response files live in `data/requests/<user_id>/<request_id>/` and their
metadata in `llm_requests`. `LLM_LOG_RETENTION_DAYS` is not auto-applied; prune manually or
via cron:

```bash
# local
cd backend && ../venv/bin/python -m app.cli prune-llm-logs --days 90
# docker
docker compose exec backend python -m app.cli prune-llm-logs --days 90
```

## Environment reference (`backend/.env`)

| Variable | Purpose |
|---|---|
| `ENV` | `development` (permissive local origins) or `production` |
| `PUBLIC_BASE_URL`, `FRONTEND_URL` | Public backend/frontend URLs (media, OAuth, checkout) |
| `COOKIE_SECURE` | Set `true` behind HTTPS/tunnel |
| `SECRET_KEY` | OTP HMAC pepper — set a long random value |
| `DATA_DIR`, `DATABASE_PATH`, `UPLOADS_DIR`, `REQUESTS_DIR` | Storage locations (defaults under `./data`) |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_STUB` | OpenAI-compatible LLM (default DeepSeek `deepseek-flash`; empty key = stub) |
| `DEV_SHOW_OTP`, `SMTP_*` | Dev OTP response vs real SMTP email |
| `GOOGLE_CLIENT_ID/SECRET`, `APPLE_*` | Web OAuth credentials (buttons appear automatically when configured) |
| `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY`, `STRIPE_WEBHOOK_SECRET` | Stripe Checkout + webhook (empty = mock payments) |
| `ADMIN_TOKEN` | `/admin` and `/api/v1/admin/*` access token |
| `TRUST_PROXY_MODE` | `none` \| `cloudflare` (CF-Connecting-IP) \| `any` (X-Forwarded-For) |
| `EXTRA_ALLOWED_ORIGINS` | Comma-separated extra allowed browser origins |
| `LLM_RATE_LIMIT_PER_5MIN`, `UPLOAD_RATE_LIMIT_PER_HOUR`, `FEEDBACK_RATE_LIMIT_PER_HOUR`, `REPORT_RATE_LIMIT_PER_HOUR`, `INVITE_REDEEM_RATE_LIMIT_PER_HOUR` | Per-user/IP rate limits |

## Security checklist before public launch

- Set strong `SECRET_KEY`, `ADMIN_TOKEN`, `COOKIE_SECURE=true`, `ENV=production`.
- Configure real SMTP (`SMTP_*`) and remove `DEV_SHOW_OTP` (`false`).
- Configure Stripe keys + webhook secret (mock payments are dev-only).
- Replace placeholder legal copy in `frontend/src/features/settings/about-legal-pages.ts`.
- Restrict `TRUST_PROXY_MODE` to your actual proxy; put WAF/TLS in front (Cloudflare/Caddy).
- Store backups encrypted/private; schedule `prune-llm-logs` per your retention policy.
- Rotate any keys that were ever exposed in client artifacts of the original app.
