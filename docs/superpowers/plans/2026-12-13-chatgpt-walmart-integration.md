# ChatGPT Integration + Walmart Product Lookup Implementation Plan

> **Superseded (2026-12-22):** see `2026-12-22-pantry-chatgpt-app-walmart-gateway.md`. Kept for history.


> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expose Pantry Helper's read-only data to ChatGPT through an authenticated MCP endpoint and add cached Walmart Affiliate-API product lookup to the shopping list, with in-app settings for both.

**Architecture:** An in-process MCP app (`/mcp`) served by `pantry-api`, backed by read-only service functions over the existing SQLAlchemy session; bearer-token auth via a new `PANTRY_MCP_TOKEN`. A `walmart` service signs Affiliate requests with RSA-SHA256, a `/v1/shopping/walmart-lookup` route returns and caches normalized products in a new table, and a React settings section shows masked status only.

**Tech Stack:** FastAPI, SQLAlchemy, Pydantic v2, the Python `mcp` SDK (Streamable HTTP), `cryptography` for RSA signing, `requests` (already installed), React/Vite, pytest with the existing in-memory SQLite fixtures.

**Spec:** [`docs/superpowers/specs/2026-12-13-chatgpt-walmart-integration-design.md`](../specs/2026-12-13-chatgpt-walmart-integration-design.md)

## Global Constraints

- MCP tools are read-only: no tool may write, delete, or trigger Celery jobs, and none may expose admin, device-token, vision-ingest, or settings-write paths.
- No OpenAI inference is added to Pantry Helper; the existing vision-provider options are unchanged.
- Walmart integration does no cart, checkout, or order automation: lookup and link only.
- Never log or return the MCP token, Walmart consumer ID, private key, or publisher ID.
- The MCP endpoint is disabled when `PANTRY_MCP_TOKEN` is unset, and its absence must not affect any other route.
- Public exposure of `/mcp` requires Brandon's explicit approval before the tunnel is configured; the code and tests must work over LAN/localhost without it.
- Backend tests run with the project's Python 3.12 venv (`cd backend && .venv312/bin/pytest -q`; this checkout's `venv` currently fails to import pydantic and must be repaired or replaced before running).
- Frontend checks: `cd web && npm test -- --reporter=dot && npm run build`.

## Review Focus

- A tool call with a missing or wrong bearer token: 401, never a data leak.
- A request for `/mcp` when the token is unset: 404/disabled, while `/v1/*` and `/health` keep working.
- A Walmart request with no credentials or no network: the route returns a clear unavailable/dated-cache state, never a 500, and the shopping list still renders.
- Walmart credentials leaking into logs: after a lookup, grep the API logs for the consumer ID and key material and find nothing.
- A ChatGPT connector pointed at the tunnel root rather than `/mcp`: everything except `/mcp*` is 404 at the edge.

---

### Task 1: MCP dependency, settings, and bearer auth

**Files:**
- Modify: `backend/requirements.txt`
- Modify: `backend/app/config.py`
- Create: `backend/app/mcp/__init__.py`, `backend/app/mcp/auth.py`
- Test: `backend/tests/test_mcp_auth.py`

**Interfaces:**
- Produces: `require_mcp_token(authorization: str | None) -> None` in `app/mcp/auth.py`, raising `HTTPException(401)` on failure; `settings.PANTRY_MCP_TOKEN: Optional[str]`.

- [ ] **Step 1: Write the failing test**

```python
import hmac
from fastapi import HTTPException
import pytest
from app.mcp import auth

def test_rejects_missing_token(monkeypatch):
    monkeypatch.setattr(auth.settings, "PANTRY_MCP_TOKEN", "secret-token")
    with pytest.raises(HTTPException) as exc:
        auth.require_mcp_token(None)
    assert exc.value.status_code == 401

def test_rejects_wrong_token(monkeypatch):
    monkeypatch.setattr(auth.settings, "PANTRY_MCP_TOKEN", "secret-token")
    with pytest.raises(HTTPException) as exc:
        auth.require_mcp_token("Bearer nope")
    assert exc.value.status_code == 401

def test_accepts_correct_token(monkeypatch):
    monkeypatch.setattr(auth.settings, "PANTRY_MCP_TOKEN", "secret-token")
    auth.require_mcp_token("Bearer secret-token")  # no exception

def test_disabled_when_unset(monkeypatch):
    monkeypatch.setattr(auth.settings, "PANTRY_MCP_TOKEN", None)
    with pytest.raises(HTTPException) as exc:
        auth.require_mcp_token("Bearer anything")
    assert exc.value.status_code == 404
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && .venv312/bin/pytest tests/test_mcp_auth.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.mcp'`

- [ ] **Step 3: Implement**

Add `mcp>=1.2` and `cryptography>=42` to `requirements.txt`. In `app/config.py` add `PANTRY_MCP_TOKEN: Optional[str] = os.getenv("PANTRY_MCP_TOKEN")`. In `app/mcp/auth.py`:

```python
import hmac
from fastapi import HTTPException
from app.config import settings

def require_mcp_token(authorization: str | None) -> None:
    """Validate 'Authorization: Bearer <PANTRY_MCP_TOKEN>' for the MCP endpoint."""
    expected = settings.PANTRY_MCP_TOKEN
    if not expected:
        raise HTTPException(status_code=404, detail="MCP endpoint disabled")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    if not hmac.compare_digest(authorization.removeprefix("Bearer "), expected):
        raise HTTPException(status_code=401, detail="Invalid token")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && .venv312/bin/pytest tests/test_mcp_auth.py -q`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/requirements.txt backend/app/config.py backend/app/mcp tests/test_mcp_auth.py
git commit -m "feat(mcp): add MCP token setting and bearer auth"
```

### Task 2: Read-only data functions and MCP tools

**Files:**
- Create: `backend/app/services/readonly.py`
- Create: `backend/app/mcp/server.py`
- Modify: `backend/app/main.py` (mount the MCP app at `/mcp` with the auth dependency)
- Test: `backend/tests/test_mcp_tools.py`

**Interfaces:**
- Consumes: `require_mcp_token` from Task 1.
- Produces: `search_inventory(db, query: str, limit: int = 20) -> list[dict]`, `low_stock(db, min_confidence: float = 0.5) -> list[dict]`, `list_shopping(db) -> list[dict]`, `list_meal_plans(db) -> list[dict]`; MCP tool names `search_inventory`, `get_shopping_list`, `get_low_stock`, `get_meal_plans`, `get_health`.

- [ ] **Step 1: Write the failing test**

```python
def test_tools_are_readonly_and_registered():
    from app.mcp.server import TOOL_NAMES
    assert TOOL_NAMES == {"search_inventory", "get_shopping_list", "get_low_stock", "get_meal_plans", "get_health"}

def test_search_inventory_returns_matches(db):
    from app.services.readonly import search_inventory
    from app.db.models import InventoryItem
    db.add(InventoryItem(canonical_name="Black Beans")); db.commit()
    rows = search_inventory(db, "bean")
    assert any(r["name"] == "Black Beans" for r in rows)

def test_mcp_requires_token(client):
    resp = client.post("/mcp", json={})
    assert resp.status_code in (401, 404)  # 404 when no token configured in test env
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && .venv312/bin/pytest tests/test_mcp_tools.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.mcp.server'`

- [ ] **Step 3: Implement**

`app/services/readonly.py` queries `InventoryItem`/`InventoryState`/`ShoppingListItemModel`/meal-plan models and returns plain dicts (reuse `get_unresolved_items` for the shopping tool; `get_health` reports DB reachability and item counts, read-only). `app/mcp/server.py` builds a `FastMCP("pantry-helper")` (or SDK equivalent for this pinned version), registers the five tools with small Pydantic input models, opens a `SessionLocal()` per call, and exports `TOOL_NAMES` from the registrations. In `app/main.py`, mount the Streamable-HTTP app: `app.mount("/mcp", mcp_app)` with a dependency that calls `require_mcp_token(request.headers.get("authorization"))`, and do not mount anything else new.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && .venv312/bin/pytest tests/test_mcp_tools.py tests/test_mcp_auth.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/readonly.py backend/app/mcp/server.py backend/app/main.py backend/tests/test_mcp_tools.py
git commit -m "feat(mcp): expose read-only pantry tools"
```

### Task 3: Walmart signing client with mocked transport

**Files:**
- Modify: `backend/app/config.py` (Walmart settings)
- Create: `backend/app/services/walmart.py`
- Test: `backend/tests/test_walmart.py`

**Interfaces:**
- Produces: `WalmartClient(consumer_id, private_key_pem, key_version="1", publisher_id=None)` with `sign_headers(timestamp_ms: int) -> dict` and `search(query: str, limit: int = 10) -> list[dict]` returning `{"name", "price", "availability", "image_url", "product_url", "item_id"}`; `configured() -> bool`.

- [ ] **Step 1: Write the failing test**

```python
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization

def _key():
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()

def test_sign_headers_present():
    from app.services.walmart import WalmartClient
    c = WalmartClient(consumer_id="cid", private_key_pem=_key())
    h = c.sign_headers(timestamp_ms=1700000000000)
    assert h["WM_CONSUMER.ID"] == "cid"
    assert h["WM_CONSUMER.INTIMESTAMP"] == "1700000000000"
    assert h["WM_SEC.KEY_VERSION"] == "1"
    assert len(h["WM_SEC.AUTH_SIGNATURE"]) > 100  # base64 RSA signature

def test_search_parses_response(monkeypatch):
    from app.services import walmart
    class Resp: status_code = 200
    def fake_get(url, headers, params, timeout): return Resp()
    monkeypatch.setattr(walmart.requests, "get", fake_get)
    monkeypatch.setattr(walmart, "_json", lambda r: {"items": [{"name": "Whole Milk", "salePrice": 3.48, "availableOnline": True, "thumbnailImage": "https://x", "productUrl": "https://w", "itemId": 1}]})
    rows = walmart.WalmartClient("cid", _key()).search("milk")
    assert rows[0]["name"] == "Whole Milk" and rows[0]["price"] == 3.48
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && .venv312/bin/pytest tests/test_walmart.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.services.walmart'`

- [ ] **Step 3: Implement**

Add to `config.py`: `WALMART_CONSUMER_ID`, `WALMART_PRIVATE_KEY_PATH`, `WALMART_KEY_VERSION` (default `"1"`), `WALMART_PUBLISHER_ID`. In `walmart.py`, load the PEM key, build the canonical sign string `consumer_id + "\n" + timestamp + "\n" + key_version + "\n"`, sign with RSA-SHA256, base64-encode, and call the Affiliate search endpoint with `requests.get(..., timeout=10)`. Normalize fields and never log headers or the key.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && .venv312/bin/pytest tests/test_walmart.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/walmart.py backend/app/config.py backend/tests/test_walmart.py
git commit -m "feat(walmart): add signed affiliate lookup client"
```

### Task 4: Lookup route, cache table, and offline fallback

**Files:**
- Modify: `backend/app/db/models.py` (new `WalmartProductCache` table)
- Modify: `backend/app/models/schemas.py` (`WalmartProductOut`, `WalmartLookupResponse`)
- Modify: `backend/app/api/routes/shopping.py`
- Test: `backend/tests/test_walmart_route.py`

**Interfaces:**
- Consumes: `WalmartClient.configured()` / `search()` from Task 3.
- Produces: `GET /v1/shopping/walmart-lookup?q=...` returning `{"query", "source": "live"|"cache"|"unavailable", "fetched_at", "items": [...]}`.

- [ ] **Step 1: Write the failing test**

```python
def test_lookup_unavailable_without_credentials(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "WALMART_CONSUMER_ID", None)
    r = client.get("/v1/shopping/walmart-lookup", params={"q": "milk"})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "unavailable"
    assert body["items"] == []

def test_lookup_serves_dated_cache(client, db):
    from app.db.models import WalmartProductCache
    db.add(WalmartProductCache(query="milk", name="Whole Milk", price=3.48, payload_json="[]")); db.commit()
    r = client.get("/v1/shopping/walmart-lookup", params={"q": "milk"})
    assert r.json()["source"] == "cache"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && .venv312/bin/pytest tests/test_walmart_route.py -q`
Expected: FAIL with 404 (route not defined)

- [ ] **Step 3: Implement**

Add the `WalmartProductCache` model (`id, query, item_id, name, price, availability, image_url, product_url, payload_json, fetched_at`) and create the matching Alembic migration. The route: if not `configured()` or the live call raises, return the latest cache rows for that query with `source="cache"` (or `"unavailable"` with empty items and a `walmart_search_url`); on success, upsert cache rows and return `source="live"`. Never return the credential values.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && .venv312/bin/pytest tests/test_walmart_route.py tests/test_walmart.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/db/models.py backend/app/models/schemas.py backend/app/api/routes/shopping.py backend/alembic/versions backend/tests/test_walmart_route.py
git commit -m "feat(walmart): add cached lookup route with offline fallback"
```

### Task 5: Shopping list UI (cached results, dated, deep link)

**Files:**
- Modify: `web/src/api/client.js`
- Modify: the shopping list page component (`web/src/pages/` shopping/list view)
- Test: `web/src/test/ShoppingList.test.jsx`

- [ ] **Step 1: Write the failing test**

```jsx
it('shows the cached price with its fetch date and a walmart link', async () => {
  mockLookup({ source: 'cache', fetched_at: '2026-12-13T18:00:00Z', items: [{ name: 'Whole Milk', price: 3.48, product_url: 'https://walmart.com/x' }] });
  render(<ShoppingList />);
  expect(await screen.findByText(/Whole Milk/)).toBeInTheDocument();
  expect(screen.getByText(/cached 2026-12-13/i)).toBeInTheDocument();
  expect(screen.getByRole('link', { name: /Walmart/i })).toHaveAttribute('href', expect.stringContaining('walmart.com'));
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd web && npm test -- ShoppingList --reporter=dot`
Expected: FAIL (no lookup wiring)

- [ ] **Step 3: Implement**

Add `walmartLookup(q)` to the API client. On each shopping row, show a "Find at Walmart" action that fetches the lookup and renders the top result with price, availability, image, the fetch date when `source==="cache"`, and a link. When `source==="unavailable"`, show a plain "Search on Walmart" link instead.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd web && npm test -- ShoppingList --reporter=dot && npm run build`
Expected: PASS and a successful build

- [ ] **Step 5: Commit**

```bash
git add web/src/api/client.js web/src/pages web/src/test/ShoppingList.test.jsx
git commit -m "feat(web): show cached walmart results on the shopping list"
```

### Task 6: In-app settings for integrations (masked status only)

**Files:**
- Create: `backend/app/api/routes/settings.py` (read-only status route)
- Create: `web/src/pages/Settings.jsx`
- Modify: `web/src/App.jsx` (nav), `web/src/api/client.js`
- Test: `backend/tests/test_settings_route.py`, `web/src/test/Settings.test.jsx`

- [ ] **Step 1: Write the failing test**

```python
def test_settings_status_masks_secrets(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "PANTRY_MCP_TOKEN", "super-secret")
    monkeypatch.setattr(settings, "WALMART_CONSUMER_ID", "cid-123")
    body = client.get("/v1/settings/integrations").json()
    assert body == {"mcp": {"configured": True}, "walmart": {"configured": True, "publisher_configured": False}}
    assert "super-secret" not in str(body) and "cid-123" not in str(body)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && .venv312/bin/pytest tests/test_settings_route.py -q`
Expected: FAIL with 404

- [ ] **Step 3: Implement**

`GET /v1/settings/integrations` returns booleans only (never values). `Settings.jsx` renders two cards (ChatGPT/MCP: configured or not, endpoint path, and a short connection hint; Walmart: configured or not) plus a masked entry row (dots) for each secret that is read-only and explains that secrets are set in the server environment.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && .venv312/bin/pytest tests/test_settings_route.py -q && cd ../web && npm test -- Settings --reporter=dot`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/routes/settings.py backend/app/main.py backend/tests/test_settings_route.py web/src/pages/Settings.jsx web/src/App.jsx web/src/api/client.js web/src/test/Settings.test.jsx
git commit -m "feat(settings): show masked integration status"
```

## Deployment (needs Brandon's go)

- Set `PANTRY_MCP_TOKEN`, `WALMART_CONSUMER_ID`, `WALMART_PRIVATE_KEY_PATH`, `WALMART_KEY_VERSION`, `WALMART_PUBLISHER_ID` in the CT202 `.env` (never committed).
- Run the Alembic migration (`alembic stamp`/`upgrade` per the known deploy gotcha), rebuild `pantry-api`/`pantry-web`, verify the running container has the code.
- Configure the tunnel for `/mcp*` only after Brandon approves public exposure, then add the connector in ChatGPT Developer Mode.
