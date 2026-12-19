# Architecture

This page describes the system as implemented in the code at the `ce39cd5` worktree.

## Components

### Backend API (`backend/app/`)
- **Framework:** FastAPI app created in `backend/app/main.py` (`Pantry Inventory API`, v1.0.0).
- **Config:** `backend/app/config.py` (`Settings`, pydantic-settings). Reads environment variables (e.g. `DATABASE_URL`, `VISION_PROVIDER`, `REDIS_URL`, `PANTRY_API_TOKEN`, `CORS_ORIGINS`, storage/retention settings). Defaults are safe for local dev (SQLite, debug off, CORS localhost).
- **Database layer:** SQLAlchemy models in `backend/app/db/models.py`; engine/session in `backend/app/db/database.py` and `backend/app/db/session.py`. `DATABASE_URL` selects Postgres or SQLite (`check_same_thread` is set only for SQLite).
- **API routes:** `backend/app/api/routes/` (one module per area) mounted under `/v1` in `backend/app/main.py`. See [API Reference](API-Reference).
- **Middleware:** request logging (`app/middleware/request_log.py`), shared API-token auth on write routes (`app/middleware/api_auth.py`, skips `/v1/ingest*` which uses device tokens), and rate limiting (`app/middleware/rate_limit.py`).
- **Auth:** device-token verification for ingest/device flows (`app/auth.py`, `TokenManager`); write routes use the shared `PANTRY_API_TOKEN` when configured.

### Web app (`web/`)
- **Stack:** React 18 + Vite + Tailwind + `vite-plugin-pwa` (`web/package.json`).
- **Routing/UI:** `web/src/App.jsx` defines the shell and routes for Dashboard, Inventory, Scan Barcode, Captures, Zones & ML, Review Queue, Recipes, Meal Plans, Emergency Plan, Prepping Gear, Household, Devices, and Settings (`web/src/pages/*`).
- **API access:** the web build takes `VITE_API_URL` (and `VITE_PANTRY_API_TOKEN` for the built-in client) as build-time configuration (see `docker-compose.yml` / `docker-compose.prod.yml`).

### Background workers (`backend/app/workers/`)
- **Celery app:** `backend/app/workers/celery_app.py` (`pantry_inventory`), broker/result backend from `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` (Redis). Tasks are JSON-serialized with a bounded time limit (`JOB_TIMEOUT`).
- **Capture processing:** `process_image_capture` loads a `Capture`, marks it `analyzing`, runs barcode detection/lookup and vision analysis, stores an `Observation`, updates/creates `InventoryItem` + `InventoryState`, and writes `InventoryEvent` rows. On failure it marks the capture failed and retries with backoff.
- **Batch queueing:** `process_pending_captures` queues stored captures that still have an image (`image_path IS NOT NULL`) and skips purged captures.
- **Retention:** `enforce_image_retention` (scheduled daily 03:00 UTC via beat when the worker runs with `-B`) and `cleanup_old_captures`; retention is also exposed via the admin storage endpoint.
- **Notifications:** capture processing can queue `notify_shopping_list` (`app.workers.notify`) after inventory updates.

### Vision / analysis (`backend/app/services/`)
- `backend/app/services/vision.py` selects a provider via `VISION_PROVIDER` (`hermes` default; also supports `openai`, `nvidia`, `ollama`, `mock`/`none`; `openclaw` exists as a legacy branch in code but is not the documented/supported path). The analyzer produces structured `VisionOutput` consumed by the capture worker.
- Barcode support: `app/services/barcode.py` and `app/services/barcode_detector.py` (lookup + image barcode detection).

### ESP32 capture firmware (`firmware/`)
- **Platform:** PlatformIO/Arduino ESP32-CAM firmware (`firmware/platformio.ini`, `firmware/src/main.cpp`).
- **Behavior:** on boot it determines wake reason (door GPIO, timer, or power-on), optionally captures an image (camera module), connects WiFi, uploads the image to the backend ingest endpoint (multipart form, device token), then enters deep sleep with timer + GPIO wake. Modules are split under `firmware/src/` (`camera/`, `upload/`, `power/`, `sensors/`, `net/`, etc.).
- See `firmware/PHASE_4_IMPLEMENTATION.md` for the implementation notes and request shape.

## Core data model (selected)

Defined in `backend/app/db/models.py`:

- `Device` — registered capture device (token hash, last seen/battery/RSSI).
- `Capture` — an uploaded image/event (`trigger_type`, `captured_at`, `image_path`, `status`: stored/analyzing/complete/failed, purge metadata).
- `Observation` — raw vision output + scene confidence for a capture.
- `InventoryItem` / `InventoryState` / `InventoryEvent` — canonical item, current state (count/confidence/par/expiry/location/manual flag), and change history.
- Supporting models: `Location`, `Zone` / `ZonePattern` / `ZoneDetection`, `ShoppingListItem`, `InventoryReview` / review queue models, household/nutrition/recipe/meal-plan models, barcode lookups/labels, `InventoryFlag`, `PreppingGear`.

## Data flow (capture -> observation -> inventory)

1. **Capture ingestion.** A device (or manual upload) POSTs an image to `POST /v1/ingest` (`backend/app/api/routes/ingest.py`). The device is authenticated by token; the image is stored via `app.services.storage`, a `Capture` row is created (`status=stored`), and `process_image_capture` is queued.
2. **Async analysis.** The Celery worker (`process_image_capture`) loads the capture, marks it `analyzing`, resolves the stored image path, optionally detects/looks up barcodes, runs vision analysis, and writes an `Observation` (`raw_json`, `scene_confidence`).
3. **Inventory projection.** For each detected item above the confidence gate, the worker upserts an `InventoryItem`, updates/creates `InventoryState` (count/confidence/last_seen), records an `InventoryEvent` (`event_type=seen`, delta), and marks the capture `complete`. Purged/missing images fail the capture with an explicit error.
4. **Consumption/read paths.** The web UI and agents read inventory, history, reviews, shopping, recipes/meal plans, and device health through `/v1/*` endpoints. Manual overrides and barcode/manual capture routes also feed inventory state.

## Storage and retention

- Images are written under the configured storage path (`STORAGE_PATH`, mounted as a volume in Docker). Captures keep an `image_path`; retention can purge image files (setting `image_path` NULL / recording purge time) while leaving capture records, which is why the worker skips purged stored captures.
