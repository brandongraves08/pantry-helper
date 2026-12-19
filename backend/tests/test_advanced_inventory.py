"""Tests for advanced inventory endpoints."""

from datetime import datetime, timezone, timedelta

from app.db.models import InventoryItem, InventoryState


def _make_item(db, item_id="item-1", name="Milk"):
    item = InventoryItem(id=item_id, canonical_name=name)
    db.add(item)
    db.commit()
    return item


def test_get_stale_items_handles_timezone_aware_last_seen_at(client, db):
    """Regression: /v1/inventory/stale must not 500 when last_seen_at is tz-aware."""
    item = _make_item(db, "stale-1", "Old Milk")
    db.add(
        InventoryState(
            item_id=item.id,
            last_seen_at=datetime.now(timezone.utc) - timedelta(days=45),
            count_estimate=1,
            confidence=0.9,
        )
    )
    db.commit()

    resp = client.get("/v1/inventory/stale?days=30")

    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["item_id"] == "stale-1"
    assert body[0]["canonical_name"] == "Old Milk"
    assert body[0]["days_since"] >= 44
    assert body[0]["count_estimate"] == 1


def test_get_stale_items_excludes_recent_and_handles_naive_last_seen_at(client, db):
    """Naive timestamps (legacy rows) should also be handled safely."""
    old = _make_item(db, "stale-old", "Old Bread")
    fresh = _make_item(db, "stale-fresh", "Fresh Bread")
    db.add(
        InventoryState(
            item_id=old.id,
            # Naive UTC to mirror legacy stored values.
            last_seen_at=datetime.utcnow() - timedelta(days=40),
            count_estimate=2,
            confidence=0.8,
        )
    )
    db.add(
        InventoryState(
            item_id=fresh.id,
            last_seen_at=datetime.now(timezone.utc) - timedelta(days=2),
            count_estimate=3,
            confidence=0.8,
        )
    )
    db.commit()

    resp = client.get("/v1/inventory/stale?days=30")

    assert resp.status_code == 200
    body = resp.json()
    ids = [row["item_id"] for row in body]
    assert ids == ["stale-old"]
    assert body[0]["days_since"] >= 39
