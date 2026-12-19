# Testing and QA

## Automated tests

### Backend (pytest)

```bash
cd backend
python -m pytest -q
```

- Test suite lives in `backend/tests/`.
- `backend/pytest.ini` configures pytest options.
- CI (`.github/workflows/cicd.yml`) runs backend lint/format checks and pytest with coverage against Postgres + Redis services.
- At commit `ce39cd5` (the documented baseline for this wiki), the backend suite was **262 passing tests**.

### Web (Vitest + build)

```bash
cd web
npm ci
npx vitest run
npm run build
```

- Test script: `npm test` / `vitest run` (`web/package.json`).
- At commit `ce39cd5`, the web suite was **42 passing tests** and the production build completed.

## What the suites cover (high level)

- **Backend:** API route behavior (inventory, devices, captures, ingest, reviews, shopping, zones, nutrition/recipes/meal plans, agent endpoints, flags/gear, etc.), worker/capture processing behavior, migrations/model assumptions, and regression cases around auth/validation.
- **Web:** component/page rendering and interaction tests (Vitest + Testing Library/jsdom) for key UI flows.

Use the test files under `backend/tests/` and `web/src/` as the authoritative map of covered cases.

## End-to-end verification checklist

For changes that affect the capture pipeline or deployments, verify the real path:

1. Start the stack (`docker compose up -d --build`) and apply migrations (`docker compose exec backend alembic upgrade head`).
2. Confirm `GET /health` reports `ok` (or expected `degraded` with explanation).
3. Register/confirm a device (or use manual capture) and ingest an image (`POST /v1/ingest` / manual capture route).
4. Confirm the capture transitions from stored -> analyzing -> complete/failed with a visible observation/error.
5. Confirm inventory state/history updates and the web UI reflects the change.
6. For barcode flows, confirm label creation/lookup/add-to-inventory behavior.
7. For retention/worker changes, confirm Celery worker/beat logs and task outcomes.

## Reporting bugs

When filing a bug, include:

- Commit SHA / version and whether it was running via Docker Compose or local dev.
- Exact endpoint/UI action, request payload shape (redact secrets/tokens), and response/status.
- Relevant logs: `docker compose logs backend` / `celery_worker` (or local uvicorn/celery output).
- `GET /health` output and whether `alembic upgrade head` was run.
- For capture issues: capture ID/status, whether the image file exists or was purged, and worker error message.
- Reproduction steps and expected vs actual behavior.

Do not include secrets, API tokens, real `.env` values, or environment-specific private hostnames/IPs in public reports.
