---
name: verify
description: Run Kitchen ERP's API and web locally against a throwaway database to observe a change at its surface (HTTP or the page), without touching the household stack.
---

# Verify a change in the running app

Never drive the household stack on :8080. Use a throwaway database on the
Compose Postgres (127.0.0.1:5433) and run the API and Vite on the host.

## Handle

```bash
docker compose up -d db                       # note whether it was running; put it back after
set -a; eval "$(grep -E '^DB_(APP|OWNER)_PASSWORD=' .env)"; set +a   # never source the whole .env
docker compose exec -T db psql -U kerp_owner -d postgres -c 'CREATE DATABASE kerp_verify'
cd backend
export DATABASE_URL="postgresql+asyncpg://kerp_app:${DB_APP_PASSWORD}@127.0.0.1:5433/kerp_verify"
export MIGRATION_DATABASE_URL="postgresql+asyncpg://kerp_owner:${DB_OWNER_PASSWORD}@127.0.0.1:5433/kerp_verify"
uv run kerp migrate
uv run kerp create-admin --email verify@example.com --display-name Verify --password verify-only-pw-123
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 &     # Vite proxies /api to :8000
cd ../frontend && npx vite --host 127.0.0.1 --port 5179 --strictPort &
```

Sign in over HTTP with `POST /api/v1/auth/login` (JSON email/password, keep the
cookie jar), or in the browser at `http://127.0.0.1:5179/login`.

## Drive

- API: `curl -b jar http://127.0.0.1:8000/api/v1/<route>`.
- Pages: the gstack browse binary (`$HOME/.claude/skills/gstack/browse/dist/browse`)
  with `BROWSE_SESSION=kerp-verify`: `goto`, `fill 'input[type=email]' ...`,
  `press Enter`, `wait <sel>`, `screenshot <sel> <path>` into the scratchpad.
- Settings that come from the environment (e.g. `OLLAMA_BASE_URL`): restart
  uvicorn with the value set; settings are read once per process.

## Clean up

Kill uvicorn and Vite, `DROP DATABASE kerp_verify WITH (FORCE)`, and stop `db`
again if it was stopped before.

## Gotchas

- pnpm is not on PATH; use `npx` (or `corepack pnpm`).
- The Playwright browser cache may have been cleared; the gstack browse binary
  does not need it.
