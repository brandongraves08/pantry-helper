# Pantry Helper ChatGPT App + Walmart Gateway hand-off — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Expose Pantry Helper's read-only data to ChatGPT as a `tool-only` Apps SDK MCP app at `/mcp`, add masked integration status in Settings, and give the shopping list a Walmart path (search deep link now, Agent Gateway hand-off when beta access exists).

**Architecture:** `backend/app/mcp/` is an in-process FastMCP server mounted by `pantry-api`. Standard `search`/`fetch` tools plus four pantry read-only tools, all annotated `readOnlyHint`. Bearer auth via `PANTRY_MCP_TOKEN`, constant-time compare. Walmart shopping happens in the agent that holds the Gateway connection; Pantry Helper only produces the list and links.

**Tech Stack:** FastAPI, SQLAlchemy 2, Pydantic v2, Python `mcp` SDK (Streamable HTTP), pytest, React/Vite.

**Spec:** [`docs/superpowers/specs/2026-12-22-pantry-chatgpt-app-walmart-gateway-design.md`](../specs/2026-12-22-pantry-chatgpt-app-walmart-gateway-design.md)

## Global Constraints

- MCP tools are read-only: no writes, deletes, Celery triggers, admin, device-token, vision-ingest, or settings-write paths.
- No OpenAI inference in Pantry Helper; vision providers unchanged.
- No Walmart credentials, card data, cart, checkout, or order automation in Pantry Helper.
- Never log or return the MCP token or any Walmart secret.
- `/mcp` is disabled (404) when `PANTRY_MCP_TOKEN` is unset; other routes unaffected.
- Public `/mcp` exposure needs Brandon's explicit approval before any tunnel change; code and tests must pass on LAN/localhost.
- Tool descriptions start with "Use this when..." and carry accurate annotations.
- Backend tests run in a clean Python 3.12 venv (Task 0) **with the inherited `PYTHONPATH` unset**: `env -u PYTHONPATH .venv312/bin/pytest -q`. This host exports a Hermes python3.14 site-packages path that shadows the venv's own pydantic_core and makes every test fail with `ImportError: cannot import name 'ArgsKwargs'`; web checks: `cd web && npm test -- --reporter=dot && npm run build`.

## Review Focus

- Wrong/missing bearer token → 401, never a data leak.
- `/mcp` with no token configured → 404/disabled; `/v1/*` and `/health` still work.
- `search`/`fetch` payloads match the standard shapes exactly (one `content` item, JSON text).
- A tool cannot reach a write path, even by argument injection.
- Settings route returns booleans only.

---

### Task 0: Repair the backend test environment

**Files:** none in git (venv is ignored).

- [ ] **Step 1:** `cd backend && python3.12 -m venv .venv312 && .venv312/bin/pip install -r requirements.txt`
- [ ] **Step 2:** Verify: `.venv312/bin/python -c "import fastapi, pydantic, sqlalchemy; print('ok')"` and `.venv312/bin/pytest --version`. The existing `backend/venv` fails to import pydantic (points at a Hermes install path); do not use it.
- [ ] **Step 3:** Run the existing suite `.venv312/bin/pytest -q` and record the baseline count.

### Task 1: MCP dependency, settings, bearer auth

**Files:**
- Modify: `backend/requirements.txt`, `backend/app/config.py`
- Create: `backend/app/mcp/__init__.py`, `backend/app/mcp/auth.py`
- Test: `backend/tests/test_mcp_auth.py`

**Interfaces:**
- Produces: `require_mcp_token(authorization: str | None) -> None` raising `HTTPException(401)` or `404`; `settings.PANTRY_MCP_TOKEN: Optional[str]`.

- [ ] **Step 1: Failing test**

```python
import pytest
from fastapi import HTTPException
from app.mcp import auth

@pytest.mark.parametrize("header,code", [(None, 401), ("Bearer nope", 401)])
def test_rejects_bad_tokens(monkeypatch, header, code):
    monkeypatch.setattr(auth.settings, "PANTRY_MCP_TOKEN", "secret-token")
    with pytest.raises(HTTPException) as exc:
        auth.require_mcp_token(header)
    assert exc.value.status_code == code

def test_accepts_correct_token(monkeypatch):
    monkeypatch.setattr(auth.settings, "PANTRY_MCP_TOKEN", "secret-token")
    auth.require_mcp_token("Bearer secret-token")

def test_disabled_when_unset(monkeypatch):
    monkeypatch.setattr(auth.settings, "PANTRY_MCP_TOKEN", None)
    with pytest.raises(HTTPException) as exc:
        auth.require_mcp_token("Bearer anything")
    assert exc.value.status_code == 404
```

- [ ] **Step 2:** Run and confirm `ModuleNotFoundError: No module named 'app.mcp'`.
- [ ] **Step 3:** Add `mcp>=1.2` to `requirements.txt`. Add `PANTRY_MCP_TOKEN`, `PANTRY_PUBLIC_BASE_URL` (default `http://pantry-helper.thelab.lan:3000`) to `config.py`. Implement `auth.py` with `hmac.compare_digest` and `authorization.removeprefix("Bearer ")`.
- [ ] **Step 4:** Run the test; expect all pass.
- [ ] **Step 5:** Commit: `git add backend/requirements.txt backend/app/config.py backend/app/mcp backend/tests/test_mcp_auth.py && git commit -m "feat(mcp): add MCP token setting and bearer auth"`

### Task 2: Read-only data functions and MCP tools

**Files:**
- Create: `backend/app/services/readonly.py`, `backend/app/mcp/server.py`
- Test: `backend/tests/test_mcp_tools.py`

**Interfaces:**
- Consumes: `require_mcp_token` from Task 1.
- Produces: `search(db, query, limit=20) -> dict` (`{"results": [{"id", "title", "url"}]}`), `fetch(db, item_id) -> dict` (`{"id", "title", "text", "url", "metadata"}`), `shopping_list(db)`, `low_stock(db, min_confidence=0.5)`, `meal_plans(db)`, `health(db)`; tool names `{"search", "fetch", "get_shopping_list", "get_low_stock", "get_meal_plans", "get_health"}`.

- [ ] **Step 1: Failing test**

```python
def test_tool_surface_is_readonly():
    from app.mcp.server import TOOL_NAMES, TOOL_ANNOTATIONS
    assert TOOL_NAMES == {"search", "fetch", "get_shopping_list", "get_low_stock", "get_meal_plans", "get_health"}
    assert all(a["readOnlyHint"] and not a["destructiveHint"] for a in TOOL_ANNOTATIONS.values())

def test_search_returns_standard_shape(db):
    from app.services.readonly import search
    from app.db.models import InventoryItem
    db.add(InventoryItem(canonical_name="Black Beans")); db.commit()
    body = search(db, "bean")
    assert set(body) == {"results"}
    assert all(set(r) == {"id", "title", "url"} for r in body["results"])
    assert any(r["title"] == "Black Beans" for r in body["results"])

def test_fetch_returns_standard_shape(db):
    from app.services.readonly import search, fetch
    from app.db.models import InventoryItem
    item = InventoryItem(canonical_name="Rice"); db.add(item); db.commit()
    hit = search(db, "rice")["results"][0]
    body = fetch(db, hit["id"])
    assert {"id", "title", "text", "url"} <= set(body)
```

- [ ] **Step 2:** Run; expect import failure.
- [ ] **Step 3:** Implement `readonly.py` against the existing models (`InventoryItem`, `InventoryState`, shopping/meal-plan models; reuse `services/shopping.py` helpers). `id` is a stable prefixed string (`inventory:123`, `shopping:45`, `meal_plan:7`). `url` is `f"{settings.PANTRY_PUBLIC_BASE_URL}/<page>"`. Build `server.py` with `FastMCP("pantry-helper", streamable_http_path="/")`, register tools with small Pydantic input models, set descriptions beginning "Use this when...", and set annotations `{"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False, "idempotentHint": True}`. Export `TOOL_NAMES`/`TOOL_ANNOTATIONS` from the registrations.
- [ ] **Step 4:** Run tests; expect pass.
- [ ] **Step 5:** Commit.

### Task 3: Mount `/mcp` in the FastAPI app with auth

**Files:**
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_mcp_mount.py`

**Interfaces:**
- Consumes: the FastMCP instance from Task 2 and `require_mcp_token`.

- [ ] **Step 1: Failing test**

```python
def test_mcp_requires_token(client):
    assert client.post("/mcp", json={}).status_code in (401, 404)

def test_other_routes_unaffected(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "PANTRY_MCP_TOKEN", None)
    assert client.get("/health").status_code == 200

def test_mcp_disabled_without_token(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "PANTRY_MCP_TOKEN", None)
    assert client.post("/mcp", json={}).status_code == 404
```

- [ ] **Step 2:** Run; expect 404/405 from an unmounted path.
- [ ] **Step 3:** Implement: build the MCP ASGI app from `server.mcp.streamable_http_app()` (check the exact API of the installed version), wrap it in an ASGI auth middleware that calls `require_mcp_token(scope headers authorization)` and returns 401/404 JSON itself, and `app.mount("/mcp", wrapped_app)`. Pitfalls: (a) the FastMCP app's own path must be `/` or the mount yields `/mcp/mcp`; (b) the mounted app's lifespan is not run by the parent mount, so run `mcp.session_manager.run()` inside the FastAPI lifespan, guarded for tests; (c) do not add the MCP app to the write-token middleware.
- [ ] **Step 4:** Run `tests/test_mcp_mount.py tests/test_mcp_auth.py tests/test_mcp_tools.py`; expect pass.
- [ ] **Step 5:** Commit.

### Task 4: Integration status route and Settings page

**Files:**
- Create: `backend/app/api/routes/integrations.py`
- Modify: `backend/app/main.py`, `web/src/api/client.js`, `web/src/pages/Settings.jsx`
- Test: `backend/tests/test_integrations_route.py`, `web/src/test/Settings.test.jsx`

- [ ] **Step 1: Failing test**

```python
def test_integrations_status_masks_secrets(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "PANTRY_MCP_TOKEN", "super-secret")
    body = client.get("/v1/settings/integrations").json()
    assert body["mcp"]["configured"] is True and body["mcp"]["endpoint"] == "/mcp"
    assert "super-secret" not in str(body)
```

- [ ] **Step 2:** Run; expect 404.
- [ ] **Step 3:** Implement the read-only route returning booleans plus the wallet-gateway status enum; render two masked cards in `Settings.jsx` (MCP: configured or not, endpoint, short connection hint; Walmart: gateway request status, affiliate configured or not, where secrets live).
- [ ] **Step 4:** Run backend and web tests; `npm run build`.
- [ ] **Step 5:** Commit.

### Task 5: Walmart search deep link on the shopping list

**Files:**
- Modify: the shopping list page component, `web/src/api/client.js` if a helper is needed
- Test: `web/src/test/ShoppingList.test.jsx`

- [ ] **Step 1: Failing test**

```jsx
it('links each row to a walmart search', () => {
  render(<ShoppingList />);
  expect(screen.getAllByRole('link', { name: /Walmart/i })[0]).toHaveAttribute('href', expect.stringContaining('walmart.com/search?q='));
});
```

- [ ] **Step 2:** Run; expect fail.
- [ ] **Step 3:** Add the per-row link using `encodeURIComponent(item.item_name)`; no network call.
- [ ] **Step 4:** Run web tests and build.
- [ ] **Step 5:** Commit.

### Task 6: Walmart Gateway hand-off documentation

**Files:**
- Create: `docs/WALMART_AGENT_GATEWAY.md`
- Modify: `ROADMAP.md` (point the ChatGPT/Walmart item at the new design)

- [ ] **Step 1:** Document what the Gateway is (agent-to-agent with Sparky, Agent Profiles, spend limits, Human Consent Gate), the invite-only beta and the request URL, what Pantry Helper does and does not do (list out, order in), and the exact hand-off sequence an approved agent would follow.
- [ ] **Step 2:** Note that no code may be written against an unpublished endpoint; when access arrives, re-open the design.
- [ ] **Step 3:** Commit.

## Deployment (needs Brandon's go)

- Set `PANTRY_MCP_TOKEN` and `PANTRY_PUBLIC_BASE_URL` in the CT202 `.env` (never committed).
- Rebuild `pantry-api`/`pantry-web`, verify the running container has the new module (`docker exec pantry-api python -c "import app.mcp.server"`).
- Configure the tunnel for `/mcp*` only after Brandon approves public exposure, then add the app in ChatGPT Developer Mode.
