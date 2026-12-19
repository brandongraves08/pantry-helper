# Deployment and Operations

This page is based on `docker-compose.yml`, `docker-compose.prod.yml`, `DEPLOY_GUIDE.md`, `DEPLOYMENT_OPTIONS.md`, and `ops/OPERATIONS.md`. It intentionally omits environment-specific hostnames/IPs and secrets.

## Runtime topology (Docker Compose)

Defined in `docker-compose.yml` (dev-oriented defaults) with production overrides in `docker-compose.prod.yml`:

| Service | Role | Notes |
|---|---|---|
| `db` | PostgreSQL 15 | Health-checked (`pg_isready`); data in `postgres_data` volume. |
| `redis` | Redis 7 | Broker/cache; health-checked. |
| `backend` | FastAPI (uvicorn/gunicorn) | Serves API on port 8000; healthcheck `GET /health`. |
| `celery_worker` | Celery worker (+ beat) | Processes captures/notifications/retention; shares backend image. |
| `flower` | Celery Flower | Task monitoring UI (port 5555). |
| `web` | React/Vite build served by nginx | Web UI (port 3000 in compose). |
| `promtail` | Log shipping (optional) | Ships Docker logs to Loki per `ops/promtail-config.yml`. |

`docker-compose.prod.yml` removes exposed DB/Redis ports, sets resource limits, runs backend under gunicorn, defaults `VISION_PROVIDER` to `mock` when unset, and builds the web as a production target.

## Configuration (environment variables)

Configure via a `.env` file next to `docker-compose.yml` (see `.env.docker.example` / `.env.example` in the repo). **Never commit real secrets.**

Common variables (names only; values depend on environment):

- **Database/queue:** `DB_USER`, `DB_PASSWORD`, `DB_NAME`, `DATABASE_URL`, `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`.
- **API/security:** `PANTRY_API_TOKEN` (shared Bearer token for write routes; ingest uses device tokens), `CORS_ORIGINS`, `LOG_LEVEL`, `DEBUG`.
- **Vision:** `VISION_PROVIDER` (`mock`, `openai`, `nvidia`, `ollama`, `hermes`, etc.), provider-specific keys/URLs/models such as `OPENAI_API_KEY`/`OPENAI_MODEL`, `NVIDIA_NIM_API_KEY`/`NVIDIA_MODEL`, `HERMES_VISION_URL`/`HERMES_API_KEY`/`HERMES_MODEL`. (The compose file also contains legacy OpenClaw wiring for one deployment layout; treat provider choice as environment-specific.)
- **Web build/runtime:** `VITE_API_URL`, `VITE_PANTRY_API_TOKEN`.
- **Storage/retention:** `STORAGE_PATH`, `ENABLE_IMAGE_RETENTION`, `IMAGE_RETENTION_DAYS`, `IMAGE_RETENTION_BATCH_SIZE`, `MAX_STORAGE_MB`.
- **Notifications:** `PANTRY_DISCORD_WEBHOOK`.

## Deploy / update

Typical flow (adjust for your host/orchestration):

```bash
# 1) Configure environment
cp .env.docker.example .env
# edit .env with real values (do not commit)

# 2) Start / rebuild
docker compose up -d --build

# 3) Apply database migrations (REQUIRED on every deploy)
docker compose exec backend alembic upgrade head
```

Production-style compose:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
docker compose exec backend alembic upgrade head
```

**Important:** run `alembic upgrade head` on every deploy. A deployment once ran without migrations and broke capture/device/summary endpoints. Schema changes live under `backend/migrations/versions/`; the Alembic config is `backend/migrations/` + `backend/alembic.ini`.

## Health checks

- `GET /health` (backend) — returns overall status and dependency checks (`database`, `redis`, `storage`). It returns HTTP 200 with `status` `ok` or `degraded` (non-critical issues like Redis/storage), and HTTP 503 with `status` `critical` when the database check fails.
- Docker Compose also defines container healthchecks for db/redis/backend/worker/web/flower.
- A lightweight web check is the root page (`/`) returning 200.

## Logs and monitoring

```bash
docker compose ps
docker compose logs --tail=100 -f
docker compose logs --tail=100 -f backend
docker compose logs --tail=100 -f celery_worker
```

- Promtail can ship container logs to Loki (see `ops/promtail-config.yml` and the `promtail` service).
- Flower exposes Celery task/worker state on its configured port.
- `ops/OPERATIONS.md` contains an environment-specific runbook (host access, monitoring, Nagios/Grafana wiring) for the maintainer's deployment; keep environment-specific details out of public issues/docs.

## Backups and rollback (basics)

- **Database backup:** `backup.sh` (repo root) and the ops runbook describe scheduled backups. A manual Postgres dump can be taken with `pg_dump` against the running db container/service; store backups outside the container filesystem.
- **Restore:** restore the SQL dump into the Postgres service (e.g. `psql`), then restart services as needed.
- **Rollback:** redeploy the previous known-good image/commit, then ensure the database schema is compatible. If a migration was applied, only roll back with a reviewed Alembic downgrade plan; prefer forward fixes. Always re-run `alembic upgrade head` after deploying a revision that includes migrations.
- **Images/storage:** capture images live under the mounted storage volume (`./data/storage` by default in compose); include this volume in backup/restore planning according to your retention policy.
