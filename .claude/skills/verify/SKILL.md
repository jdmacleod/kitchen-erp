---
name: verify
description: Run Kitchen ERP's API and web locally against a throwaway database to observe a change at its surface (HTTP or the page), without touching the household stack.
---

# Verify a change in the running app

Never drive the household stack on :8080. Use a throwaway database on the
Compose Postgres (127.0.0.1:5433) and run the API and Vite on the host.

## Handle

```bash
# --wait, because `up -d` returns before Postgres is accepting connections: on a
# stopped db or a fresh volume the CREATE DATABASE below would race it and fail.
docker compose up -d --wait db                # note whether it was running; put it back after
set -a; eval "$(grep -E '^DB_(APP|OWNER)_PASSWORD=' .env)"; set +a   # never source the whole .env

# One database per run. A fixed name lets two runs collide: the second fails to
# create it, carries on against the first one's database, and cleanup then drops
# the other run's work.
export VERIFY_DB="kerp_verify_$$"
# Assigned before export: `export X="$(...)"` hides a failing mktemp, and an empty
# VERIFY_DATA would turn the mkdir below into `mkdir -p /receipts`.
VERIFY_DATA="$(mktemp -d)" || exit 1
export VERIFY_DATA                            # receipts and photos; /data is not writable on the host
export VERIFY_PORT=8099                       # never 8000: that is the household API's port

docker compose exec -T db psql -U kerp_owner -d postgres -c "CREATE DATABASE \"$VERIFY_DB\""
cd backend || exit 1
export DATABASE_URL="postgresql+asyncpg://kerp_app:${DB_APP_PASSWORD}@127.0.0.1:5433/$VERIFY_DB"
export MIGRATION_DATABASE_URL="postgresql+asyncpg://kerp_owner:${DB_OWNER_PASSWORD}@127.0.0.1:5433/$VERIFY_DB"
# Without these the host API keeps the container's paths and writes to /data/receipts,
# which a normal user cannot create: login works and every upload fails.
export RECEIPTS_PATH="$VERIFY_DATA/receipts" MEDIA_PATH="$VERIFY_DATA/media"
mkdir -p "$RECEIPTS_PATH" "$MEDIA_PATH"
uv run kerp migrate
uv run kerp create-admin --email verify@example.com --display-name Verify --password verify-only-pw-123
uv run uvicorn app.main:app --host 127.0.0.1 --port "$VERIFY_PORT" &

# Confirm it bound before driving anything. If uvicorn died (a port already in
# use, a bad migration), Vite would happily proxy to whatever else answers --
# on 8000 that is the household API, and the "verification" would read the
# household's own database.
for _ in $(seq 1 30); do curl -sf "http://127.0.0.1:$VERIFY_PORT/api/v1/health" >/dev/null && break; sleep 1; done
curl -sf "http://127.0.0.1:$VERIFY_PORT/api/v1/health" >/dev/null || { echo "the verification API never came up" >&2; exit 1; }

cd ../frontend || exit 1
VITE_API_TARGET="http://127.0.0.1:$VERIFY_PORT" \
  npx vite --host 127.0.0.1 --port 5179 --strictPort &
```

Sign in over HTTP with `POST /api/v1/auth/login` (JSON email/password, keep the
cookie jar), or in the browser at `http://127.0.0.1:5179/login`.

## Drive

- API: `curl -b jar "http://127.0.0.1:$VERIFY_PORT/api/v1/<route>"`.
- Pages: the gstack browse binary (`$HOME/.claude/skills/gstack/browse/dist/browse`)
  with `BROWSE_SESSION=kerp-verify`: `goto`, `fill 'input[type=email]' ...`,
  `press Enter`, `wait <sel>`, `screenshot <sel> <path>` into the scratchpad.
- Settings that come from the environment (e.g. `OLLAMA_BASE_URL`): restart
  uvicorn with the value set; settings are read once per process.

## Clean up

Kill uvicorn and Vite, drop this run's database and remove its files, and stop
`db` again if it was stopped before:

```bash
docker compose exec -T db psql -U kerp_owner -d postgres \
  -c "DROP DATABASE IF EXISTS \"$VERIFY_DB\" WITH (FORCE)"
rm -rf "$VERIFY_DATA"
```

## Gotchas

- pnpm is not on PATH; use `npx`. Not `corepack pnpm`: corepack cannot launch
  pnpm 12, which declares root-level native launchers and ships `bin/pnpm.mjs`
  while corepack looks for `bin/pnpm.cjs`.
- The Playwright browser cache may have been cleared; the gstack browse binary
  does not need it.
