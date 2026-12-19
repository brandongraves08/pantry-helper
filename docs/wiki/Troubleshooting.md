# Troubleshooting

Real failure modes seen in this project and where to look.

## `no such column` / schema mismatch in tests or local runs

**Symptom:** SQLite errors like `no such column: ...` when running tests or starting locally.

**Cause:** a stale local `pantry.db` (or an unmigrated database) whose schema does not match the current models/migrations.

**Fix:**
- For local SQLite dev, remove or move aside the stale `pantry.db` and re-run migrations / let the app recreate as appropriate for your workflow.
- Prefer a clean test DB/venv. Run backend tests from `backend/` with the project venv (`python -m pytest -q`).
- For Postgres environments, run migrations: `docker compose exec backend alembic upgrade head`.

## Missing DB migrations cause 500s after deploy

**Symptom:** API endpoints (including capture/device/summary-related paths) return 500s after deploying new code.

**Cause:** code expects schema changes that were not applied.

**Fix:** run `alembic upgrade head` on every deploy (see [Deployment and Operations](Deployment-and-Operations)). A deployment once ran without migrations and broke capture/device/summary endpoints. Confirm with `GET /health` and API logs.

## Celery worker fails to start / kombu & redis-py version mismatch

**Symptom:** worker crashes or errors on startup related to kombu/redis compatibility.

**Cause:** `kombu` 5.6+ requires a newer `redis-py` than the version pinned by this project.

**Fix:** keep the compatible pins in `backend/requirements.txt` (Celery 5.3.x with `kombu==5.3.6` and `redis==5.0.1` as currently pinned). If upgrading Celery/redis, validate the worker boots and can consume tasks.

## Capture stays unprocessed / purged image errors

**Symptom:** capture is `stored` but never analyzed, or processing fails with "Image already purged by retention" / missing image file.

**Cause:** retention purged the image file (`image_path` NULL / file removed) or storage is missing/corrupted.

**Fix:**
- `process_pending_captures` intentionally skips stored captures whose `image_path` is NULL (they can never be analyzed). This is logged as `skipped_purged`.
- Check capture status/error via the captures API and worker logs.
- Verify `STORAGE_PATH` is mounted and writable; check retention settings (`ENABLE_IMAGE_RETENTION`, `IMAGE_RETENTION_DAYS`, `MAX_STORAGE_MB`).
- For new captures, ensure the ingest request stored an image and the worker has access to the same storage volume.

## CORS / web cannot reach API

**Symptom:** browser blocks requests or the web UI points at the wrong backend.

**Cause:** `CORS_ORIGINS` does not include the web origin, or `VITE_API_URL` was baked with the wrong value.

**Fix:**
- Set `CORS_ORIGINS` to the deployed web origin(s) (comma-separated) in the backend environment.
- Rebuild the web with the correct `VITE_API_URL` (Vite env is build-time in the Docker image).
- Confirm the backend is reachable and `GET /health` responds.

## Auth / 401 / 403 on writes

**Symptom:** write requests fail with unauthorized/forbidden.

**Cause:** missing/incorrect `PANTRY_API_TOKEN` Bearer token for write routes, or invalid device token for ingest.

**Fix:**
- For device ingest, verify the device token matches the registered device.
- For UI/API writes, configure the same `PANTRY_API_TOKEN` on backend and web build (`VITE_PANTRY_API_TOKEN`) where appropriate. Do not expose secrets in public docs/issues.

## Vision provider errors

**Symptom:** captures fail during analysis with provider/configuration errors.

**Cause:** `VISION_PROVIDER` selected but required provider env vars/keys/endpoint are missing.

**Fix:** set the provider-specific env vars (`OPENAI_API_KEY`, `NVIDIA_NIM_API_KEY`, `HERMES_VISION_URL`/`HERMES_API_KEY`, etc.) or use `mock` for local/testing. Check worker logs for the provider initialization error.
