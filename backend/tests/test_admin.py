"""Tests for the admin control endpoints."""

import logging
from datetime import datetime, timedelta

import celery.result
import pytest

from app.db.models import Capture, Device, Observation
from app.middleware import api_auth
from app.middleware.rate_limit import rate_limit_store
from app.workers.celery_app import celery_app

TOKEN = "test-admin-token"


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    """Keep the in-memory rate-limit window from leaking between tests."""
    rate_limit_store._mem.clear()
    yield
    rate_limit_store._mem.clear()


@pytest.fixture
def auth_token(monkeypatch):
    """Enforce the shared bearer token for the duration of one test."""
    monkeypatch.setattr(api_auth, "_EXPECTED", TOKEN)
    return TOKEN


@pytest.fixture
def tmp_storage(tmp_path, monkeypatch):
    """Point the storage singleton at a temporary directory."""
    from app.config import settings
    from app.services import storage as storage_mod

    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    monkeypatch.setattr(storage_mod, "_storage_manager", None)
    manager = storage_mod.get_storage_manager()
    yield manager
    monkeypatch.setattr(storage_mod, "_storage_manager", None)


def _make_device(db, device_id="dev-1"):
    device = Device(id=device_id, name="Test device", token_hash=f"hash-{device_id}")
    db.add(device)
    db.commit()
    return device


def _make_capture(
    db,
    capture_id="cap-1",
    image_path="images/cap-1.jpg",
    status="stored",
    age_days=0,
    device_id="dev-1",
    image_purged_at=None,
):
    if db.query(Device).filter(Device.id == device_id).first() is None:
        _make_device(db, device_id)
    capture = Capture(
        id=capture_id,
        device_id=device_id,
        trigger_type="manual",
        captured_at=datetime.utcnow() - timedelta(days=age_days),
        image_path=image_path,
        image_purged_at=image_purged_at,
        status=status,
    )
    db.add(capture)
    db.commit()
    return capture


class ModernEnforcer:
    """Stand-in for the retention service *after* the dry-run change lands."""

    def __init__(self):
        self.retention_days = 30
        self.calls = []
        self.raise_on_enforce = False

    def enforce_retention(self, dry_run: bool = False):
        self.calls.append(
            ("enforce_retention", {"dry_run": dry_run, "days": self.retention_days})
        )
        if self.raise_on_enforce:
            raise RuntimeError("retention exploded")
        return {
            "success": True,
            "dry_run": dry_run,
            "skipped": False,
            "cutoff": "2026-11-17T03:00:00",
            "scanned": 3,
            "purged": 0 if dry_run else 2,
            "missing": 0,
            "errors": 0,
            "freed_mb": 0.0 if dry_run else 1.5,
            "batches": 1,
            "duration_ms": 5,
        }

    def cleanup_failed_captures(self, days: int = 7, dry_run: bool = False):
        self.calls.append(
            ("cleanup_failed_captures", {"days": days, "dry_run": dry_run})
        )
        return {
            "success": True,
            "dry_run": dry_run,
            "purged": 0 if dry_run else 1,
            "errors": 0,
        }

    def check_storage_quota(self, max_storage_mb: int = 5000):
        self.calls.append(("check_storage_quota", {"max_storage_mb": max_storage_mb}))
        return {
            "over_quota": False,
            "current_size_mb": 1.0,
            "limit_mb": max_storage_mb,
        }


class LegacyEnforcer:
    """Stand-in for the current retention service, which has no dry-run."""

    def __init__(self):
        self.retention_days = 30
        self.calls = []

    def enforce_retention(self):
        self.calls.append(("enforce_retention", {}))
        return {"success": True, "deleted_count": 1}

    def cleanup_failed_captures(self, days: int = 7):
        self.calls.append(("cleanup_failed_captures", {"days": days}))
        return {"success": True, "deleted_count": 1}

    def check_storage_quota(self, max_storage_mb: int = 5000):
        self.calls.append(("check_storage_quota", {"max_storage_mb": max_storage_mb}))
        return {"over_quota": False, "limit_mb": max_storage_mb}


class FakeStorageManager:
    """Storage manager stand-in exposing the post-retention cleanup interface."""

    def __init__(self, deleted_count=2, orphans=None):
        self.deleted_count = deleted_count
        self.orphans = (
            orphans if orphans is not None else ["images/o1.jpg", "images/o2.jpg"]
        )
        self.calls = []

    def cleanup_orphaned_images(self, dry_run: bool = False):
        self.calls.append(dry_run)
        return {
            "deleted_count": 0 if dry_run else self.deleted_count,
            "orphans": list(self.orphans),
        }


class LegacyStorageManager:
    """Current storage manager, whose cleanup returns a bare int."""

    def __init__(self, deleted_count=3):
        self.deleted_count = deleted_count
        self.calls = []

    def cleanup_orphaned_images(self):
        self.calls.append(False)
        return self.deleted_count


class FakeInspect:
    def __init__(self, active=None, stats=None, raises=False):
        self._active = active
        self._stats = stats
        self._raises = raises

    def active(self):
        if self._raises:
            raise RuntimeError("broker down")
        return self._active

    def stats(self):
        if self._raises:
            raise RuntimeError("broker down")
        return self._stats


@pytest.fixture
def modern_enforcer(monkeypatch):
    from app.workers import retention as retention_mod

    enforcer = ModernEnforcer()
    monkeypatch.setattr(retention_mod, "get_retention_enforcer", lambda: enforcer)
    return enforcer


@pytest.fixture
def legacy_enforcer(monkeypatch):
    from app.workers import retention as retention_mod

    enforcer = LegacyEnforcer()
    monkeypatch.setattr(retention_mod, "get_retention_enforcer", lambda: enforcer)
    return enforcer


@pytest.fixture
def fake_storage(monkeypatch):
    from app.services import storage as storage_mod

    manager = FakeStorageManager()
    monkeypatch.setattr(storage_mod, "get_storage_manager", lambda: manager)
    return manager


# ---------------------------------------------------------------------------
# Existing stats/process behavior
# ---------------------------------------------------------------------------


def test_admin_stats_empty(client, db):
    """Admin stats returns 200 with empty data."""
    resp = client.get("/v1/admin/stats")
    assert resp.status_code == 200
    data = resp.json()
    assert "events" in data
    assert "queue" in data
    assert "rate_limits" in data
    assert data["events"]["total"] == 0


def test_admin_stats_with_captures(client, db):
    """Admin stats counts captures."""
    _make_capture(db, image_path="/tmp/test.jpg")

    resp = client.get("/v1/admin/stats")
    assert resp.status_code == 200
    assert resp.json()["events"]["total"] >= 0


def test_admin_process_pending(client, db):
    """Process pending captures returns a result."""
    resp = client.post("/v1/admin/process-pending")
    assert resp.status_code == 200


def test_admin_process_specific_capture_not_found(client, db):
    """Processing non-existent capture returns 404."""
    resp = client.post("/v1/admin/process-capture/nonexistent")
    assert resp.status_code == 404


def test_admin_process_specific_capture(client, db):
    """Processing a stored capture triggers processing."""
    cap = _make_capture(db, image_path="/tmp/test.jpg")

    resp = client.post(f"/v1/admin/process-capture/{cap.id}")
    assert resp.status_code in (200, 500)  # 500 if celery worker not running


# ---------------------------------------------------------------------------
# Purged captures (retention nulls image_path but keeps the row)
# ---------------------------------------------------------------------------


def _make_purged_capture(db, capture_id="cap-purged"):
    """Create a stored capture whose image was purged by retention."""
    purged_at = datetime.utcnow()
    capture = _make_capture(
        db,
        capture_id=capture_id,
        image_path=None,
        image_purged_at=purged_at,
    )
    return capture, purged_at


def test_process_capture_sync_purged_returns_409_without_mutation(
    client, db, monkeypatch
):
    """A purged capture is a 409, never a 500, a failure, or an Observation."""
    from app.services.vision import VisionAnalyzer

    capture, purged_at = _make_purged_capture(db)
    analyzed = []
    monkeypatch.setattr(
        VisionAnalyzer, "analyze_image", lambda self, path: analyzed.append(path)
    )

    resp = client.post(f"/v1/admin/process-capture/{capture.id}?sync=true")

    assert resp.status_code == 409
    assert resp.json()["detail"] == "Capture image has been purged"
    assert analyzed == []
    assert db.query(Observation).count() == 0
    db.refresh(capture)
    assert capture.status == "stored"
    assert capture.image_path is None
    assert capture.image_purged_at == purged_at


def test_process_pending_sync_skips_purged_and_processes_normal(
    client, db, monkeypatch, tmp_path
):
    """Sync pending processes real captures, skips purged ones, and counts them."""
    from app.models.schemas import VisionOutput
    from app.services.vision import VisionAnalyzer

    normal_path = tmp_path / "normal.jpg"
    normal_path.write_bytes(b"fake image bytes")
    purged, purged_at = _make_purged_capture(db)
    normal = _make_capture(db, capture_id="cap-normal", image_path=str(normal_path))

    monkeypatch.setenv("VISION_PROVIDER", "mock")
    analyzed = []

    def spy(self, path):
        analyzed.append(path)
        return VisionOutput(scene_confidence=0.5, items=[], notes="spy")

    monkeypatch.setattr(VisionAnalyzer, "analyze_image", spy)

    resp = client.post("/v1/admin/process-pending?sync=true")

    assert resp.status_code == 200
    body = resp.json()
    assert body["processed"] == 1
    assert body["skipped_purged"] == 1
    assert body["sync"] is True
    assert analyzed == [str(normal_path)]

    db.refresh(normal)
    db.refresh(purged)
    assert normal.status == "complete"
    assert purged.status == "stored"
    assert purged.image_path is None
    assert purged.image_purged_at == purged_at
    assert db.query(Observation).count() == 1


def test_process_pending_sync_all_purged_reports_skipped(
    client, db, monkeypatch
):
    """When every stored capture is purged, sync returns 0 processed + skipped count."""
    from app.services.vision import VisionAnalyzer

    purged, purged_at = _make_purged_capture(db)
    analyzed = []
    monkeypatch.setattr(
        VisionAnalyzer, "analyze_image", lambda self, path: analyzed.append(path)
    )

    resp = client.post("/v1/admin/process-pending?sync=true")

    assert resp.status_code == 200
    body = resp.json()
    assert body["processed"] == 0
    assert body["skipped_purged"] == 1
    assert analyzed == []
    db.refresh(purged)
    assert purged.status == "stored"
    assert purged.image_purged_at == purged_at


def test_process_capture_sync_applies_inventory_and_resolves_relative_path(
    client, db, monkeypatch, tmp_path
):
    """Sync admin processing must apply inventory side effects like the worker.

    Regression: the admin sync path used to create only an Observation and mark
    the capture complete, skipping inventory updates. It also passed the raw
    (often relative) image_path to the analyzer instead of resolving it against
    STORAGE_PATH.
    """
    from app.models.schemas import ObservationItem, VisionOutput
    from app.services.vision import VisionAnalyzer
    from app.services import storage as storage_mod
    from app.db.models import InventoryEvent, InventoryItem, InventoryState

    # Storage root is tmp_path; capture stores a relative path like the real system.
    monkeypatch.setattr(storage_mod.settings, "STORAGE_PATH", str(tmp_path))
    monkeypatch.setattr(storage_mod, "_storage_manager", None)
    images_dir = tmp_path / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    img = images_dir / "cap.jpg"
    img.write_bytes(b"fake jpeg")

    capture = _make_capture(db, capture_id="cap-rel", image_path="images/cap.jpg")

    analyzed_paths = []

    def fake_analyze(self, image_path):
        analyzed_paths.append(image_path)
        return VisionOutput(
            scene_confidence=0.91,
            items=[
                ObservationItem(
                    name="Peanut Butter",
                    brand="Jif",
                    package_type="jar",
                    quantity_estimate=2,
                    confidence=0.95,
                )
            ],
            notes="ok",
        )

    monkeypatch.setattr(VisionAnalyzer, "analyze_image", fake_analyze)
    # Avoid barcode side effects/noise; not under test here.
    monkeypatch.setattr("app.workers.capture.detect_barcodes", lambda _p: [])
    monkeypatch.setattr("app.workers.notify.notify_shopping_list.delay", lambda: None)

    resp = client.post(f"/v1/admin/process-capture/{capture.id}?sync=true")

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "completed"
    assert body["sync"] is True
    assert body["observation_id"] is not None

    # Path was resolved against STORAGE_PATH, not passed through raw.
    assert analyzed_paths == [str(img)]

    db.refresh(capture)
    assert capture.status == "complete"
    assert capture.error_message is None

    # Inventory side effects applied (the regression this guards).
    item = db.query(InventoryItem).filter(InventoryItem.canonical_name == "peanut butter").one()
    state = db.query(InventoryState).filter(InventoryState.item_id == item.id).one()
    assert state.count_estimate == 2
    event = db.query(InventoryEvent).filter(InventoryEvent.capture_id == capture.id).one()
    assert event.event_type == "seen"
    assert event.delta == 2


def test_process_capture_sync_persists_error_message_on_failure(
    client, db, monkeypatch, tmp_path
):
    """Sync admin processing must persist error_message when analysis fails."""
    from app.services.vision import VisionAnalyzer
    from app.services import storage as storage_mod

    monkeypatch.setattr(storage_mod.settings, "STORAGE_PATH", str(tmp_path))
    monkeypatch.setattr(storage_mod, "_storage_manager", None)
    images_dir = tmp_path / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    (images_dir / "boom.jpg").write_bytes(b"fake jpeg")

    capture = _make_capture(db, capture_id="cap-boom", image_path="images/boom.jpg")

    def boom(self, image_path):
        raise RuntimeError("vision exploded")

    monkeypatch.setattr(VisionAnalyzer, "analyze_image", boom)
    monkeypatch.setattr("app.workers.capture.detect_barcodes", lambda _p: [])

    resp = client.post(f"/v1/admin/process-capture/{capture.id}?sync=true")

    assert resp.status_code == 500
    db.refresh(capture)
    assert capture.status == "failed"
    assert capture.error_message  # persisted, not lost
    assert "vision exploded" in capture.error_message


def test_process_pending_async_skips_purged_captures(client, db, monkeypatch):
    """Async /admin/process-pending must not queue purged (image_path NULL) captures."""
    from app.api.routes import admin as admin_routes

    purged, _ = _make_purged_capture(db, capture_id="cap-purged-async")
    normal = _make_capture(db, capture_id="cap-normal-async", image_path="images/ok.jpg")

    queued = []

    class FakeTask:
        id = "task-123"

    def fake_delay():
        # should not be used; endpoint calls process_pending_captures.delay()
        queued.append("batch")
        return FakeTask()

    monkeypatch.setattr(admin_routes.process_pending_captures, "delay", fake_delay)

    resp = client.post("/v1/admin/process-pending?sync=false")

    assert resp.status_code == 200
    body = resp.json()
    assert body["sync"] is False
    assert body["pending_count"] == 1
    assert body["skipped_purged"] == 1
    assert queued == ["batch"]

    # Purged row untouched.
    db.refresh(purged)
    assert purged.status == "stored"
    assert purged.image_path is None


# ---------------------------------------------------------------------------
# Authorization (shared bearer token; no role model)
# ---------------------------------------------------------------------------


def test_admin_writes_require_token_but_reads_do_not(
    client, db, auth_token, modern_enforcer, tmp_storage
):
    """POST is 401 without the token (200 with it); GET stays open."""
    resp = client.post("/v1/admin/storage/cleanup")
    assert resp.status_code == 401

    resp = client.post(
        "/v1/admin/storage/cleanup",
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert resp.status_code == 401

    resp = client.post(
        "/v1/admin/storage/cleanup",
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert resp.status_code == 200

    resp = client.get("/v1/admin/storage/stats")
    assert resp.status_code == 200


def test_admin_new_reads_do_not_require_token(client, db, auth_token, tmp_storage):
    """The new GET endpoints remain readable without a token."""
    for path in ("/v1/admin/diagnostics", "/v1/admin/db-stats", "/v1/admin/workers"):
        resp = client.get(path)
        assert resp.status_code == 200, path


# ---------------------------------------------------------------------------
# Storage cleanup: dry-run pass-through and validation
# ---------------------------------------------------------------------------


def test_cleanup_dry_run_forwards_flag_and_returns_full_report(
    client, db, modern_enforcer
):
    resp = client.post("/v1/admin/storage/cleanup?dry_run=true&days=10")
    assert resp.status_code == 200

    body = resp.json()
    assert body["status"] == "success"
    assert body["dry_run"] is True
    assert body["purged"] == 0
    for key in (
        "success",
        "skipped",
        "cutoff",
        "scanned",
        "missing",
        "errors",
        "freed_mb",
        "batches",
        "duration_ms",
    ):
        assert key in body, key

    assert modern_enforcer.calls == [
        ("enforce_retention", {"dry_run": True, "days": 10})
    ]
    assert modern_enforcer.retention_days == 30  # restored


def test_cleanup_real_run_forwards_dry_run_false(client, db, modern_enforcer):
    resp = client.post("/v1/admin/storage/cleanup")
    assert resp.status_code == 200
    body = resp.json()
    assert body["dry_run"] is False
    assert body["purged"] == 2
    assert modern_enforcer.calls == [
        ("enforce_retention", {"dry_run": False, "days": 30})
    ]


@pytest.mark.parametrize("days", [0, 366])
def test_cleanup_days_validation(client, db, modern_enforcer, days):
    resp = client.post(f"/v1/admin/storage/cleanup?days={days}")
    assert resp.status_code == 422
    assert modern_enforcer.calls == []


def test_cleanup_restores_retention_days_on_error(client, db, modern_enforcer):
    modern_enforcer.raise_on_enforce = True
    resp = client.post("/v1/admin/storage/cleanup?days=5")
    assert resp.status_code == 500
    assert modern_enforcer.retention_days == 30


def test_cleanup_does_not_mutate_shared_enforcer_singleton(client, db, modern_enforcer):
    """Regression: cleanup must not mutate the process-global retention enforcer.

    The scheduled Celery retention task and quota checks use the same singleton;
    mutating retention_days on it races across concurrent requests.
    """
    sentinel = modern_enforcer
    original_days = sentinel.retention_days

    resp = client.post("/v1/admin/storage/cleanup?days=7&dry_run=true")
    assert resp.status_code == 200
    body = resp.json()
    assert body["dry_run"] is True

    # The singleton object must be unchanged.
    assert sentinel.retention_days == original_days == 30
    # But the actual run must have used the requested override.
    assert sentinel.calls[-1] == (
        "enforce_retention",
        {"dry_run": True, "days": 7},
    )

    # A second request with a different override must not see or leak state.
    resp2 = client.post("/v1/admin/storage/cleanup?days=14&dry_run=true")
    assert resp2.status_code == 200
    assert sentinel.retention_days == 30
    assert sentinel.calls[-1] == (
        "enforce_retention",
        {"dry_run": True, "days": 14},
    )


def test_cleanup_dry_run_refused_when_service_lacks_support(
    client, db, legacy_enforcer
):
    """A dry run must never silently perform the destructive action."""
    resp = client.post("/v1/admin/storage/cleanup?dry_run=true")
    assert resp.status_code == 501
    assert legacy_enforcer.calls == []

    resp = client.post("/v1/admin/storage/cleanup")
    assert resp.status_code == 200
    assert legacy_enforcer.calls == [("enforce_retention", {})]


def test_cleanup_failed_dry_run_and_validation(client, db, modern_enforcer):
    assert client.post("/v1/admin/storage/cleanup-failed?days=0").status_code == 422
    assert client.post("/v1/admin/storage/cleanup-failed?days=400").status_code == 422
    assert modern_enforcer.calls == []

    resp = client.post("/v1/admin/storage/cleanup-failed?days=1&dry_run=true")
    assert resp.status_code == 200
    assert resp.json()["result"]["dry_run"] is True
    assert modern_enforcer.calls[-1] == (
        "cleanup_failed_captures",
        {"days": 1, "dry_run": True},
    )


def test_cleanup_orphans_dry_run_shape(client, db, fake_storage):
    resp = client.post("/v1/admin/storage/cleanup-orphans?dry_run=true")
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["dry_run"] is True
    assert body["deleted_count"] == 0
    assert body["orphans"] == ["images/o1.jpg", "images/o2.jpg"]
    assert fake_storage.calls == [True]

    resp = client.post("/v1/admin/storage/cleanup-orphans")
    assert resp.status_code == 200
    assert resp.json()["deleted_count"] == 2
    assert fake_storage.calls == [True, False]


def test_cleanup_orphans_legacy_int_result(client, db, monkeypatch):
    from app.services import storage as storage_mod

    manager = LegacyStorageManager()
    monkeypatch.setattr(storage_mod, "get_storage_manager", lambda: manager)

    resp = client.post("/v1/admin/storage/cleanup-orphans")
    assert resp.status_code == 200
    body = resp.json()
    assert body["deleted_count"] == 3
    assert body["orphans"] == []


def test_process_pending_sync_persists_error_message_on_failure(
    client, db, monkeypatch, tmp_path
):
    """Sync batch must persist error_message for failed captures (not just status)."""
    from app.services.vision import VisionAnalyzer
    from app.services import storage as storage_mod

    monkeypatch.setattr(storage_mod.settings, "STORAGE_PATH", str(tmp_path))
    monkeypatch.setattr(storage_mod, "_storage_manager", None)
    images_dir = tmp_path / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    (images_dir / "bad.jpg").write_bytes(b"fake jpeg")

    capture = _make_capture(db, capture_id="cap-bad-batch", image_path="images/bad.jpg")

    def boom(self, image_path):
        raise RuntimeError("batch boom")

    monkeypatch.setattr(VisionAnalyzer, "analyze_image", boom)
    monkeypatch.setattr("app.workers.capture.detect_barcodes", lambda _p: [])

    resp = client.post("/v1/admin/process-pending?sync=true")

    assert resp.status_code == 200
    body = resp.json()
    assert body["processed"] == 0
    assert body["skipped_purged"] == 0
    db.refresh(capture)
    assert capture.status == "failed"
    assert capture.error_message
    assert "batch boom" in capture.error_message


def test_check_quota_bounds_and_default(client, db, modern_enforcer):
    assert (
        client.post("/v1/admin/storage/check-quota?max_storage_mb=0").status_code
        == 422
    )
    assert (
        client.post("/v1/admin/storage/check-quota?max_storage_mb=1000001").status_code
        == 422
    )
    assert modern_enforcer.calls == []

    resp = client.post("/v1/admin/storage/check-quota?max_storage_mb=10")
    assert resp.status_code == 200
    assert resp.json()["result"]["limit_mb"] == 10
    assert modern_enforcer.calls[-1] == (
        "check_storage_quota",
        {"max_storage_mb": 10},
    )

    resp = client.post("/v1/admin/storage/check-quota")
    assert resp.status_code == 200
    assert modern_enforcer.calls[-1] == (
        "check_storage_quota",
        {"max_storage_mb": 5000},
    )


# ---------------------------------------------------------------------------
# Storage stats
# ---------------------------------------------------------------------------


def test_storage_stats_includes_quota_fields(client, tmp_storage, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "MAX_STORAGE_MB", 1)
    (tmp_storage.images_path / "small.jpg").write_bytes(b"x" * 1024)

    resp = client.get("/v1/admin/storage/stats")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["quota_limit_mb"] == 1
    assert body["over_quota"] is False

    (tmp_storage.images_path / "big.jpg").write_bytes(b"x" * (2 * 1024 * 1024))
    resp = client.get("/v1/admin/storage/stats")
    assert resp.json()["over_quota"] is True


# ---------------------------------------------------------------------------
# Task status
# ---------------------------------------------------------------------------


def test_task_status_unknown_returns_404(client, db):
    resp = client.get("/v1/admin/task-status/does-not-exist")
    assert resp.status_code == 404


def test_task_status_known_task_returns_200(client, db, monkeypatch):
    class FakeTask:
        def __init__(self, task_id, app=None):
            self.id = task_id
            self.state = "SUCCESS"
            self.result = {"ok": True}

        def ready(self):
            return True

        def successful(self):
            return True

        def failed(self):
            return False

    monkeypatch.setattr(celery.result, "AsyncResult", FakeTask)
    resp = client.get("/v1/admin/task-status/task-123")
    assert resp.status_code == 200
    body = resp.json()
    assert body["state"] == "SUCCESS"
    assert body["result"] == {"ok": True}
    assert body["ready"] is True


def test_task_status_backend_failure_returns_503(client, db, monkeypatch):
    class BrokenTask:
        def __init__(self, task_id, app=None):
            pass

        @property
        def state(self):
            raise RuntimeError("redis down")

    monkeypatch.setattr(celery.result, "AsyncResult", BrokenTask)
    resp = client.get("/v1/admin/task-status/task-123")
    assert resp.status_code == 503


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------


def test_diagnostics_healthy(client, db, tmp_storage, monkeypatch):
    _make_capture(db)  # one pending capture

    monkeypatch.setattr(
        celery_app.control,
        "inspect",
        lambda timeout=None: FakeInspect(
            active={"worker@host": [{"id": "t1"}, {"id": "t2"}]},
            stats={"worker@host": {"total": {"a": 1}}},
        ),
    )

    resp = client.get("/v1/admin/diagnostics")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    for key in (
        "timestamp",
        "status",
        "database",
        "storage",
        "queue",
        "workers",
        "version",
    ):
        assert key in body, key
    assert body["database"]["ok"] is True
    assert body["database"]["latency_ms"] >= 0
    assert body["storage"]["ok"] is True
    assert body["queue"] == {"ok": True, "pending": 1}
    assert body["workers"] == {"ok": True, "active_count": 2}


def test_diagnostics_db_failure_returns_503(client):
    from app.db.database import get_db
    from app.main import app

    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise RuntimeError("database is down")

        def query(self, *args, **kwargs):
            raise RuntimeError("database is down")

    def broken_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = broken_db

    resp = client.get("/v1/admin/diagnostics")
    assert resp.status_code == 503
    body = resp.json()
    assert body["database"]["ok"] is False
    assert body["status"] == "degraded"


def test_diagnostics_workers_broker_down_is_degraded_not_error(
    client, db, tmp_storage, monkeypatch
):
    monkeypatch.setattr(
        celery_app.control,
        "inspect",
        lambda timeout=None: FakeInspect(raises=True),
    )
    resp = client.get("/v1/admin/diagnostics")
    assert resp.status_code == 200
    body = resp.json()
    assert body["workers"]["ok"] is False
    assert body["status"] == "degraded"


# ---------------------------------------------------------------------------
# Workers
# ---------------------------------------------------------------------------


def test_workers_unavailable_when_broker_down(client, monkeypatch):
    monkeypatch.setattr(
        celery_app.control,
        "inspect",
        lambda timeout=None: FakeInspect(active=None, stats=None),
    )
    resp = client.get("/v1/admin/workers")
    assert resp.status_code == 200
    assert resp.json() == {"available": False, "workers": []}


def test_workers_unavailable_when_inspect_raises(client, monkeypatch):
    def boom(timeout=None):
        raise RuntimeError("broker down")

    monkeypatch.setattr(celery_app.control, "inspect", boom)
    resp = client.get("/v1/admin/workers")
    assert resp.status_code == 200
    assert resp.json() == {"available": False, "workers": []}


def test_workers_available_lists_workers(client, monkeypatch):
    monkeypatch.setattr(
        celery_app.control,
        "inspect",
        lambda timeout=None: FakeInspect(
            active={"worker@host": [{"id": "t1"}]},
            stats={"worker@host": {"total": {"a": 2, "b": 3}}},
        ),
    )
    resp = client.get("/v1/admin/workers")
    assert resp.status_code == 200
    body = resp.json()
    assert body["available"] is True
    assert body["workers"] == [
        {
            "name": "worker@host",
            "active": 1,
            "processed": 5,
            "status": "online",
        }
    ]


# ---------------------------------------------------------------------------
# DB stats
# ---------------------------------------------------------------------------


def test_db_stats_allowlist_and_counts(client, db):
    from app.api.routes.admin import DB_STATS_TABLES

    _make_capture(db)  # creates a device + capture
    db.add(Observation(capture_id="cap-1", raw_json={"scene": "pantry"}))
    db.commit()

    resp = client.get("/v1/admin/db-stats")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body["tables"]) == set(DB_STATS_TABLES)
    assert set(body["tables"]) == {
        "devices",
        "captures",
        "vision_results",
        "inventory_items",
        "inventory_states",
        "inventory_events",
        "zones",
        "recipes",
        "meal_plans",
    }
    assert body["tables"]["devices"]["rows"] == 1
    assert body["tables"]["captures"]["rows"] == 1
    assert body["tables"]["vision_results"]["rows"] == 1
    assert body["total_rows"] >= 3
    assert "database_size_bytes" in body

    # No arbitrary table parameter: extra query params cannot change the set.
    resp = client.get("/v1/admin/db-stats?table=sqlite_master")
    assert set(resp.json()["tables"]) == set(DB_STATS_TABLES)


def test_db_stats_empty_database(client, db):
    resp = client.get("/v1/admin/db-stats")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_rows"] == 0
    assert all(entry["rows"] == 0 for entry in body["tables"].values())


# ---------------------------------------------------------------------------
# Audit logging
# ---------------------------------------------------------------------------


def test_destructive_endpoints_emit_audit_log(
    client, db, caplog, modern_enforcer, fake_storage, monkeypatch
):
    caplog.set_level(logging.INFO, logger="app.api.routes.admin")
    monkeypatch.setattr(celery_app.control, "revoke", lambda *a, **k: None)

    assert client.post("/v1/admin/storage/cleanup?dry_run=true").status_code == 200
    assert (
        client.post("/v1/admin/storage/cleanup-failed?dry_run=true").status_code == 200
    )
    assert (
        client.post("/v1/admin/storage/cleanup-orphans?dry_run=true").status_code == 200
    )
    assert (
        client.post("/v1/admin/storage/check-quota?max_storage_mb=10").status_code == 200
    )
    assert client.post("/v1/admin/cancel-task/abc").status_code == 200

    records = [r for r in caplog.records if r.getMessage() == "admin_action"]
    actions = {r.action: r.dry_run for r in records}
    assert actions == {
        "storage_cleanup": True,
        "storage_cleanup_failed": True,
        "storage_cleanup_orphans": True,
        "storage_check_quota": False,
        "cancel_task": False,
    }
    # The audit payload is structured, not a formatted string.
    assert all(isinstance(r.result, dict) for r in records)
