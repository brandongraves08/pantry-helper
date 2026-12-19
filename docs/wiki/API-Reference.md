# API Reference

The backend exposes a FastAPI application (`backend/app/main.py`) with interactive OpenAPI docs:

- Swagger UI: `/docs`
- OpenAPI JSON: `/openapi.json`

When running locally with Docker Compose defaults, the API is typically at `http://localhost:8000`.

## Authentication model

- **Device ingest:** `/v1/ingest*` endpoints authenticate devices by device token (see `backend/app/api/routes/ingest.py` and `backend/app/auth.py`).
- **Write routes:** `APIAuthMiddleware` enforces a shared Bearer token (`PANTRY_API_TOKEN`) on write routes when configured (dev mode allows writes if unset). Do not hardcode tokens.
- **Read routes:** generally unauthenticated in the current codebase unless protected by deployment infrastructure.

## Endpoint groups (by route module)

Routes are mounted under `/v1` in `backend/app/main.py`. The authoritative schemas/parameters are the OpenAPI docs; this table points to the implementing modules.

| Tag / group | Module | Purpose (high level) |
|---|---|---|
| ingest | `backend/app/api/routes/ingest.py` | Device image ingest (`POST /v1/ingest`) and device barcode ingest (`POST /v1/ingest/barcode`). |
| inventory | `backend/app/api/routes/inventory.py` | List inventory, manual overrides, item image, CSV export, history. |
| advanced_inventory | `backend/app/api/routes/advanced_inventory.py` | Stats, per-item history, low-stock/stale views, recent changes, export, consumption, supply forecast. |
| devices | `backend/app/api/routes/devices.py` | Device CRUD, health, and device capture listing. |
| admin | `backend/app/api/routes/admin.py` | Admin stats/diagnostics, manual capture processing, queue/task/worker inspection, storage cleanup. |
| shopping | `backend/app/api/routes/shopping.py` | Shopping list items and recompute. |
| reviews | `backend/app/api/routes/reviews.py` | Review queue create/list/approve/reject. |
| captures | `backend/app/api/routes/captures.py` | List captures, manual capture upload, capture detail/image. |
| zones | `backend/app/api/routes/zones.py` | Spatial zones and zone pattern/learning endpoints. |
| household | `backend/app/api/routes/household.py` | Household members, restrictions, nutrition profiles. |
| barcode | `backend/app/api/routes/barcode.py` | Pantry barcode label creation, lookup, linking, add-to-inventory. |
| agent | `backend/app/api/routes/agent.py` | Agent-oriented summaries (low stock, expiring, review queue, summary). |
| detections | `backend/app/api/routes/detections.py` | Capture detection listing/feedback/confirm/reject flows. |
| nutrition | `backend/app/api/routes/nutrition.py` | Nutrition lookup and per-item nutrition get/set. |
| recipes | `backend/app/api/routes/recipes.py` | Recipe CRUD, suggestions, shopping needs. |
| meal_plans | `backend/app/api/routes/meal_plans.py` | Meal plan CRUD, entries, plan verification against inventory. |
| inventory_verify | `backend/app/api/routes/inventory_verify.py` | Unverified items, verify action, HEB enrichment status/trigger. |
| flags | `backend/app/api/routes/flags.py` | Inventory item flags (report/list/resolve) for agent/human correction workflows. |
| gear | `backend/app/api/routes/gear.py` | Prepping gear CRUD (separate from food inventory). |

## Operational endpoint

- `GET /health` — service/dependency health (database/redis/storage). Returns 503 on critical DB failure; see [Deployment and Operations](Deployment-and-Operations).

## Notes

- The OpenAPI spec is the source of truth for request/response schemas. The Pydantic/SQLAlchemy models live under `backend/app/models/` and `backend/app/db/models.py`.
- Some write routes rely on middleware-level auth rather than per-route OpenAPI security declarations (a known gap; see [Roadmap](Roadmap)).
