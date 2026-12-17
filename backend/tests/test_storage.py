"""Tests for StorageManager path safety and orphan cleanup."""

from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

from app.db.models import Capture, Device
from app.services import storage as storage_module
from app.services.storage import StorageManager


@pytest.fixture
def manager(tmp_path, monkeypatch):
    monkeypatch.setattr(
        storage_module.settings, "STORAGE_PATH", str(tmp_path / "storage")
    )
    return StorageManager()


@pytest.fixture
def session_factory(db):
    return sessionmaker(bind=db.get_bind(), autocommit=False, autoflush=False)


def _write(path: Path, data: bytes = b"image-bytes") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


# --- path safety -----------------------------------------------------------


def test_is_image_path_safe_accepts_relative_path_inside_storage(manager):
    assert manager.is_image_path_safe("images/capture.jpg") is True


def test_is_image_path_safe_rejects_parent_traversal(manager):
    assert manager.is_image_path_safe("../outside.jpg") is False
    assert manager.is_image_path_safe("images/../../outside.jpg") is False


def test_is_image_path_safe_rejects_absolute_path(manager, tmp_path):
    assert manager.is_image_path_safe(str(tmp_path / "outside.jpg")) is False


def test_delete_image_rejects_traversal_and_keeps_target(manager, tmp_path):
    outside = _write(tmp_path / "outside.jpg")

    assert manager.delete_image("../outside.jpg") is False
    assert outside.exists()


def test_delete_image_rejects_absolute_path_and_keeps_target(manager, tmp_path):
    target = _write(tmp_path / "absolute.jpg")

    assert manager.delete_image(str(target)) is False
    assert target.exists()


def test_delete_image_rejects_symlink_escape(manager, tmp_path):
    outside = _write(tmp_path / "secret.jpg")
    link = manager.images_path / "link.jpg"
    link.symlink_to(outside)

    assert manager.delete_image("images/link.jpg") is False
    assert outside.exists()


def test_get_image_size_rejects_unsafe_paths(manager, tmp_path):
    outside = _write(tmp_path / "outside.jpg")

    assert manager.get_image_size("../outside.jpg") == 0
    assert manager.get_image_size(str(outside)) == 0


def test_delete_image_missing_file_returns_false(manager):
    assert manager.delete_image("images/does-not-exist.jpg") is False


def test_delete_image_deletes_file_inside_storage(manager):
    target = _write(manager.images_path / "capture.jpg")

    assert manager.delete_image("images/capture.jpg") is True
    assert not target.exists()


def test_get_image_size_reads_file_inside_storage(manager):
    _write(manager.images_path / "capture.jpg", b"12345")

    assert manager.get_image_size("images/capture.jpg") == 5


# --- orphan cleanup --------------------------------------------------------


def _seed_capture_with_image(db, image_name: str) -> None:
    device = Device(id=f"dev-{image_name}", name="Test", token_hash=f"hash-{image_name}")
    db.add(device)
    db.flush()
    db.add(
        Capture(
            id=f"cap-{image_name}",
            device_id=device.id,
            trigger_type="door",
            captured_at=datetime.utcnow(),
            image_path=f"images/{image_name}",
            status="complete",
        )
    )
    db.commit()


def test_cleanup_orphaned_images_deletes_only_unreferenced_files(
    manager, db, session_factory, monkeypatch
):
    monkeypatch.setattr("app.db.database.SessionLocal", session_factory)
    _seed_capture_with_image(db, "keep.jpg")
    kept = _write(manager.images_path / "keep.jpg")
    orphan = _write(manager.images_path / "orphan.jpg")

    result = manager.cleanup_orphaned_images()

    assert result["deleted_count"] == 1
    assert result["dry_run"] is False
    assert kept.exists()
    assert not orphan.exists()


def test_cleanup_orphaned_images_dry_run_deletes_nothing(
    manager, db, session_factory, monkeypatch
):
    monkeypatch.setattr("app.db.database.SessionLocal", session_factory)
    _seed_capture_with_image(db, "keep.jpg")
    kept = _write(manager.images_path / "keep.jpg")
    orphan = _write(manager.images_path / "orphan.jpg")

    result = manager.cleanup_orphaned_images(dry_run=True)

    assert result["deleted_count"] == 0
    assert result["dry_run"] is True
    assert "orphan.jpg" in result["orphans"]
    assert kept.exists()
    assert orphan.exists()


def test_cleanup_orphaned_images_survives_session_factory_failure(
    manager, monkeypatch
):
    def boom():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr("app.db.database.SessionLocal", boom)

    result = manager.cleanup_orphaned_images()

    assert result["deleted_count"] == 0
    assert result["success"] is False
    assert "database unavailable" in result["error"]
