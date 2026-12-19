# Phase 5 backend residuals — scoped specification

Status: **specification only** (no product code changes in this card)
Author: `plan` (Kanban card `t_5333c420`)
Parent plan: `t_2d5585c6` — *Plan Phase 5 backend residuals (devices API, retention/cleanup, admin, tests)*
Repository: `https://github.com/brandongraves08/pantry-helper` (workspace `/root/pantry-helper`)

---

## 0. Purpose and ground truth

This document scopes the *residual* work for three Phase 5 backend areas: the devices API,
image retention/cleanup, and the admin API. It is the contract the three implementation
cards and the QA card are verified against.

### 0.1 Reality check (read this first)

The three areas are **already implemented in the repository**. They were merged from
parallel branches ahead of this plan card, and the roadmap rows still say "TODO". This
spec therefore does **not** ask anyone to re-implement them. It scopes the gaps between
the existing code and a defensible, tested, safe implementation.

Baseline evidence (run in this workspace on the current HEAD):

```
cd /root/pantry-helper/backend
./venv/bin/python -m pytest tests/test_devices.py tests/test_admin.py -q
# 25 passed, 17 warnings in 5.96s
```

Existing surfaces (all under `backend/`):

| Area | Existing code | Existing tests |
|---|---|---|
| Devices API | `app/api/routes/devices.py` (468 lines, 7 routes) | `tests/test_devices.py` |
| Storage / retention | `app/services/storage.py` (247 lines), `app/workers/retention.py` (235 lines), Celery beat task in `app/workers/celery_app.py` | **none** |
| Admin API | `app/api/routes/admin.py` (391 lines, 11 routes) | `tests/test_admin.py` (2 tests) |

### 0.2 Cards this spec governs

| Card | Assignee | Scope |
|---|---|---|
| `t_c66d6417` | forge | Device API residuals (§1) |
| `t_33952de1` | forge | Retention/cleanup residuals (§2) |
| `t_b0a379d1` | forge | Admin API residuals (§3) |
| `t_43099b22` | judge | Independent QA against §1–§3 acceptance criteria and §5 checklist |

The root card `t_2d5585c6` wakes when all four children are done.

### 0.3 Out of scope

- **Deployment is out of scope.** The Pantry Helper guest (**CT301**) is parked. Any deploy
  step later needs a boot-on-demand plan and **Brandon's explicit go**. No deploy card is
  authorized from this work, and no worker may install cron jobs, restart services, or
  touch CT301/docker-compose/env files as part of these cards.
- Frontend changes. (`web/` is read-only context; the devices page already consumes the
  existing endpoints.)
- Replacing the authentication model (§0.4).
- Firmware changes.

### 0.4 Cross-cutting decisions (orchestrator-owned; do not re-litigate in a child card)

These are decisions a sibling worker cannot see from another card, so they are fixed here.

- **D1 — Paths.** The auto-decomposer card bodies use shorthand paths such as
  `/root/pantry-helper/devices.py`. The real paths are under `backend/`. Always use the
  exact paths in this document.
- **D2 — Authorization model.** This application has **no user or admin role model**. It is
  a single-household LAN app. Mutating requests are protected by
  `app/middleware/api_auth.py` (`APIAuthMiddleware`, shared `PANTRY_API_TOKEN` bearer
  token, `/v1/ingest*` exempt); reads are unauthenticated. There is no such thing as a
  "non-admin caller" to reject. Do **not** invent an admin role, JWT, or per-user
  ownership in these cards. Tests must cover *write without token → 401* and *read
  without token → 200*, following `tests/test_api_auth.py`. A future admin-token gate is
  a separate card (see §6).
- **D3 — Device `enabled` field.** `DeviceUpdate.enabled` exists in the schema but the
  `Device` model has no column, so PATCH silently ignores it. Do **not** add a column in
  this workstream. Remove `enabled` from `DeviceUpdate`, set
  `model_config = ConfigDict(extra="forbid")` on it, and document device disable/enable as
  a follow-up (§6). A PATCH containing `enabled` must now return 422, not silently succeed.
- **D4 — Retention keeps capture rows.** `captures.image_path` is `NOT NULL`, and the
  current retention code assigns `None` to it (a latent `IntegrityError`). Retention must
  preserve the capture metadata for auditability: add `image_purged_at` and make
  `image_path` nullable via migration `011` (§2.7). Purge = delete the file, then set
  `image_path = NULL`, `image_purged_at = <utcnow>`.
- **D5 — Deleting a device with dependents.** `DELETE /v1/devices/{id}` currently calls
  `db.delete(device)` while captures/zones reference it. On PostgreSQL this raises an
  FK error (500); on SQLite (tests) it silently orphans rows. Default behavior becomes
  **409 Conflict**; `?force=true` performs an explicit, counted cleanup (§1.4).
- **D6 — Deployment.** As §0.3. Tests run locally against SQLite/in-memory only.
- **D7 — Celery beat schedule** stays daily at 03:00 UTC. No cron-string setting is added.
- **D8 — Test clients.** Never construct `TestClient(app)` at module import time (it
  bypasses the `get_db` override). Always take the `client` fixture from
  `backend/tests/conftest.py`. `tests/test_devices.py` currently has a dead module-level
  `client = TestClient(app)`; remove it.

### 0.5 Common conventions

- **Error envelope:** FastAPI default `{"detail": "<message>"}` via `HTTPException`. Keep
  it. For the new 409 cases, start `detail` with the stable token
  `DEVICE_HAS_DEPENDENTS: ` so callers can branch on it; tests assert status code first
  and the token second.
- **Success shapes:** keep the existing per-route dicts/response models. Do not rename
  fields that the web client already reads.
- **Time:** DB columns are naive UTC in SQLite. Use a single `_utcnow()` helper returning
  `datetime.utcnow()` in touched modules; do not mix aware and naive datetimes in a
  comparison.
- **Logging:** `logger = logging.getLogger(__name__)`; structured extras are encouraged
  (`logger.info("...", extra={"action": ..., "count": ...})`), never secrets/tokens.
- **Scoped commits:** each card changes only its own files plus strictly necessary wiring,
  and makes one scoped commit with the test output in the handoff.

---

## 1. Device API residuals

Card: `t_c66d6417` · Assignee: forge

### 1.1 Goal

Make the devices API safe and honest: no orphaned rows on delete, no silent field
ignores, validated inputs (including path-safe `device_id`), bounded pagination, and test
coverage for authorization/validation/not-found paths.

### 1.2 Files touched (exact)

- `backend/app/api/routes/devices.py`
- `backend/app/models/schemas.py` (device schemas only: `DeviceCreate`, `DeviceUpdate`,
  `DeviceResponse` if a field is added)
- `backend/tests/test_devices.py`
- `backend/app/services/storage.py` **only** if a filename-sanitization helper is needed
  for `device_id` (coordinate with §2's storage work; path-safety there covers the same
  helper).

No DB migration. No model change (D3).

### 1.3 Interface

Existing routes (all prefixed `/v1`, unchanged unless stated):

| Method | Path | Change |
|---|---|---|
| GET | `/devices` | Validate `skip >= 0`, `1 <= limit <= 100` (422 otherwise) |
| POST | `/devices` | Validate `name` (1–100 chars, stripped) and `device_id` pattern; keep 200 (do not churn to 201) |
| GET | `/devices/{device_id}` | unchanged (404 on unknown) |
| PATCH | `/devices/{device_id}` | `enabled` removed; `extra="forbid"`; 404 on unknown |
| DELETE | `/devices/{device_id}` | 409 when dependents exist; `?force=true` explicit cleanup |
| GET | `/devices/{device_id}/health` | unchanged |
| GET | `/devices/{device_id}/captures` | `status` validated against the enum; `days` already 1–90 |

Validation rules:

- `DeviceCreate.name`: `Field(min_length=1, max_length=100)` after strip; whitespace-only
  is rejected (422).
- `DeviceCreate.device_id`: optional, regex `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`. Rationale:
  `device_id` is interpolated into image filenames (`{device_id}_{capture_id}.jpg`), so
  `/`, `..`, or whitespace is a path-traversal hazard. Reject with 422.
- `GET /devices/{id}/captures?status=`: one of `stored|analyzing|complete|failed`
  (`Literal[...]` or regex). Invalid → 422, not an empty list.

DELETE semantics:

- Count dependents: captures, zones, and any other rows FK-referencing the device.
- If any exist and `force` is false → **409** with
  `detail="DEVICE_HAS_DEPENDENTS: device '<id>' has <n> captures and <m> zones; retry with ?force=true"`.
- `force=true`: within one transaction, delete `vision_results` for the device's captures,
  set `inventory_events.capture_id = NULL` for those captures, delete the captures, delete
  the device's zones, then delete the device. Delete each capture's image file through
  `StorageManager.delete_image` (ignore already-missing files). Return counts:
  `{"success": true, "deleted": {"device": 1, "captures": n, "vision_results": n, "zones": n, "images": n}}`.
- On rollback the device must still exist (test this).

### 1.4 Acceptance criteria

- **DEV-AC-1** Deleting a device that has captures returns 409 (no `force`) and leaves the
  device, captures, and image files intact.
- **DEV-AC-2** `DELETE ...?force=true` removes the device, its captures, their vision
  results and zones, nulls `inventory_events.capture_id`, deletes existing image files, and
  returns non-zero counts. No FK violation and no orphaned rows remain (assert by query).
- **DEV-AC-3** A PATCH body containing `enabled` returns 422; a PATCH with `name` updates
  it and returns the updated `DeviceResponse`; an empty body is a 200 no-op.
- **DEV-AC-4** Creating a device with `device_id="../../etc"` (or containing `/`, `..`,
  spaces) returns 422 and creates nothing.
- **DEV-AC-5** Creating a device with an empty/whitespace name returns 422; duplicate
  `device_id` returns 409.
- **DEV-AC-6** `GET /devices?limit=0`, `limit=101`, `skip=-1` return 422; a valid request
  returns exactly `limit` items and `total` equal to the table count.
- **DEV-AC-7** `GET /devices/{id}/captures?status=bogus` returns 422; valid statuses filter
  correctly; unknown device returns 404.
- **DEV-AC-8** With the shared token enforced (monkeypatch `api_auth._EXPECTED`), POST,
  PATCH and DELETE on `/v1/devices*` return 401 without the bearer token and succeed with
  it; GET remains 200 without a token.
- **DEV-AC-9** `tests/test_devices.py` has no module-level `TestClient(app)`; every test
  uses the `client` and `db` fixtures.
- **DEV-AC-10** `pytest tests/test_devices.py -q` passes, and the full suite has no new
  failures.

### 1.5 Test plan

Unit/integration (FastAPI TestClient against in-memory SQLite via conftest):

- Fixtures: `client`, `db`; helper `make_device()` (POST) and `make_capture(device, path)`
  inserting `Capture` rows with real files under `tmp_path` storage.
- Cases: one test per AC above, plus 404s for PATCH/health/captures on unknown device,
  `force=true` rollback (monkeypatch `db.commit` to raise → 500/rollback, device still
  present), and pagination slicing with 3 devices.
- Authorization cases follow `tests/test_api_auth.py` (monkeypatch
  `app.middleware.api_auth._EXPECTED`, never set real env tokens).
- Edge cases: zero devices (empty list `total=0`), device with no captures, capture with
  a missing image file (force delete still succeeds).

### 1.6 Migration/backfill

None. `device_id` validation applies to new requests only; existing IDs that violate the
pattern must still be readable (note: GET/PATCH/DELETE path params are not re-validated by
this change).

### 1.7 Dependencies

Independent of §2 and §3, except that path-safety helper work in `storage.py` overlaps with
`t_33952de1`. If both cards land changes in `storage.py`, they must be tiny and
non-conflicting; the QA card checks for scope creep.

---

## 2. Retention service and scheduled cleanup

Card: `t_33952de1` · Assignee: forge

### 2.1 Goal

Make image retention correct, bounded, observable, and safe to run twice or concurrently:
it currently writes `NULL` into a `NOT NULL` column, has no dry-run, no batching, no lock,
no per-batch commits, and no tests.

### 2.2 Files touched (exact)

- `backend/app/workers/retention.py`
- `backend/app/services/storage.py`
- `backend/app/config.py` (retention settings)
- `backend/app/workers/celery_app.py` (only: respect the enable flag; keep the 03:00 UTC schedule)
- `backend/app/db/models.py` (`Capture.image_path` nullable, `Capture.image_purged_at`)
- `backend/migrations/versions/011_capture_image_purged.py` (new; `down_revision = "010"`)
- `backend/tests/test_retention.py` (new)
- `backend/tests/test_storage.py` (new)
- `docs/OPERATIONS_RUNBOOK.md` (document the settings and a manual dry-run command)

### 2.3 Parameters and defaults

| Setting | Default | Meaning |
|---|---|---|
| `ENABLE_IMAGE_RETENTION` | `true` | Celery beat task is a no-op returning `{"skipped": true}` when false |
| `IMAGE_RETENTION_DAYS` | `30` | Delete images for captures older than this (strict `<` cutoff). Bounds 1–365 |
| `IMAGE_RETENTION_BATCH_SIZE` | `200` | Rows loaded and committed per batch. Bounds 1–1000 |
| `MAX_STORAGE_MB` | `5000` | Quota checked by `check_storage_quota`; over-quota triggers a retention run |
| Failed-capture retention | `7` days (argument default) | `cleanup_failed_captures(days=7)` unchanged default |

All settings are read from `app.config.settings` (pydantic-settings, env-overridable).
Remove the duplicate `os.getenv` read in `RetentionPolicyEnforcer.DEFAULT_RETENTION_DAYS`;
construct the enforcer from settings (`RetentionPolicyEnforcer(retention_days=None,
batch_size=None)` → falls back to settings).

### 2.4 Interface

`backend/app/workers/retention.py`:

```python
def enforce_retention(self, dry_run: bool = False) -> dict
def cleanup_failed_captures(self, days: int = 7, dry_run: bool = False) -> dict
def check_storage_quota(self, max_storage_mb: int | None = None) -> dict
```

Return shape (both enforce and failed-cleanup):

```json
{
  "success": true,
  "dry_run": false,
  "skipped": false,
  "cutoff": "2026-11-17T03:00:00",
  "scanned": 120,
  "purged": 118,
  "missing": 2,
  "errors": 0,
  "freed_mb": 34.7,
  "batches": 1,
  "duration_ms": 812
}
```

On lock contention: `{"success": true, "skipped": true, "reason": "already_running", ...}`.
On fatal error: `success: false`, `error: "<message>"`, plus whatever progress was committed.

`StorageManager` additions (keep existing methods' signatures):

- `is_image_path_safe(image_path: str) -> bool` / internal `_resolve(image_path)` that
  rejects absolute paths and any path escaping `storage_path` (`..`, symlink escape via
  `Path.resolve()` + `is_relative_to`). `delete_image` and `get_image_size` use it and
  return `False`/`0` for unsafe paths (log a warning; never raise).
- `cleanup_orphaned_images(dry_run: bool = False) -> dict` (was `-> int`; keep a
  backwards-compatible `deleted_count` key). Fix the `finally: db.close()` that raises
  `UnboundLocalError` when `SessionLocal()` itself fails: initialize `db = None` and guard.

### 2.5 Algorithm

`enforce_retention(dry_run)`:

1. Acquire a **run lock**: `pg_try_advisory_lock(<constant>)` on the same session when the
   dialect is PostgreSQL; otherwise `fcntl.flock(LOCK_EX | LOCK_NB)` on
   `<STORAGE_PATH>/.retention.lock`. If not acquired → skipped result. Release in
   `finally` (unlock / close fd).
2. `cutoff = _utcnow() - timedelta(days=retention_days)`.
3. Loop: select `Capture` where `captured_at < cutoff AND image_path IS NOT NULL`
   ordered by `captured_at ASC` limit `batch_size`.
4. Per row: `size = get_image_size(path)`; `deleted = delete_image(path)`.
   - deleted true → `purged += 1`, `freed_bytes += size`
   - deleted false and file absent → `missing += 1` (still mark purged)
   - exception → `errors += 1`, leave the row untouched
   - mark `image_path = None`, `image_purged_at = _utcnow()` for purged/missing rows
   - `dry_run`: do none of the file/DB writes; only count `scanned`, `would_purge`,
     `freed_bytes`.
5. Commit per batch (not one commit at the end). A failed commit rolls back that batch and
   increments `errors`; earlier batches stay committed. Stop when a batch returns fewer
   than `batch_size`.
6. Log one summary line per run with counts per entity (`captures`), errors, duration.

Guarantees:

- **Never touches** rows with `captured_at >= cutoff` or `image_path IS NULL`.
- **Idempotent:** a second run purges 0 because `image_path` is NULL.
- **Concurrent-safe:** second concurrent run returns `skipped`.
- **Empty dataset:** returns zeros, success true.
- Capture rows and all dependent audit rows are preserved (D4).

`check_storage_quota` uses `settings.MAX_STORAGE_MB` when the argument is omitted, and its
cleanup call is a real (non-dry) `enforce_retention()`.

Celery task `enforce_image_retention` (in `celery_app.py`) returns `{"skipped": true}` when
`settings.ENABLE_IMAGE_RETENTION` is false, otherwise logs and returns the enforcer result.

### 2.6 Acceptance criteria

- **RET-AC-1** A capture at `cutoff - 1s` is purged; one at `cutoff + 1s` is untouched
  (file still exists, `image_path` unchanged); one exactly at `cutoff` is untouched.
- **RET-AC-2** `dry_run=True` deletes no file and writes nothing to the DB (row state and
  file set identical before/after), while reporting the correct would-purge count and bytes.
- **RET-AC-3** Running twice: first purges N, second purges 0 and leaves everything else
  unchanged (idempotent).
- **RET-AC-4** With `batch_size=2` and 5 expired captures, all 5 are purged and the query
  is issued in 3 batches (assert via a counting wrapper or query count).
- **RET-AC-5** A capture whose file is already missing is marked purged
  (`image_path IS NULL`, `image_purged_at` set) and counted as `missing`, not `errors`.
- **RET-AC-6** If deleting one capture's file raises, that capture keeps its
  `image_path`, `errors == 1`, and the other expired captures are still purged.
- **RET-AC-7** If a batch commit raises, that batch is rolled back (its rows keep their
  paths) and the function returns `success: false` with the error message; already
  committed batches remain purged.
- **RET-AC-8** While the lock is held by another run, `enforce_retention()` returns
  `skipped: true` and deletes nothing; after release a run proceeds.
- **RET-AC-9** Empty `captures` table returns success with all counts 0 (no exception).
- **RET-AC-10** `delete_image("../outside.txt")` and an absolute path return False and do
  not remove the target file; `get_image_size` returns 0 for the same inputs.
- **RET-AC-11** `cleanup_orphaned_images()` does not raise when `SessionLocal()` fails
  (returns `deleted_count: 0`), and with `dry_run=True` deletes no files.
- **RET-AC-12** Over-quota `check_storage_quota` triggers a real retention run and reports
  the freed MB; under-quota does not call retention (assert via monkeypatch).
- **RET-AC-13** `pytest tests/test_retention.py tests/test_storage.py -q` passes, and the
  alembic upgrade from `010` to `011` runs cleanly on a fresh SQLite DB.

### 2.7 Migration `011_capture_image_purged`

```python
revision = "011"
down_revision = "010"
# upgrade:
#   alter captures.image_path -> nullable=True
#   add column captures.image_purged_at DateTime(timezone=True) nullable
#   create index ix_captures_image_purged_at? optional; only if the retention query uses it
# downgrade: reverse (delete rows with NULL image_path? no: downgrade fails if NULL rows exist;
#            document that downgrade requires a data backfill)
```

Backfill: none needed (`image_purged_at` is NULL for all existing rows). Readers of
`image_path` must tolerate NULL: grep every use (`app/api/routes/*`, `app/services/*`,
`app/workers/*`) and add a guard/test where a NULL would crash (e.g. image-serving
routes must return 404, not TypeError).

### 2.8 Test plan

`tests/test_retention.py` fixtures:

- `db_factory`: the in-memory engine/session factory from `conftest` (expose it or build a
  local `create_engine("sqlite://", StaticPool)` + `Base.metadata.create_all`).
- `tmp_storage`: `tmp_path` + monkeypatch `settings.STORAGE_PATH`, reset the
  `storage._storage_manager` singleton to None.
- monkeypatch `app.workers.retention.SessionLocal` to `db_factory`, and
  `get_retention_enforcer()` singleton to None between tests.
- helper `make_capture(age_days, status="complete", with_file=True)`.

Cases: one per AC; plus file-vs-row consistency after purge; failed-capture cleanup only
touches `status="failed"` older than `days`; quota under/over.

`tests/test_storage.py`: path traversal (relative `../`, absolute, symlink), missing file
delete, stats on empty and populated dirs, orphan cleanup with and without dry_run,
`SessionLocal` failure path.

### 2.9 Dependencies

- Depends on nothing from §1 or §3 at runtime.
- Migration `011` is the only migration in this workstream; `010_inventory_flags` is the
  current head. Do **not** create a second migration in another card.
- `storage.py` is shared with §1 (path safety). Keep changes separable.

---

## 3. Enhanced admin API

Card: `t_b0a379d1` · Assignee: forge

### 3.1 Goal

Round out the admin surface for operations and make the destructive maintenance endpoints
safe to invoke (dry-run, validated parameters, audit logging) with real test coverage.
Authorization remains the shared-token model (D2).

### 3.2 Files touched (exact)

- `backend/app/api/routes/admin.py`
- `backend/app/services/storage.py` (only for `cleanup_orphaned_images(dry_run=...)`, shared with §2)
- `backend/app/workers/retention.py` (only via the `dry_run` parameters from §2)
- `backend/tests/test_admin.py`
- `docs/OPERATIONS_RUNBOOK.md` (endpoint table)

No migration, no auth middleware change.

### 3.3 Interface

Existing routes (prefix `/v1`): `GET /admin/stats`, `POST /admin/process-capture/{id}`,
`POST /admin/process-pending`, `GET /admin/task-status/{id}`,
`POST /admin/cancel-task/{id}`, `GET /admin/queue-info`, `GET /admin/storage/stats`,
`POST /admin/storage/cleanup`, `POST /admin/storage/cleanup-failed`,
`POST /admin/storage/check-quota`, `POST /admin/storage/cleanup-orphans`.

Changes:

| Route | Change |
|---|---|
| `POST /admin/storage/cleanup` | add `dry_run: bool = Query(False)`; pass through to `enforce_retention`; return its full report |
| `POST /admin/storage/cleanup-failed` | add `dry_run: bool = Query(False)`; `days: int = Query(7, ge=1, le=365)` |
| `POST /admin/storage/cleanup-orphans` | add `dry_run: bool = Query(False)`; return `{"success", "deleted_count", "dry_run", "orphans": [...]}` |
| `POST /admin/storage/check-quota` | `max_storage_mb: int = Query(None, ge=1, le=1_000_000)` |
| `GET /admin/task-status/{id}` | unknown task → 404 (not a 200 with `state: "UNKNOWN"`) |
| `GET /admin/storage/stats` | unchanged shape + `quota_limit_mb`, `over_quota` |

New routes:

| Route | Response |
|---|---|
| `GET /admin/diagnostics` | `{"timestamp", "status": "ok"\|"degraded", "database": {"ok", "latency_ms", "error"?}, "storage": {"ok", "total_size_mb", "file_count", "free_bytes"}, "queue": {"ok", "pending"}, "workers": {"ok", "active_count"}, "version"}`. Returns **200** when the DB check passes, **503** when it fails (other checks only set flags). |
| `GET /admin/db-stats` | `{"tables": {name: {"rows": n}}, "total_rows": n, "database_size_bytes": n?}` for a fixed allowlist only: `devices, captures, vision_results, inventory_items, inventory_states, inventory_events, zones, recipes, meal_plans`. No table name parameter (no SQL injection surface). Missing tables are reported as 0 with `"error"`. |
| `GET /admin/workers` | `{"available": bool, "workers": [{"name", "active", "processed", "status"}]}` using `celery_app.control.inspect(timeout=1.0)`. Broker down → 200 with `available: false` and `workers: []` (never 500, never hang). |

### 3.4 Authorization and validation

- All `/v1/admin/*` writes (POST/PATCH/DELETE) are protected by `APIAuthMiddleware` when
  `PANTRY_API_TOKEN` is set; GETs are open (D2). Tests must assert 401 for POSTs without a
  token and 200 for GETs, not a role check.
- Every new/changed Query parameter is bounded as above (422 on violation).
- Destructive endpoints (`cleanup`, `cleanup-failed`, `cleanup-orphans`, `check-quota`,
  `cancel-task`) emit one structured log line per call:
  `logger.info("admin_action", extra={"action": ..., "dry_run": ..., "result": {...}})`
  (no secrets). Tests assert via `caplog`.

### 3.5 Acceptance criteria

- **ADM-AC-1** `POST /admin/storage/cleanup?dry_run=true` deletes no files/rows, while
  `dry_run=false` deletes the expired ones; both return the full report shape.
- **ADM-AC-2** `POST /admin/storage/cleanup` without a bearer token (token enforced) → 401;
  `GET /admin/storage/stats` without a token → 200.
- **ADM-AC-3** `days=0` and `days=400` on cleanup-failed → 422; `max_storage_mb=0` on
  check-quota → 422.
- **ADM-AC-4** `GET /admin/task-status/does-not-exist` → 404.
- **ADM-AC-5** `GET /admin/diagnostics` returns 200 with `status: "ok"` and all documented
  keys on a healthy test DB; when the DB dependency raises, returns 503 with
  `database.ok == false`.
- **ADM-AC-6** `GET /admin/db-stats` returns exactly the allowlisted table names (no
  arbitrary query parameter) and plausible row counts after seeding fixtures.
- **ADM-AC-7** `GET /admin/workers` returns 200 with `available: false` when the Celery
  broker is unreachable (monkeypatched inspect) and does not raise.
- **ADM-AC-8** Each destructive endpoint emits an `admin_action` log record (caplog) with
  the action name and `dry_run` value.
- **ADM-AC-9** `pytest tests/test_admin.py -q` passes; no new failures elsewhere.

### 3.6 Test plan

Extend `tests/test_admin.py` using `client`/`db` fixtures:

- Seed a device + expired/current captures + image files (`tmp_path` storage, singleton reset).
- Dry-run vs real cleanup; token-enforced POSTs (monkeypatch `api_auth._EXPECTED`);
  validation matrices (0, 400, 1, 365); unknown task; diagnostics healthy and DB-failure
  (dependency override raising); db-stats allowlist after seeding; workers with
  monkeypatched `celery_app.control.inspect` returning `None` and a fake worker dict;
  caplog assertions.
- Edge cases: empty DB (zeros, no error), cleanup with no expired captures (0 purged).

### 3.7 Migration/backfill

None.

### 3.8 Dependencies

- `dry_run` for cleanup endpoints depends on §2's `enforce_retention(dry_run=...)` and
  `cleanup_orphaned_images(dry_run=...)`. If §2 has not landed, this card must not
  reimplement retention; it should be ordered after `t_33952de1` or coordinate via a
  comment.
- No dependency on §1.

---

## 4. Card dependency summary

```
t_5333c420 (this spec)
 ├─ t_c66d6417  devices API      (no migration)
 ├─ t_33952de1  retention        (migration 011)
 ├─ t_b0a379d1  admin API        (uses retention dry_run)
 └─ t_43099b22  QA (judge)       ← parents: t_33952de1, t_b0a379d1, t_c66d6417
t_2d5585c6 root ← all of the above
```

Recommended merge order to minimize conflicts: devices → retention → admin. `storage.py`
is touched by devices (path helper) and retention (path helper + orphan dry-run); admin
only consumes it.

---

## 5. QA checklist (for `t_43099b22`, judge)

For each item, cite the AC id and exact evidence (command, test node id, diff path):

1. Devices: DEV-AC-1 … DEV-AC-10 pass; no module-level `TestClient(app)`; forced delete
   leaves no orphans (query assertion).
2. Retention: RET-AC-1 … RET-AC-13 pass; dry-run is provably write-free; idempotency and
   the lock are exercised; no capture row or dependent audit row is deleted; migration 011
   upgrades cleanly and readers tolerate NULL `image_path`.
3. Admin: ADM-AC-1 … ADM-AC-9 pass; no invented role system; no arbitrary table/SQL input;
   workers/diagnostics fail soft.
4. Full suite: record the exact command and pass/fail counts. Compare against the baseline
   in §0.1 and list any pre-existing failures separately.
5. Scope: only the files listed per card changed; no `docker-compose.yml`, `.env*`,
   `web/`, firmware, or deployment/cron changes; no CT301 access.
6. Data-loss review: retention only purges files and nulls `image_path`; device force-delete
   is explicit and counted.

---

## 6. Open questions / follow-ups (not in scope here)

1. **Device enable/disable:** requires a `devices.enabled` column, ingest rejection
   semantics, and a firmware/UI story. Proposed follow-up card, assignee forge, only
   after Brandon confirms the desired behavior (D3).
2. **Admin-token gate:** should admin GETs (queue info, stats, diagnostics) require the
   shared token, or a separate admin token? This spec preserves the current model (D2);
   changing it affects the web UI and is a separate card.
3. **Retention downgrade path:** migration 011's downgrade cannot restore purged images. It
   should fail loudly if `image_path IS NULL` rows exist; decide whether to document or
   backfill a placeholder path.
4. **Orphan-image scan cost:** the current per-file `LIKE` query is O(files × queries). A
   set-based lookup is a possible follow-up if the image count grows (not required now).
5. **Device list N+1 count queries:** acceptable at household scale; note only.

---

## 7. Deployment constraint (record verbatim in every handoff)

> Deployment is out of scope. The Pantry Helper guest (CT301) is parked; any deploy step
> later needs a boot-on-demand plan and Brandon's explicit go. No deploy card is
> authorized from this work.

Workers must run tests locally (`backend/venv`) and must not restart services, install
cron jobs, or modify environment/compose files.
