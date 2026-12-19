"""Admin control endpoints for manual processing and system monitoring."""

import logging
import shutil
import time
from datetime import datetime
from inspect import signature
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.db.database import get_db
from app.db.models import (
    Capture,
    Device,
    InventoryEvent,
    InventoryItem,
    InventoryState,
    MealPlan,
    Observation,
    Recipe,
    Zone,
)

# Capture.status values (see app.db.models.Capture)
STATUS_STORED = "stored"
STATUS_ANALYZING = "analyzing"
STATUS_COMPLETE = "complete"
STATUS_FAILED = "failed"
from app.workers.celery_app import (
    process_image_capture,
    process_pending_captures,
    celery_app,
)
from app.middleware.rate_limit import rate_limit_store

logger = logging.getLogger(__name__)

router = APIRouter()

# Stable action names emitted on the audit log line for destructive or
# state-changing admin calls.
ADMIN_ACTION_LOG = "admin_action"

# Fixed allowlist for /admin/db-stats. Names are the public API vocabulary;
# each maps to the model that backs it. No table name is ever taken from the
# caller, so there is no SQL injection surface.
DB_STATS_TABLES = {
    "devices": Device,
    "captures": Capture,
    "vision_results": Observation,
    "inventory_items": InventoryItem,
    "inventory_states": InventoryState,
    "inventory_events": InventoryEvent,
    "zones": Zone,
    "recipes": Recipe,
    "meal_plans": MealPlan,
}


def _utcnow() -> datetime:
    """Naive UTC timestamp, matching the DB columns' convention."""
    return datetime.utcnow()


def _audit(action: str, dry_run: bool, result: dict) -> None:
    """Emit one structured audit line for a destructive admin action.

    Never logs secrets or the bearer token.
    """
    logger.info(
        ADMIN_ACTION_LOG,
        extra={"action": action, "dry_run": dry_run, "result": result},
    )


def _call_with_optional_dry_run(fn, *, dry_run: bool, **kwargs):
    """Call ``fn`` with ``dry_run`` when it supports it.

    The retention/storage services gain ``dry_run`` support in a sibling
    change. Until that lands, real runs keep working, and a dry run is
    refused with 501 instead of silently performing the destructive action.
    """
    if "dry_run" in signature(fn).parameters:
        return fn(dry_run=dry_run, **kwargs)
    if dry_run:
        raise HTTPException(
            status_code=501,
            detail="dry_run is not supported by the installed retention/storage service",
        )
    return fn(**kwargs)


def _database_size_bytes(db: Session) -> Optional[int]:
    """Best-effort on-disk database size; None when the dialect is unknown."""
    try:
        dialect = db.get_bind().dialect.name
    except Exception:
        return None

    try:
        if dialect == "sqlite":
            page_count = db.execute(text("PRAGMA page_count")).scalar()
            page_size = db.execute(text("PRAGMA page_size")).scalar()
            if page_count is not None and page_size is not None:
                return int(page_count) * int(page_size)
        elif dialect == "postgresql":
            size = db.execute(
                text("SELECT pg_database_size(current_database())")
            ).scalar()
            return int(size) if size is not None else None
    except Exception as e:
        logger.warning("Could not determine database size: %s", e)
    return None


@router.get("/admin/stats")
async def get_system_stats(db: Session = Depends(get_db)):
    """Get system statistics and job queue status."""
    # Database stats
    device_count = db.query(Device).count()
    capture_count = db.query(Capture).count()
    observation_count = db.query(Observation).count()
    event_count = db.query(InventoryEvent).count()

    # Capture status breakdown
    pending = db.query(Capture).filter(Capture.status == STATUS_STORED).count()
    processing = db.query(Capture).filter(Capture.status == STATUS_ANALYZING).count()
    completed = db.query(Capture).filter(Capture.status == STATUS_COMPLETE).count()
    failed = db.query(Capture).filter(Capture.status == STATUS_FAILED).count()

    # Get active tasks from Celery (optional; tests/dev may not have Redis running)
    total_active = 0
    total_reserved = 0
    try:
        inspect = celery_app.control.inspect()
        active_tasks = inspect.active() or {}
        reserved_tasks = inspect.reserved() or {}
        total_active = sum(len(tasks) for tasks in active_tasks.values())
        total_reserved = sum(len(tasks) for tasks in reserved_tasks.values())
    except Exception as e:
        logger.warning(f"Celery inspect unavailable (broker down?): {e}")

    return {
        "devices": {"total": device_count},
        "captures": {
            "total": capture_count,
            "pending": pending,
            "processing": processing,
            "completed": completed,
            "failed": failed,
        },
        "observations": {"total": observation_count},
        "events": {"total": event_count},
        "queue": {
            "active_jobs": total_active,
            "reserved_jobs": total_reserved,
            "total_queued": total_active + total_reserved,
        },
        "rate_limits": {
            "enabled": True,
            "total_tracked": len(getattr(rate_limit_store, "_mem", {})),
        },
    }


@router.post("/admin/process-capture/{capture_id}")
async def process_capture(
    capture_id: str,
    sync: bool = Query(False),
    db: Session = Depends(get_db),
):
    """
    Process a single image capture.

    Args:
        capture_id: ID of capture to process
        sync: If True, wait for result; if False, queue asynchronously (default)
    """
    capture = db.query(Capture).filter(Capture.id == capture_id).first()
    if not capture:
        raise HTTPException(status_code=404, detail="Capture not found")

    if sync:
        # A retention purge nulls image_path but keeps the capture row
        # (migration 012). The capture exists, so this is not a 404, but its
        # state conflicts with processing: return 409 without mutating the
        # row or creating an Observation.
        if capture.image_path is None:
            raise HTTPException(
                status_code=409, detail="Capture image has been purged"
            )

        # Process synchronously using the same pipeline as the worker so that
        # inventory side effects, path resolution, and error handling stay in sync.
        try:
            from app.workers.capture import CaptureProcessor

            processor = CaptureProcessor()
            ok = processor.process_capture(capture_id, db=db)
            db.refresh(capture)
            observation = (
                db.query(Observation)
                .filter(Observation.capture_id == capture_id)
                .order_by(Observation.id.desc())
                .first()
            )
            if not ok:
                detail = capture.error_message or "Capture processing failed"
                raise HTTPException(status_code=500, detail=detail)

            return {
                "capture_id": capture_id,
                "observation_id": observation.id if observation else None,
                "status": "completed",
                "sync": True,
            }
        except HTTPException:
            raise
        except Exception as e:
            capture.status = STATUS_FAILED
            capture.error_message = str(e)
            db.commit()
            logger.error(f"Sync processing failed: {e}")
            raise HTTPException(status_code=500, detail=str(e))
    else:
        # Queue async job
        task = process_image_capture.delay(capture_id)
        return {
            "capture_id": capture_id,
            "task_id": task.id,
            "status": "queued",
            "sync": False,
        }


@router.post("/admin/process-pending")
async def process_pending(
    sync: bool = Query(False),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    """
    Process all pending captures.

    Args:
        sync: If True, process synchronously; if False, queue batch job
    """
    # A purged capture keeps its row with image_path = NULL. It can never be
    # processed (no image to analyze), so exclude it from both sync and async
    # batches and report how many stored captures were skipped for that reason.
    pending_query = db.query(Capture).filter(
        Capture.status == STATUS_STORED, Capture.image_path.isnot(None)
    )
    skipped_purged = (
        db.query(Capture)
        .filter(Capture.status == STATUS_STORED, Capture.image_path.is_(None))
        .count()
    )

    pending = pending_query.limit(limit).all()

    if not pending:
        return {
            "success": True,
            "message": "No pending captures",
            "processed": 0,
            "skipped_purged": skipped_purged,
            "sync": sync,
        }

    if sync:
        # Process synchronously via the same pipeline as the worker so that
        # inventory side effects, path resolution, and error handling stay in sync.
        processed = 0
        try:
            from app.workers.capture import CaptureProcessor

            processor = CaptureProcessor()
            for capture in pending:
                try:
                    if processor.process_capture(capture.id, db=db):
                        processed += 1
                    else:
                        # process_capture already marked the row failed and recorded
                        # error_message; nothing else to do.
                        pass
                except Exception as e:
                    logger.error(f"Failed to process {capture.id}: {e}")
                    # Defensive: ensure failure is persisted even if the processor
                    # raised unexpectedly.
                    capture.status = STATUS_FAILED
                    capture.error_message = str(e)
                    db.commit()

            return {
                "message": "Batch processing completed",
                "processed": processed,
                "skipped_purged": skipped_purged,
                "sync": True,
            }
        except Exception as e:
            logger.error(f"Batch processing failed: {e}")
            raise HTTPException(status_code=500, detail=str(e))
    else:
        # Queue batch job (the task itself also excludes purged captures).
        task = process_pending_captures.delay()
        return {
            "task_id": task.id,
            "message": "Batch processing queued",
            "pending_count": len(pending),
            "skipped_purged": skipped_purged,
            "sync": False,
        }


@router.get("/admin/task-status/{task_id}")
async def get_task_status(task_id: str):
    """Get status of a queued processing task.

    Celery reports an unknown task id as PENDING with no result, which is
    indistinguishable from a task that was queued but never picked up, so a
    PENDING id with no stored result is surfaced as 404 rather than a
    misleading 200.
    """
    from celery.result import AsyncResult

    task = AsyncResult(task_id, app=celery_app)

    try:
        state = task.state
        result = task.result
    except Exception as e:
        logger.warning(f"Task result backend unavailable: {e}")
        raise HTTPException(status_code=503, detail="Task result backend unavailable")

    if state == "PENDING" and result is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")

    ready = task.ready()
    return {
        "task_id": task_id,
        "state": state,
        "result": result if ready else None,
        "ready": ready,
        "successful": task.successful() if ready else None,
        "failed": task.failed() if ready else None,
    }


@router.post("/admin/cancel-task/{task_id}")
async def cancel_task(task_id: str):
    """Cancel a running or queued task."""
    celery_app.control.revoke(task_id, terminate=True)

    result = {
        "task_id": task_id,
        "status": "cancelled",
    }
    _audit("cancel_task", False, result)
    return result


@router.get("/admin/queue-info")
async def get_queue_info():
    """Get detailed information about the job queue."""
    try:
        inspect = celery_app.control.inspect()

        active = inspect.active() or {}
        reserved = inspect.reserved() or {}
        stats = inspect.stats() or {}

        return {
            "active": {
                "tasks": sum(len(tasks) for tasks in active.values()),
                "by_worker": {w: len(tasks) for w, tasks in active.items()},
            },
            "reserved": {
                "tasks": sum(len(tasks) for tasks in reserved.values()),
                "by_worker": {w: len(tasks) for w, tasks in reserved.items()},
            },
            "workers": list(stats.keys()),
            "pool_size": len(stats),
        }
    except Exception as e:
        logger.error(f"Error getting stats: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/admin/diagnostics")
async def get_diagnostics(db: Session = Depends(get_db)):
    """Aggregate a one-shot health snapshot for operators.

    Returns 200 when the database check passes (other failing checks only set
    their flag and mark the overall status degraded) and 503 when it fails.
    """
    overall = "ok"

    # ── Database (critical) ──
    database = {"ok": True, "latency_ms": 0.0}
    try:
        started = time.perf_counter()
        db.execute(text("SELECT 1"))
        database["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
    except Exception as e:
        database = {"ok": False, "latency_ms": 0.0, "error": str(e)}
        overall = "degraded"

    # ── Storage (non-critical) ──
    storage = {"ok": False, "total_size_mb": 0.0, "file_count": 0, "free_bytes": 0}
    try:
        from app.services.storage import get_storage_manager

        stats = get_storage_manager().get_storage_stats()
        free_bytes = shutil.disk_usage(settings.STORAGE_PATH).free
        storage = {
            "ok": True,
            "total_size_mb": stats.get("total_size_mb", 0.0),
            "file_count": stats.get("file_count", 0),
            "free_bytes": free_bytes,
        }
    except Exception as e:
        storage["error"] = str(e)
        overall = "degraded"

    # ── Queue (DB-backed; non-critical) ──
    queue = {"ok": database["ok"], "pending": 0}
    if database["ok"]:
        try:
            queue["pending"] = (
                db.query(Capture).filter(Capture.status == STATUS_STORED).count()
            )
        except Exception as e:
            queue = {"ok": False, "pending": 0, "error": str(e)}
            overall = "degraded"

    # ── Workers (non-critical; broker down must not raise) ──
    workers = {"ok": False, "active_count": 0}
    try:
        inspect = celery_app.control.inspect(timeout=1.0)
        active = inspect.active() if inspect else None
        workers = {
            "ok": True,
            "active_count": sum(len(tasks) for tasks in (active or {}).values()),
        }
    except Exception as e:
        workers["error"] = str(e)
        overall = "degraded"

    if not workers["ok"]:
        overall = "degraded"

    payload = {
        "timestamp": _utcnow().isoformat(),
        "status": overall,
        "database": database,
        "storage": storage,
        "queue": queue,
        "workers": workers,
        "version": settings.API_VERSION,
    }

    if not database["ok"]:
        return JSONResponse(status_code=503, content=payload)
    return payload


@router.get("/admin/workers")
async def get_workers():
    """List Celery workers and their activity.

    The broker being unreachable is a normal degraded state: return 200 with
    ``available: false`` instead of hanging or raising.
    """
    try:
        inspect = celery_app.control.inspect(timeout=1.0)
        active = inspect.active() if inspect else None
        stats = inspect.stats() if inspect else None
    except Exception as e:
        logger.warning(f"Celery inspect unavailable (broker down?): {e}")
        return {"available": False, "workers": []}

    if not stats:
        return {"available": False, "workers": []}

    active = active or {}
    workers = []
    for name, info in stats.items():
        total = (info or {}).get("total") or {}
        workers.append(
            {
                "name": name,
                "active": len(active.get(name, [])),
                "processed": sum(total.values()) if isinstance(total, dict) else 0,
                "status": "online",
            }
        )

    return {"available": True, "workers": workers}


@router.get("/admin/db-stats")
async def get_db_stats(db: Session = Depends(get_db)):
    """Row counts for a fixed allowlist of tables.

    There is deliberately no table-name parameter: the allowlist above is the
    only thing that can ever be queried. A table that is missing from the
    database is reported as 0 rows with an error instead of failing the call.
    """
    tables = {}
    total_rows = 0
    for name, model in DB_STATS_TABLES.items():
        try:
            rows = db.query(model).count()
            tables[name] = {"rows": rows}
            total_rows += rows
        except Exception as e:
            tables[name] = {"rows": 0, "error": str(e)}

    payload = {"tables": tables, "total_rows": total_rows}
    size = _database_size_bytes(db)
    if size is not None:
        payload["database_size_bytes"] = size
    return payload


@router.get("/admin/storage/stats")
async def get_storage_stats():
    """Get storage statistics and usage information."""
    logger.info("Getting storage statistics...")

    try:
        from app.services.storage import get_storage_manager

        storage_mgr = get_storage_manager()
        stats = storage_mgr.get_storage_stats()
        quota_limit_mb = settings.MAX_STORAGE_MB

        return {
            "status": "ok",
            "storage": stats,
            "quota_limit_mb": quota_limit_mb,
            "over_quota": stats.get("total_size_mb", 0) > quota_limit_mb,
        }
    except Exception as e:
        logger.error(f"Error getting storage stats: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/admin/storage/cleanup")
async def cleanup_storage(
    days: int = Query(30, ge=1, le=365),
    dry_run: bool = Query(False),
):
    """
    Enforce image retention policy and cleanup old images.

    Parameters:
    - days: Keep images newer than this many days
    - dry_run: If True, report what would be deleted without deleting anything
    """
    logger.info(f"Cleanup storage requested (days={days}, dry_run={dry_run})")

    try:
        from app.workers.retention import get_retention_enforcer

        enforcer = get_retention_enforcer()

        # Override retention if specified; always restore it afterwards.
        original_retention = enforcer.retention_days
        enforcer.retention_days = days
        try:
            result = _call_with_optional_dry_run(
                enforcer.enforce_retention, dry_run=dry_run
            )
        finally:
            enforcer.retention_days = original_retention

        _audit("storage_cleanup", dry_run, result)

        report = dict(result)
        report["status"] = "success" if result.get("success") else "error"
        return report
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error during cleanup: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/admin/storage/cleanup-failed")
async def cleanup_failed_captures(
    days: int = Query(7, ge=1, le=365),
    dry_run: bool = Query(False),
):
    """
    Clean up images from failed captures older than X days.

    Parameters:
    - days: Delete failed capture images older than this many days
    - dry_run: If True, report what would be deleted without deleting anything
    """
    logger.info(f"Cleanup failed captures requested (days={days}, dry_run={dry_run})")

    try:
        from app.workers.retention import get_retention_enforcer

        enforcer = get_retention_enforcer()
        result = _call_with_optional_dry_run(
            enforcer.cleanup_failed_captures, dry_run=dry_run, days=days
        )

        _audit("storage_cleanup_failed", dry_run, result)

        return {
            "status": "success" if result.get("success") else "error",
            "result": result,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error during failed cleanup: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/admin/storage/check-quota")
async def check_storage_quota(
    max_storage_mb: Optional[int] = Query(None, ge=1, le=1_000_000),
):
    """
    Check storage quota and trigger cleanup if needed.

    Parameters:
    - max_storage_mb: Maximum storage allowed in MB (defaults to the
      configured MAX_STORAGE_MB)
    """
    logger.info(f"Checking storage quota (limit={max_storage_mb} MB)...")

    try:
        from app.workers.retention import get_retention_enforcer

        enforcer = get_retention_enforcer()
        if max_storage_mb is None:
            result = enforcer.check_storage_quota()
        else:
            result = enforcer.check_storage_quota(max_storage_mb=max_storage_mb)

        _audit("storage_check_quota", False, result)

        return {
            "status": "ok",
            "result": result,
        }
    except Exception as e:
        logger.error(f"Error checking quota: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/admin/storage/cleanup-orphans")
async def cleanup_orphaned_images(dry_run: bool = Query(False)):
    """
    Delete orphaned images (files without corresponding DB records).

    This is useful after manual database maintenance or failed uploads.

    Parameters:
    - dry_run: If True, list the orphans that would be deleted without
      deleting anything
    """
    logger.info(f"Cleaning orphaned images (dry_run={dry_run})...")

    try:
        from app.services.storage import get_storage_manager

        storage_mgr = get_storage_manager()
        raw = _call_with_optional_dry_run(
            storage_mgr.cleanup_orphaned_images, dry_run=dry_run
        )

        if isinstance(raw, dict):
            deleted_count = int(raw.get("deleted_count") or 0)
            orphans = raw.get("orphans", [])
        else:
            deleted_count = int(raw or 0)
            orphans = []

        _audit(
            "storage_cleanup_orphans",
            dry_run,
            {"deleted_count": deleted_count},
        )

        return {
            "status": "success",
            "success": True,
            "deleted_count": deleted_count,
            "dry_run": dry_run,
            "orphans": orphans,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error cleaning orphans: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
