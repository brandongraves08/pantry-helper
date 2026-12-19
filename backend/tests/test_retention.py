"""Tests for the image retention service and cleanup worker."""

import fcntl
from datetime import datetime, timedelta

import pytest
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db.models import Capture, Device
from app.services import storage as storage_module
from app.services.storage import get_storage_manager
from app.workers import retention as retention_module
from app.workers.retention import RetentionPolicyEnforcer

NOW = datetime(2026, 12, 17, 12, 0, 0)
RETENTION_DAYS = 30
CUTOFF = NOW - timedelta(days=RETENTION_DAYS)


@pytest.fixture
def tmp_storage(tmp_path, monkeypatch):
    """Point the storage singleton at a temporary directory."""
    monkeypatch.setattr(
        storage_module.settings, "STORAGE_PATH", str(tmp_path / "storage")
    )
    monkeypatch.setattr(storage_module, "_storage_manager", None)
    monkeypatch.setattr(retention_module, "_enforcer", None)
    yield tmp_path
    monkeypatch.setattr(storage_module, "_storage_manager", None)
    monkeypatch.setattr(retention_module, "_enforcer", None)


@pytest.fixture
def db_factory(db, monkeypatch):
    """Route the worker's SessionLocal at the in-memory test DB and freeze now."""
    factory = sessionmaker(bind=db.get_bind(), autocommit=False, autoflush=False)
    monkeypatch.setattr(retention_module, "SessionLocal", factory)
    monkeypatch.setattr(retention_module, "_utcnow", lambda: NOW)
    return factory


@pytest.fixture
def device(db):
    dev = Device(id="dev-1", name="Test device", token_hash="hash-1")
    db.add(dev)
    db.commit()
    return dev


def make_capture(
    db,
    capture_id,
    age,
    status="complete",
    with_file=True,
    captured_at=None,
    created_at=None,
):
    """Insert a capture; ``age`` is a timedelta before NOW."""
    manager = get_storage_manager()
    filename = f"{capture_id}.jpg"
    if with_file:
        (manager.images_path / filename).write_bytes(b"0123456789")
    timestamp = captured_at if captured_at is not None else NOW - age
    capture = Capture(
        id=capture_id,
        device_id="dev-1",
        trigger_type="door",
        captured_at=timestamp,
        image_path=f"images/{filename}",
        status=status,
        created_at=created_at if created_at is not None else timestamp,
    )
    db.add(capture)
    db.commit()
    return capture


def get_capture(db, capture_id):
    db.expire_all()
    return db.query(Capture).filter(Capture.id == capture_id).one()


def image_file(capture_id):
    return get_storage_manager().images_path / f"{capture_id}.jpg"


# --- RET-AC-1: window boundary ---------------------------------------------


def test_retention_purges_only_captures_strictly_older_than_cutoff(
    db, device, db_factory, tmp_storage
):
    just_old = make_capture(db, "just-old", timedelta(days=RETENTION_DAYS, seconds=1))
    just_new = make_capture(
        db, "just-new", timedelta(days=RETENTION_DAYS) - timedelta(seconds=1)
    )
    exactly_cutoff = make_capture(db, "exact", timedelta(days=RETENTION_DAYS))

    result = RetentionPolicyEnforcer(retention_days=RETENTION_DAYS).enforce_retention()

    assert result["success"] is True
    assert result["purged"] == 1

    old = get_capture(db, just_old.id)
    assert old.image_path is None
    assert old.image_purged_at is not None
    assert not image_file(just_old.id).exists()

    for capture in (just_new, exactly_cutoff):
        row = get_capture(db, capture.id)
        assert row.image_path == f"images/{capture.id}.jpg"
        assert row.image_purged_at is None
        assert image_file(capture.id).exists()


# --- RET-AC-2: dry run ------------------------------------------------------


def test_dry_run_reports_without_writing(db, device, db_factory, tmp_storage):
    make_capture(db, "expired-a", timedelta(days=RETENTION_DAYS + 1))
    make_capture(db, "expired-b", timedelta(days=RETENTION_DAYS + 2))
    before_rows = {
        c.id: c.image_path for c in db.query(Capture).all()
    }
    before_files = sorted(p.name for p in get_storage_manager().images_path.iterdir())

    result = RetentionPolicyEnforcer(retention_days=RETENTION_DAYS).enforce_retention(
        dry_run=True
    )

    assert result["success"] is True
    assert result["dry_run"] is True
    assert result["purged"] == 0
    assert result["would_purge"] == 2
    assert result["freed_mb"] > 0
    db.expire_all()
    assert {c.id: c.image_path for c in db.query(Capture).all()} == before_rows
    assert sorted(p.name for p in get_storage_manager().images_path.iterdir()) == before_files


# --- RET-AC-3: idempotency --------------------------------------------------


def test_second_run_purges_nothing(db, device, db_factory, tmp_storage):
    make_capture(db, "expired-a", timedelta(days=RETENTION_DAYS + 1))
    make_capture(db, "expired-b", timedelta(days=RETENTION_DAYS + 2))
    enforcer = RetentionPolicyEnforcer(retention_days=RETENTION_DAYS)

    first = enforcer.enforce_retention()
    second = enforcer.enforce_retention()

    assert first["purged"] == 2
    assert second["purged"] == 0
    assert second["scanned"] == 0
    assert second["success"] is True


# --- RET-AC-4: batching -----------------------------------------------------


def test_batches_more_rows_than_one_batch(db, device, db_factory, tmp_storage):
    for i in range(5):
        make_capture(db, f"expired-{i}", timedelta(days=RETENTION_DAYS + 1))

    selects = []
    engine = db.get_bind()

    def before_cursor_execute(conn, cursor, statement, params, context, executemany):
        if "FROM captures" in statement:
            selects.append(statement)

    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    try:
        result = RetentionPolicyEnforcer(
            retention_days=RETENTION_DAYS, batch_size=2
        ).enforce_retention()
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor_execute)

    assert result["purged"] == 5
    assert result["batches"] == 3
    assert len(selects) == 3
    assert db.query(Capture).filter(Capture.image_path.is_(None)).count() == 5


# --- RET-AC-5: missing file -------------------------------------------------


def test_missing_file_is_marked_purged_and_counted_missing(
    db, device, db_factory, tmp_storage
):
    make_capture(db, "missing", timedelta(days=RETENTION_DAYS + 1), with_file=False)

    result = RetentionPolicyEnforcer(retention_days=RETENTION_DAYS).enforce_retention()

    assert result["missing"] == 1
    assert result["errors"] == 0
    row = get_capture(db, "missing")
    assert row.image_path is None
    assert row.image_purged_at is not None


# --- RET-AC-6: per-file failure --------------------------------------------


def test_delete_error_does_not_mark_capture_purged(
    db, device, db_factory, tmp_storage, monkeypatch
):
    """A real delete/stat failure must not mark the capture purged.

    Regression: storage.delete_image()/get_image_size() used to swallow
    unexpected OS errors and return False/0, which made the worker treat a
    permission/IO failure as 'file already gone' and null out image_path.
    """
    make_capture(db, "perm", timedelta(days=RETENTION_DAYS + 1))
    make_capture(db, "ok", timedelta(days=RETENTION_DAYS + 2))
    manager = get_storage_manager()
    real_delete = manager.delete_image

    def flaky_delete(path, *, raise_on_error=False):
        if path.endswith("perm.jpg"):
            if raise_on_error:
                raise PermissionError("permission denied")
            return False
        return real_delete(path, raise_on_error=raise_on_error)

    monkeypatch.setattr(manager, "delete_image", flaky_delete)

    result = RetentionPolicyEnforcer(retention_days=RETENTION_DAYS).enforce_retention()

    assert result["errors"] == 1
    assert result["purged"] == 1
    assert result["missing"] == 0

    perm = get_capture(db, "perm")
    assert perm.image_path == "images/perm.jpg"
    assert perm.image_purged_at is None
    assert image_file("perm").exists()

    ok = get_capture(db, "ok")
    assert ok.image_path is None
    assert ok.image_purged_at is not None
    assert not image_file("ok").exists()


def test_stat_error_does_not_mark_capture_purged(
    db, device, db_factory, tmp_storage, monkeypatch
):
    """A stat() failure must not make retention treat an existing file as missing."""
    make_capture(db, "nostat", timedelta(days=RETENTION_DAYS + 1))
    manager = get_storage_manager()
    real_size = manager.get_image_size

    def flaky_size(path, *, raise_on_error=False):
        if path.endswith("nostat.jpg"):
            if raise_on_error:
                raise PermissionError("stat denied")
            return 0
        return real_size(path, raise_on_error=raise_on_error)

    monkeypatch.setattr(manager, "get_image_size", flaky_size)

    result = RetentionPolicyEnforcer(retention_days=RETENTION_DAYS).enforce_retention()

    assert result["errors"] == 1
    assert result["purged"] == 0
    assert result["missing"] == 0

    row = get_capture(db, "nostat")
    assert row.image_path == "images/nostat.jpg"
    assert row.image_purged_at is None
    assert image_file("nostat").exists()


# --- RET-AC-7: batch commit failure ----------------------------------------


def test_batch_commit_failure_rolls_back_that_batch(
    db, device, db_factory, tmp_storage, monkeypatch
):
    for i in range(3):
        make_capture(db, f"expired-{i}", timedelta(days=RETENTION_DAYS + 1))

    session = db_factory()
    real_commit = session.commit
    calls = {"n": 0}

    def flaky_commit():
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("commit exploded")
        return real_commit()

    monkeypatch.setattr(session, "commit", flaky_commit)
    monkeypatch.setattr(retention_module, "SessionLocal", lambda: session)

    result = RetentionPolicyEnforcer(
        retention_days=RETENTION_DAYS, batch_size=2
    ).enforce_retention()

    assert result["success"] is False
    assert "commit exploded" in result["error"]
    db.expire_all()
    purged = db.query(Capture).filter(Capture.image_path.is_(None)).count()
    assert purged == 2  # first batch stayed committed
    assert db.query(Capture).filter(Capture.image_path.isnot(None)).count() == 1


# --- RET-AC-8: concurrent run lock -----------------------------------------


def test_concurrent_run_is_skipped_while_lock_held(
    db, device, db_factory, tmp_storage
):
    make_capture(db, "expired", timedelta(days=RETENTION_DAYS + 1))
    manager = get_storage_manager()
    lock_path = manager.storage_path / ".retention.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    enforcer = RetentionPolicyEnforcer(retention_days=RETENTION_DAYS)

    fd = open(lock_path, "a+")
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        held = enforcer.enforce_retention()
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        fd.close()

    assert held["success"] is True
    assert held["skipped"] is True
    assert held["reason"] == "already_running"
    assert get_capture(db, "expired").image_path == "images/expired.jpg"

    after = enforcer.enforce_retention()
    assert after["skipped"] is False
    assert after["purged"] == 1


# --- RET-AC-9: empty dataset ------------------------------------------------


def test_empty_capture_table_returns_zeroes(db, db_factory, tmp_storage):
    result = RetentionPolicyEnforcer(retention_days=RETENTION_DAYS).enforce_retention()

    assert result["success"] is True
    assert result["skipped"] is False
    for key in ("scanned", "purged", "missing", "errors", "batches"):
        assert result[key] == 0
    assert result["freed_mb"] == 0


# --- RET-AC-12: quota -------------------------------------------------------


def test_under_quota_does_not_run_retention(monkeypatch, tmp_storage):
    enforcer = RetentionPolicyEnforcer()
    calls = []
    monkeypatch.setattr(
        enforcer, "enforce_retention", lambda **kw: calls.append(kw) or {"success": True}
    )
    monkeypatch.setattr(
        enforcer.storage_manager,
        "get_storage_stats",
        lambda: {"total_size_mb": 10.0},
    )

    result = enforcer.check_storage_quota(max_storage_mb=5000)

    assert result["over_quota"] is False
    assert calls == []


def test_over_quota_runs_retention_and_reports_freed_mb(monkeypatch, tmp_storage):
    enforcer = RetentionPolicyEnforcer()
    calls = []
    monkeypatch.setattr(
        enforcer, "enforce_retention", lambda **kw: calls.append(kw) or {"success": True}
    )
    sizes = iter([10.0, 4.0])
    monkeypatch.setattr(
        enforcer.storage_manager,
        "get_storage_stats",
        lambda: {"total_size_mb": next(sizes)},
    )

    result = enforcer.check_storage_quota(max_storage_mb=5)

    assert result["over_quota"] is True
    assert result["freed_mb"] == pytest.approx(6.0)
    assert calls == [{}]


def test_quota_defaults_to_settings(monkeypatch, tmp_storage):
    enforcer = RetentionPolicyEnforcer()
    monkeypatch.setattr(settings, "MAX_STORAGE_MB", 7)
    monkeypatch.setattr(
        enforcer.storage_manager,
        "get_storage_stats",
        lambda: {"total_size_mb": 1.0},
    )

    result = enforcer.check_storage_quota()

    assert result["limit_mb"] == 7


# --- policy bounds ---------------------------------------------------------


def test_retention_days_and_batch_size_are_clamped(tmp_storage):
    assert RetentionPolicyEnforcer(retention_days=0).retention_days == 1
    assert RetentionPolicyEnforcer(retention_days=9999).retention_days == 365
    assert RetentionPolicyEnforcer(batch_size=0).batch_size == 1
    assert RetentionPolicyEnforcer(batch_size=9999).batch_size == 1000


# --- failed-capture cleanup ------------------------------------------------


def test_failed_cleanup_only_touches_old_failed_captures(
    db, device, db_factory, tmp_storage
):
    make_capture(db, "old-failed", timedelta(days=8), status="failed")
    make_capture(db, "new-failed", timedelta(days=1), status="failed")
    make_capture(db, "old-complete", timedelta(days=8), status="complete")

    result = RetentionPolicyEnforcer().cleanup_failed_captures(days=7)

    assert result["success"] is True
    assert result["purged"] == 1
    assert get_capture(db, "old-failed").image_path is None
    assert get_capture(db, "new-failed").image_path == "images/new-failed.jpg"
    assert get_capture(db, "old-complete").image_path == "images/old-complete.jpg"


def test_failed_cleanup_dry_run_writes_nothing(db, device, db_factory, tmp_storage):
    make_capture(db, "old-failed", timedelta(days=8), status="failed")

    result = RetentionPolicyEnforcer().cleanup_failed_captures(days=7, dry_run=True)

    assert result["dry_run"] is True
    assert result["would_purge"] == 1
    assert get_capture(db, "old-failed").image_path == "images/old-failed.jpg"
    assert image_file("old-failed").exists()


# --- celery task enable flag ------------------------------------------------


def test_celery_task_skips_when_retention_disabled(monkeypatch):
    from app.workers import celery_app as celery_module

    monkeypatch.setattr(settings, "ENABLE_IMAGE_RETENTION", False)

    result = celery_module.enforce_image_retention.apply().get()

    assert result == {"skipped": True}


def test_celery_task_runs_enforcer_when_enabled(monkeypatch):
    from app.workers import celery_app as celery_module

    monkeypatch.setattr(settings, "ENABLE_IMAGE_RETENTION", True)
    sentinel = {"success": True, "purged": 3}
    monkeypatch.setattr(
        retention_module, "_enforcer", type("E", (), {"enforce_retention": lambda self: sentinel})()
    )

    result = celery_module.enforce_image_retention.apply().get()

    assert result == sentinel


# --- NULL image_path readers ------------------------------------------------


def test_capture_detail_tolerates_purged_image(db, device, client):
    from datetime import datetime

    capture = Capture(
        id="purged-detail",
        device_id=device.id,
        trigger_type="door",
        captured_at=datetime(2026, 12, 1, 10, 0, 0),
        image_path=None,
        image_purged_at=datetime(2026, 12, 2, 10, 0, 0),
        status="complete",
    )
    db.add(capture)
    db.commit()

    response = client.get("/v1/captures/purged-detail")

    assert response.status_code == 200
    assert response.json()["image_path"] is None


def test_capture_image_route_returns_404_for_purged_image(db, device, client):
    from datetime import datetime

    capture = Capture(
        id="purged-image",
        device_id=device.id,
        trigger_type="door",
        captured_at=datetime(2026, 12, 1, 10, 0, 0),
        image_path=None,
        image_purged_at=datetime(2026, 12, 2, 10, 0, 0),
        status="complete",
    )
    db.add(capture)
    db.commit()

    response = client.get("/v1/captures/purged-image/image")

    assert response.status_code == 404


def test_capture_processor_marks_purged_image_failed(
    db, device, db_factory, tmp_storage, monkeypatch
):
    from app.db import session as db_session
    from app.workers.capture import CaptureProcessor

    monkeypatch.setattr(db_session, "SessionLocal", db_factory)
    capture = make_capture(db, "purged-worker", timedelta(days=1))
    capture.image_path = None
    db.commit()

    processor = CaptureProcessor()
    assert processor.process_capture("purged-worker") is False

    row = get_capture(db, "purged-worker")
    assert row.status == "failed"
    assert "purged" in (row.error_message or "")


# --- RET-AC-13: migration ---------------------------------------------------


def test_migration_012_makes_image_path_nullable_and_adds_purged_at(
    tmp_path, monkeypatch
):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect, text
    from pathlib import Path

    database = tmp_path / "revision-011.sqlite"
    url = f"sqlite:///{database}"
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
        )
        connection.execute(text("INSERT INTO alembic_version VALUES ('011')"))
        connection.execute(
            text(
                "CREATE TABLE captures ("
                "id VARCHAR NOT NULL PRIMARY KEY, "
                "image_path VARCHAR NOT NULL)"
            )
        )
        connection.execute(
            text("INSERT INTO captures (id, image_path) VALUES ('c1', 'images/c1.jpg')")
        )

    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)

    command.upgrade(config, "012")

    with engine.connect() as connection:
        columns = {c["name"]: c for c in inspect(connection).get_columns("captures")}
        assert columns["image_path"]["nullable"] is True
        assert "image_purged_at" in columns
        assert connection.execute(
            text("SELECT image_path FROM captures")
        ).scalar_one() == "images/c1.jpg"

    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO captures (id, image_path) VALUES ('c2', NULL)"
            )
        )

    with pytest.raises(RuntimeError, match="image_path IS NULL"):
        command.downgrade(config, "011")

    engine.dispose()
