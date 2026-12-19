"""Background worker for image retention policy enforcement.

Retention purges image *files* only: capture rows and their audit metadata are
preserved. A purged capture keeps its row with ``image_path = NULL`` and
``image_purged_at`` set, so reruns are idempotent and history stays queryable.
"""

import fcntl
import logging
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.db.database import SessionLocal
from app.db.models import Capture
from app.services.storage import get_storage_manager

logger = logging.getLogger(__name__)

MIN_RETENTION_DAYS = 1
MAX_RETENTION_DAYS = 365
MIN_BATCH_SIZE = 1
MAX_BATCH_SIZE = 1000

# Constant key for PostgreSQL session advisory locks.
RETENTION_ADVISORY_LOCK_KEY = 0x726574656E74696F  # "retention" truncated to int8
LOCK_FILENAME = ".retention.lock"


def _utcnow() -> datetime:
    """Naive UTC now, matching the naive UTC datetimes stored in the DB."""
    return datetime.utcnow()


def _clamp(value: int, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, int(value)))


class _RetentionLock:
    """Non-blocking run lock: PG advisory lock or an flock on a lock file."""

    def __init__(self, db: Session, storage_path: Path):
        self.db = db
        self.storage_path = Path(storage_path)
        self._fd = None
        self._postgres = False

    def acquire(self) -> bool:
        dialect = self.db.bind.dialect.name if self.db.bind is not None else ""
        if dialect == "postgresql":
            acquired = self.db.execute(
                text("SELECT pg_try_advisory_lock(:key)"),
                {"key": RETENTION_ADVISORY_LOCK_KEY},
            ).scalar()
            self._postgres = bool(acquired)
            return self._postgres

        lock_path = self.storage_path / LOCK_FILENAME
        try:
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            self._fd = open(lock_path, "a+")
            fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            if self._fd is not None:
                self._fd.close()
                self._fd = None
            return False

    def release(self) -> None:
        if self._postgres:
            try:
                self.db.execute(
                    text("SELECT pg_advisory_unlock(:key)"),
                    {"key": RETENTION_ADVISORY_LOCK_KEY},
                )
            except Exception:  # pragma: no cover - best effort on a dying session
                logger.warning("Failed to release retention advisory lock")
        elif self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            finally:
                self._fd.close()
                self._fd = None


class RetentionPolicyEnforcer:
    """Enforces image retention policies and cleanup."""

    def __init__(
        self,
        retention_days: Optional[int] = None,
        batch_size: Optional[int] = None,
    ):
        """Initialize retention policy enforcer.

        Args:
            retention_days: Override for settings.IMAGE_RETENTION_DAYS (1-365).
            batch_size: Override for settings.IMAGE_RETENTION_BATCH_SIZE (1-1000).
        """
        self.storage_manager = get_storage_manager()
        configured_days = (
            retention_days
            if retention_days is not None
            else settings.IMAGE_RETENTION_DAYS
        )
        configured_batch = (
            batch_size
            if batch_size is not None
            else settings.IMAGE_RETENTION_BATCH_SIZE
        )
        self.retention_days = _clamp(
            configured_days, MIN_RETENTION_DAYS, MAX_RETENTION_DAYS
        )
        self.batch_size = _clamp(configured_batch, MIN_BATCH_SIZE, MAX_BATCH_SIZE)

        logger.info(
            "Retention policy enforcer initialized",
            extra={
                "retention_days": self.retention_days,
                "batch_size": self.batch_size,
            },
        )

    # -- shared plumbing ---------------------------------------------------

    def _new_result(self, cutoff: datetime, dry_run: bool) -> dict:
        result = {
            "success": True,
            "dry_run": dry_run,
            "skipped": False,
            "cutoff": cutoff.isoformat(),
            "scanned": 0,
            "purged": 0,
            "missing": 0,
            "errors": 0,
            "freed_mb": 0.0,
            "batches": 0,
            "duration_ms": 0,
        }
        if dry_run:
            result["would_purge"] = 0
        return result

    def _purge_captures(
        self,
        db: Session,
        query,
        result: dict,
        dry_run: bool,
    ) -> None:
        """Purge files for the captures matched by ``query``.

        Commits once per batch. On a commit failure the current batch is rolled
        back, ``result`` is marked failed, and earlier committed batches stay
        committed. Returns None; inspect ``result``.
        """
        freed_bytes = 0

        if dry_run:
            offset = 0
            while True:
                rows = query.limit(self.batch_size).offset(offset).all()
                if not rows:
                    break
                result["batches"] += 1
                for capture in rows:
                    result["scanned"] += 1
                    if not self.storage_manager.is_image_path_safe(capture.image_path):
                        result["errors"] += 1
                        continue
                    result["would_purge"] += 1
                    freed_bytes += self.storage_manager.get_image_size(
                        capture.image_path
                    )
                offset += len(rows)
            result["freed_mb"] = freed_bytes / (1024 * 1024)
            return

        while True:
            rows = query.limit(self.batch_size).all()
            if not rows:
                break

            result["batches"] += 1
            result["scanned"] += len(rows)
            progressed = 0

            for capture in rows:
                image_path = capture.image_path
                if not self.storage_manager.is_image_path_safe(image_path):
                    result["errors"] += 1
                    logger.warning(
                        "Refusing unsafe retention path",
                        extra={"capture_id": capture.id, "image_path": image_path},
                    )
                    continue
                try:
                    size = self.storage_manager.get_image_size(
                        image_path, raise_on_error=True
                    )
                    deleted = self.storage_manager.delete_image(
                        image_path, raise_on_error=True
                    )
                except Exception as exc:
                    result["errors"] += 1
                    logger.error(
                        "Failed to purge capture image",
                        extra={"capture_id": capture.id, "error": str(exc)},
                    )
                    continue

                if deleted:
                    result["purged"] += 1
                    freed_bytes += size
                else:
                    # delete_image() only returns False without raising for a
                    # missing/already-gone path (or a path that vanished between
                    # stat and delete). Unexpected OS errors are raised above, so
                    # reaching here means the file is not present to delete.
                    result["missing"] += 1
                    if size > 0:
                        # File disappeared between stat and delete.
                        freed_bytes += size

                capture.image_path = None
                capture.image_purged_at = _utcnow()
                progressed += 1

            try:
                db.commit()
            except Exception as exc:
                db.rollback()
                result["success"] = False
                result["error"] = str(exc)
                result["freed_mb"] = freed_bytes / (1024 * 1024)
                logger.exception("Retention batch commit failed")
                return

            # Rows that errored keep their path and would be selected again;
            # stop when a whole batch made no progress to avoid an infinite loop.
            if progressed == 0 or len(rows) < self.batch_size:
                break

        result["freed_mb"] = freed_bytes / (1024 * 1024)

    def _run(
        self,
        cutoff: datetime,
        build_query,
        action: str,
        dry_run: bool,
    ) -> dict:
        start = time.monotonic()
        result = self._new_result(cutoff, dry_run)
        db = None
        lock = None

        try:
            db = SessionLocal()
            lock = _RetentionLock(db, self.storage_manager.storage_path)
            if not lock.acquire():
                result.update({"skipped": True, "reason": "already_running"})
                logger.info(
                    "Retention run skipped; lock held",
                    extra={"action": action, "reason": "already_running"},
                )
                return result

            self._purge_captures(db, build_query(db), result, dry_run)

        except Exception as exc:
            result["success"] = False
            result["error"] = str(exc)
            logger.exception("Retention run failed", extra={"action": action})
        finally:
            if lock is not None:
                lock.release()
            if db is not None:
                db.close()
            result["duration_ms"] = int((time.monotonic() - start) * 1000)
            logger.info(
                "Retention run finished",
                extra={
                    "action": action,
                    "dry_run": dry_run,
                    "counts": {
                        "captures": {
                            "scanned": result["scanned"],
                            "purged": result["purged"],
                            "missing": result["missing"],
                        }
                    },
                    "errors": result["errors"],
                    "batches": result["batches"],
                    "duration_ms": result["duration_ms"],
                },
            )

        return result

    # -- public API ---------------------------------------------------------

    def enforce_retention(self, dry_run: bool = False) -> dict:
        """Purge image files for captures older than the retention window."""
        cutoff = _utcnow() - timedelta(days=self.retention_days)

        def build_query(db: Session):
            return (
                db.query(Capture)
                .filter(
                    Capture.captured_at < cutoff,
                    Capture.image_path.isnot(None),
                )
                .order_by(Capture.captured_at.asc(), Capture.id.asc())
            )

        return self._run(cutoff, build_query, "enforce_retention", dry_run)

    def cleanup_failed_captures(self, days: int = 7, dry_run: bool = False) -> dict:
        """Purge image files from failed captures older than ``days``."""
        days = _clamp(days, MIN_RETENTION_DAYS, MAX_RETENTION_DAYS)
        cutoff = _utcnow() - timedelta(days=days)

        def build_query(db: Session):
            return (
                db.query(Capture)
                .filter(
                    Capture.status == "failed",
                    Capture.created_at < cutoff,
                    Capture.image_path.isnot(None),
                )
                .order_by(Capture.created_at.asc(), Capture.id.asc())
            )

        return self._run(cutoff, build_query, "cleanup_failed_captures", dry_run)

    def check_storage_quota(self, max_storage_mb: Optional[int] = None) -> dict:
        """Check storage usage and run retention when over quota."""
        if max_storage_mb is None:
            max_storage_mb = settings.MAX_STORAGE_MB
        logger.info(f"Checking storage quota (limit: {max_storage_mb} MB)...")

        stats = self.storage_manager.get_storage_stats()
        current_size_mb = stats["total_size_mb"]

        logger.info(
            f"Current storage: {current_size_mb:.2f} MB / {max_storage_mb} MB"
        )

        if current_size_mb <= max_storage_mb:
            return {
                "over_quota": False,
                "current_size_mb": current_size_mb,
                "limit_mb": max_storage_mb,
                "cleanup_needed": False,
            }

        logger.warning("Storage over quota! Cleaning up...")
        cleanup_result = self.enforce_retention()

        new_stats = self.storage_manager.get_storage_stats()
        new_size_mb = new_stats["total_size_mb"]

        return {
            "over_quota": True,
            "previous_size_mb": current_size_mb,
            "current_size_mb": new_size_mb,
            "limit_mb": max_storage_mb,
            "cleanup_result": cleanup_result,
            "freed_mb": current_size_mb - new_size_mb,
        }


# Global instance
_enforcer = None


def get_retention_enforcer() -> RetentionPolicyEnforcer:
    """Get or create retention policy enforcer singleton."""
    global _enforcer
    if _enforcer is None:
        _enforcer = RetentionPolicyEnforcer()
    return _enforcer
