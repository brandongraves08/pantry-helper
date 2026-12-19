"""Tests for device management endpoints.

Every test takes ``client``/``db`` from conftest (never a module-level
``TestClient(app)``, which would bypass the ``get_db`` override) and the
Phase 5 device spec rules are pinned individually:

- DEV-AC-1  delete with dependents -> 409, nothing removed
- DEV-AC-2  force delete removes/counts dependents, rollback keeps the device
- DEV-AC-3  PATCH: enabled rejected, name updated, empty body no-op
- DEV-AC-4  path-unsafe device_id rejected
- DEV-AC-5  name validation + duplicate id
- DEV-AC-6  bounded pagination
- DEV-AC-7  capture status filter validated
- DEV-AC-8  shared bearer token on writes only
- DEV-AC-9  this module has no module-level client
"""

import sys
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import (
    Capture,
    Device,
    InventoryEvent,
    InventoryItem,
    InventoryReview,
    Observation,
    Zone,
    ZoneDetection,
    ZonePattern,
)
from app.middleware import api_auth
from app.auth import TokenManager


# ---------------------------------------------------------------------------
# Helpers and fixtures
# ---------------------------------------------------------------------------

def make_device(client: TestClient, device_id: str = "dev-1", name: str = "Camera") -> dict:
    resp = client.post("/v1/devices", json={"name": name, "device_id": device_id})
    assert resp.status_code == 200, resp.text
    return resp.json()


def add_device_row(db: Session, device_id: str = "dev-row", name: str = "Row Camera") -> Device:
    device = Device(
        id=device_id,
        name=name,
        token_hash=TokenManager.hash_token(TokenManager.generate_token()),
    )
    db.add(device)
    db.commit()
    return device


def make_capture(
    db: Session,
    device_id: str,
    image_path: str = "images/a.jpg",
    status: str = "complete",
    created_at: datetime | None = None,
) -> Capture:
    capture = Capture(
        device_id=device_id,
        trigger_type="door",
        captured_at=created_at or datetime.utcnow(),
        image_path=image_path,
        status=status,
    )
    db.add(capture)
    db.commit()
    db.refresh(capture)
    return capture


@pytest.fixture
def storage(tmp_path, monkeypatch):
    """Point the StorageManager singleton at a per-test temp directory."""
    from app.services import storage as storage_module

    monkeypatch.setattr(storage_module.settings, "STORAGE_PATH", str(tmp_path))
    monkeypatch.setattr(storage_module, "_storage_manager", None)
    manager = storage_module.get_storage_manager()
    return manager, tmp_path


def write_image(tmp_path, relative_path: str = "images/a.jpg", data: bytes = b"jpeg-bytes"):
    target = tmp_path / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return target


@pytest.fixture
def token_enforced(monkeypatch):
    token = "test-shared-token"
    monkeypatch.setattr(api_auth, "_EXPECTED", token)
    return token


# ---------------------------------------------------------------------------
# DEV-AC-9: no module-level TestClient
# ---------------------------------------------------------------------------

def test_module_has_no_module_level_test_client():
    module = sys.modules[__name__]
    assert not hasattr(module, "client")
    assert not hasattr(module, "app")


# ---------------------------------------------------------------------------
# List / pagination (DEV-AC-6)
# ---------------------------------------------------------------------------

def test_list_devices_empty(client: TestClient, db: Session):
    response = client.get("/v1/devices")

    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 0
    assert data["items"] == []


def test_list_devices_paginates_and_reports_total(client: TestClient, db: Session):
    for i in range(3):
        add_device_row(db, device_id=f"dev-{i}", name=f"Camera {i}")

    first = client.get("/v1/devices?skip=0&limit=2")
    second = client.get("/v1/devices?skip=2&limit=2")

    assert first.status_code == 200
    assert len(first.json()["items"]) == 2
    assert first.json()["total"] == 3
    assert first.json()["limit"] == 2
    assert second.status_code == 200
    assert len(second.json()["items"]) == 1


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "skip=-1"])
def test_list_devices_rejects_out_of_range_pagination(client: TestClient, query: str):
    response = client.get(f"/v1/devices?{query}")

    assert response.status_code == 422


def test_list_devices_accepts_max_limit(client: TestClient):
    response = client.get("/v1/devices?limit=100")

    assert response.status_code == 200


# ---------------------------------------------------------------------------
# Get / health / captures (DEV-AC-7)
# ---------------------------------------------------------------------------

def test_get_device(client: TestClient, db: Session):
    add_device_row(db, device_id="dev-get", name="Get Camera")

    response = client.get("/v1/devices/dev-get")

    assert response.status_code == 200
    assert response.json()["id"] == "dev-get"
    assert response.json()["name"] == "Get Camera"
    assert "status" in response.json()


def test_get_device_not_found(client: TestClient):
    assert client.get("/v1/devices/non-existent-id").status_code == 404


def test_get_device_health(client: TestClient, db: Session):
    device = add_device_row(db, device_id="dev-health")
    make_capture(db, device.id)

    response = client.get(f"/v1/devices/{device.id}/health")

    assert response.status_code == 200
    data = response.json()
    assert data["device_id"] == device.id
    assert "is_healthy" in data
    assert data["captures_7d"] == 1


def test_get_device_health_not_found(client: TestClient):
    assert client.get("/v1/devices/nope/health").status_code == 404


def test_get_device_captures_filters_status(client: TestClient, db: Session):
    device = add_device_row(db, device_id="dev-caps")
    make_capture(db, device.id, status="complete")
    make_capture(db, device.id, status="failed")
    make_capture(db, device.id, status="stored")

    all_caps = client.get(f"/v1/devices/{device.id}/captures?days=7")
    failed = client.get(f"/v1/devices/{device.id}/captures?days=7&status=failed")

    assert all_caps.status_code == 200
    assert all_caps.json()["total"] == 3
    assert failed.status_code == 200
    assert failed.json()["status_filter"] == "failed"
    assert failed.json()["total"] == 1
    assert failed.json()["captures"][0]["status"] == "failed"


def test_get_device_captures_rejects_invalid_status(client: TestClient, db: Session):
    device = add_device_row(db, device_id="dev-bad-status")

    response = client.get(f"/v1/devices/{device.id}/captures?status=bogus")

    assert response.status_code == 422


@pytest.mark.parametrize("days", [0, 91])
def test_get_device_captures_rejects_out_of_range_days(client: TestClient, db: Session, days: int):
    device = add_device_row(db, device_id="dev-days")

    assert client.get(f"/v1/devices/{device.id}/captures?days={days}").status_code == 422


def test_get_device_captures_not_found(client: TestClient):
    assert client.get("/v1/devices/non-existent/captures").status_code == 404


def test_get_device_captures_limit_skip(client: TestClient, db: Session):
    """Device captures listing must be bounded/paginated (default cap + limit/skip)."""
    device = add_device_row(db, device_id="dev-cap-page")
    for i in range(5):
        make_capture(db, device.id, status="complete")

    resp = client.get(f"/v1/devices/{device.id}/captures?days=7&limit=2&skip=1")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 5
    assert body["limit"] == 2
    assert body["skip"] == 1
    assert len(body["captures"]) == 2

    # Default limit is present and sane.
    resp2 = client.get(f"/v1/devices/{device.id}/captures?days=7")
    assert resp2.status_code == 200
    body2 = resp2.json()
    assert body2["limit"] == 100
    assert body2["skip"] == 0
    assert body2["total"] == 5


def test_get_device_captures_rejects_bad_pagination(client: TestClient, db: Session):
    device = add_device_row(db, device_id="dev-cap-badpage")
    assert client.get(f"/v1/devices/{device.id}/captures?limit=0").status_code == 422
    assert client.get(f"/v1/devices/{device.id}/captures?limit=501").status_code == 422
    assert client.get(f"/v1/devices/{device.id}/captures?skip=-1").status_code == 422


# ---------------------------------------------------------------------------
# Create validation (DEV-AC-4, DEV-AC-5)
# ---------------------------------------------------------------------------

def test_create_device(client: TestClient, db: Session):
    response = client.post(
        "/v1/devices", json={"name": "New Camera", "device_id": "new-device"}
    )

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == "new-device"
    assert data["name"] == "New Camera"
    assert data["status"] == "inactive"
    assert data["device_token"]
    assert db.query(Device).filter_by(id="new-device").one()


def test_create_device_auto_id(client: TestClient):
    response = client.post("/v1/devices", json={"name": "Auto ID Camera"})

    assert response.status_code == 200
    assert response.json()["id"]
    assert response.json()["device_token"]


def test_create_device_missing_name(client: TestClient):
    assert client.post("/v1/devices", json={"device_id": "test"}).status_code == 422


@pytest.mark.parametrize("name", ["", "   ", "\t\n"])
def test_create_device_rejects_blank_name(client: TestClient, db: Session, name: str):
    response = client.post("/v1/devices", json={"name": name, "device_id": "blank-name"})

    assert response.status_code == 422
    assert db.query(Device).count() == 0


def test_create_device_name_length_bounds(client: TestClient):
    too_long = client.post("/v1/devices", json={"name": "x" * 101, "device_id": "long-name"})
    max_ok = client.post("/v1/devices", json={"name": "x" * 100, "device_id": "max-name"})

    assert too_long.status_code == 422
    assert max_ok.status_code == 200


def test_create_device_strips_name(client: TestClient):
    response = client.post("/v1/devices", json={"name": "  Camera  ", "device_id": "stripped"})

    assert response.status_code == 200
    assert response.json()["name"] == "Camera"


def test_create_device_duplicate_id_conflicts(client: TestClient, db: Session):
    add_device_row(db, device_id="dupe")

    response = client.post("/v1/devices", json={"name": "Other", "device_id": "dupe"})

    assert response.status_code == 409
    assert db.query(Device).filter_by(id="dupe").count() == 1


@pytest.mark.parametrize(
    "device_id",
    ["../../etc", "a/b", "has space", "..", "-leading", ".dot", "x" * 65, ""],
)
def test_create_device_rejects_unsafe_device_id(
    client: TestClient, db: Session, device_id: str
):
    response = client.post("/v1/devices", json={"name": "Unsafe", "device_id": device_id})

    assert response.status_code == 422
    assert db.query(Device).count() == 0


@pytest.mark.parametrize("device_id", ["A", "dev-01_A.b", "x" * 64])
def test_create_device_accepts_safe_device_id(client: TestClient, device_id: str):
    response = client.post("/v1/devices", json={"name": "Safe", "device_id": device_id})

    assert response.status_code == 200
    assert response.json()["id"] == device_id


# ---------------------------------------------------------------------------
# Update (DEV-AC-3)
# ---------------------------------------------------------------------------

def test_update_device_name(client: TestClient, db: Session):
    add_device_row(db, device_id="dev-upd", name="Old")

    response = client.patch("/v1/devices/dev-upd", json={"name": "New"})

    assert response.status_code == 200
    assert response.json()["name"] == "New"
    assert db.query(Device).filter_by(id="dev-upd").one().name == "New"


def test_update_device_rejects_enabled(client: TestClient, db: Session):
    add_device_row(db, device_id="dev-enabled")

    response = client.patch("/v1/devices/dev-enabled", json={"enabled": False})

    assert response.status_code == 422
    # The silent ignore is gone, and the row is untouched.
    assert db.query(Device).filter_by(id="dev-enabled").one().name == "Row Camera"


def test_update_device_rejects_unknown_field(client: TestClient, db: Session):
    add_device_row(db, device_id="dev-unknown")

    response = client.patch("/v1/devices/dev-unknown", json={"colour": "red"})

    assert response.status_code == 422


def test_update_device_empty_body_is_noop(client: TestClient, db: Session):
    add_device_row(db, device_id="dev-noop", name="Unchanged")

    response = client.patch("/v1/devices/dev-noop", json={})

    assert response.status_code == 200
    assert response.json()["name"] == "Unchanged"


def test_update_device_rejects_blank_name(client: TestClient, db: Session):
    add_device_row(db, device_id="dev-blank")

    assert client.patch("/v1/devices/dev-blank", json={"name": "  "}).status_code == 422


def test_update_device_not_found(client: TestClient):
    assert client.patch("/v1/devices/non-existent", json={"name": "x"}).status_code == 404


# ---------------------------------------------------------------------------
# Authorization (DEV-AC-8) -- shared bearer token, no user/admin model (D2)
# ---------------------------------------------------------------------------

def test_writes_require_token(client: TestClient, token_enforced: str, db: Session):
    add_device_row(db, device_id="dev-auth")

    post = client.post("/v1/devices", json={"name": "Auth", "device_id": "auth-dev"})
    patch = client.patch("/v1/devices/dev-auth", json={"name": "Nope"})
    delete = client.delete("/v1/devices/dev-auth")

    assert [post.status_code, patch.status_code, delete.status_code] == [401, 401, 401]
    assert db.query(Device).filter_by(id="dev-auth").one().name == "Row Camera"


def test_writes_with_token_succeed(client: TestClient, token_enforced: str):
    headers = {"Authorization": f"Bearer {token_enforced}"}

    post = client.post(
        "/v1/devices", json={"name": "Auth", "device_id": "auth-dev"}, headers=headers
    )
    patch = client.patch("/v1/devices/auth-dev", json={"name": "Renamed"}, headers=headers)
    delete = client.delete("/v1/devices/auth-dev", headers=headers)

    assert post.status_code == 200
    assert patch.status_code == 200
    assert patch.json()["name"] == "Renamed"
    assert delete.status_code == 200


def test_reads_do_not_require_token(client: TestClient, token_enforced: str, db: Session):
    add_device_row(db, device_id="dev-read")

    assert client.get("/v1/devices").status_code == 200
    assert client.get("/v1/devices/dev-read").status_code == 200
    assert client.get("/v1/devices/dev-read/health").status_code == 200


# ---------------------------------------------------------------------------
# Delete (DEV-AC-1, DEV-AC-2)
# ---------------------------------------------------------------------------

def test_delete_device_without_dependents(client: TestClient, db: Session):
    add_device_row(db, device_id="dev-solo")

    response = client.delete("/v1/devices/dev-solo")

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert db.query(Device).filter_by(id="dev-solo").first() is None


def test_delete_device_not_found(client: TestClient):
    assert client.delete("/v1/devices/non-existent").status_code == 404


def test_delete_device_with_captures_conflicts(client: TestClient, db: Session, storage):
    manager, tmp_path = storage
    device = add_device_row(db, device_id="dev-has-caps")
    make_capture(db, device.id, image_path="images/keep.jpg")
    image = write_image(tmp_path, "images/keep.jpg")

    response = client.delete(f"/v1/devices/{device.id}")

    assert response.status_code == 409
    assert response.json()["detail"].startswith("DEVICE_HAS_DEPENDENTS: ")
    assert "1 captures and 0 zones" in response.json()["detail"]
    assert db.query(Device).filter_by(id=device.id).first() is not None
    assert db.query(Capture).filter_by(device_id=device.id).count() == 1
    assert image.exists()


def test_delete_device_with_zones_conflicts(client: TestClient, db: Session):
    device = add_device_row(db, device_id="dev-has-zones")
    db.add(Zone(device_id=device.id, name="Shelf", x=0, y=0, width=1, height=1))
    db.commit()

    response = client.delete(f"/v1/devices/{device.id}")

    assert response.status_code == 409
    assert "0 captures and 1 zones" in response.json()["detail"]


def test_force_delete_removes_dependents_and_files(client: TestClient, db: Session, storage):
    manager, tmp_path = storage
    device = add_device_row(db, device_id="dev-force")
    device_id = device.id
    item = InventoryItem(canonical_name="Milk")
    db.add(item)
    db.commit()

    capped = make_capture(db, device.id, image_path="images/present.jpg")
    missing = make_capture(db, device.id, image_path="images/gone.jpg")
    capped_id, missing_id = capped.id, missing.id
    present_image = write_image(tmp_path, "images/present.jpg")

    observation = Observation(capture_id=capped.id, raw_json={"items": []})
    db.add(observation)
    db.commit()
    db.add(InventoryReview(capture_id=missing.id))
    db.add(InventoryEvent(item_id=item.id, capture_id=capped.id, event_type="seen"))
    zone = Zone(device_id=device.id, name="Shelf", x=0, y=0, width=1, height=1)
    db.add(zone)
    db.commit()
    db.add(ZonePattern(zone_id=zone.id, inventory_item_id=item.id))
    db.add(ZoneDetection(
        observation_id=observation.id,
        zone_id=zone.id,
        detected_class="milk",
        confidence=0.9,
        bbox_x=0,
        bbox_y=0,
        bbox_w=1,
        bbox_h=1,
    ))
    db.commit()

    response = client.delete(f"/v1/devices/{device.id}?force=true")

    assert response.status_code == 200, response.text
    deleted = response.json()["deleted"]
    assert deleted["device"] == 1
    assert deleted["captures"] == 2
    assert deleted["vision_results"] == 1
    assert deleted["zones"] == 1
    assert deleted["zone_patterns"] == 1
    assert deleted["zone_detections"] == 1
    assert deleted["inventory_reviews"] == 1
    assert deleted["inventory_events_unlinked"] == 1
    assert deleted["images"] == 1  # the missing file is ignored, not an error

    # No orphaned rows survive the forced delete.
    assert db.query(Device).filter_by(id=device_id).first() is None
    assert db.query(Capture).filter_by(device_id=device_id).count() == 0
    assert db.query(Observation).filter_by(capture_id=capped_id).count() == 0
    assert db.query(InventoryReview).filter_by(capture_id=missing_id).count() == 0
    assert db.query(Zone).filter_by(device_id=device_id).count() == 0
    assert db.query(ZonePattern).count() == 0
    assert db.query(ZoneDetection).count() == 0
    assert db.query(InventoryEvent).one().capture_id is None
    assert not present_image.exists()


def test_force_delete_rolls_back_on_commit_failure(
    client: TestClient, db: Session, storage, monkeypatch
):
    manager, tmp_path = storage
    device = add_device_row(db, device_id="dev-rollback")
    make_capture(db, device.id, image_path="images/rb.jpg")
    image = write_image(tmp_path, "images/rb.jpg")

    def boom():
        raise RuntimeError("commit failed")

    monkeypatch.setattr(db, "commit", boom)

    response = client.delete(f"/v1/devices/{device.id}?force=true")

    assert response.status_code == 500
    assert db.query(Device).filter_by(id=device.id).first() is not None
    assert db.query(Capture).filter_by(device_id=device.id).count() == 1
    assert image.exists()
