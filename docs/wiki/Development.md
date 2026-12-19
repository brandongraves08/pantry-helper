# Development

## Repository layout

- `backend/` — FastAPI app (`app/`), Celery workers (`app/workers/`), Alembic migrations (`migrations/`), tests (`tests/`), scripts.
- `web/` — React + Vite + Tailwind PWA (`src/`, `public/`).
- `firmware/` — ESP32-CAM PlatformIO/Arduino firmware (`src/`, `platformio.ini`).
- `docs/` — project docs (runbooks, plans, screenshots).
- `ops/` — operations assets (runbook, promtail config, helper scripts).
- `docker-compose.yml` / `docker-compose.prod.yml` — local/prod-style stack definitions.
- `Makefile` — convenience targets for common dev/test/docker tasks.

## Prerequisites

- Python 3.11+ (backend)
- Node.js (web)
- Docker + Docker Compose (recommended for full-stack parity)
- Optional: Redis/Postgres locally if not using Docker; SQLite works for basic backend dev

## Local backend setup

```bash
# from repo root
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt

# configure environment
cp backend/.env.example backend/.env
# edit backend/.env as needed (e.g. DATABASE_URL, VISION_PROVIDER, PANTRY_API_TOKEN)

# run migrations (required when using a persistent DB)
cd backend
alembic upgrade head

# start API
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

For the full stack (db/redis/worker/web) use Docker:

```bash
cp .env.docker.example .env
docker compose up -d --build
docker compose exec backend alembic upgrade head
```

## Local web setup

```bash
cd web
npm ci
npm run dev
```

Set `VITE_API_URL` to point at the backend (defaults are documented in compose/env examples).

## Tests and checks

Backend (pytest):

```bash
cd backend
# activate your venv first
python -m pytest -q
```

Or via Makefile targets (e.g. `make backend-test`, `make test`).

Web:

```bash
cd web
npm ci
npx vitest run
npm run build
```

## Working conventions

- Read code before changing behavior; keep API/schema changes paired with migrations and tests.
- Do not commit secrets or real `.env` files. Use the `*.example` env files.
- Prefer running tests in a clean environment/venv; a stale local `pantry.db` can cause misleading SQLite schema errors (see [Troubleshooting](Troubleshooting)).
- For capture/pipeline changes, verify against a real or mock-vision flow end to end (upload/ingest -> worker processing -> inventory state).
