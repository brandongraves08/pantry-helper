# ChatGPT Integration + Walmart Product Lookup — design

> **Superseded (2026-12-22):** the Walmart half is replaced by `2026-12-22-pantry-chatgpt-app-walmart-gateway-design.md` (Walmart Agent Gateway hand-off) and the ChatGPT half by the Apps SDK `tool-only` app in the same document. Kept for history.


**Status:** proposed design for Brandon's approval (2026-12-13). Nothing here authorizes implementation, credentials, or deployment by itself. Pantry Helper is a live app on CT202, so a deploy needs Brandon's go.

## Intent

Let the household use Pantry Helper's read-only data from ChatGPT (inventory, shopping list, meal plans, low-stock, health) through an MCP connector, and give the shopping list real Walmart product results (name, price, availability, image, link) via Walmart's Affiliate API, cached locally and clearly dated.

## Decisions already made (Brandon, 2026-12-13)

- ChatGPT is a **client** of Pantry Helper via MCP. OpenAI is never an inference backend for Pantry Helper's own AI, and no Pantry Helper workflow may depend on it.
- Walmart integration is **Affiliate-API product lookup** for pantry shopping. **No cart, checkout, or order automation.**
- Settings for both live **inside the Pantry Helper app** (not a separate admin tool).

## Proposed design

### 1. MCP server

- New module `backend/app/mcp/server.py` exposing tools over MCP Streamable HTTP at `/mcp`, run in-process by `pantry-api` (the `mcp` Python SDK mounts a Starlette/FastAPI app).
- **Read-only tools only** in the first version: `search_inventory`, `get_shopping_list`, `get_low_stock`, `get_meal_plans`, `get_health`. No tool may write, delete, or trigger Celery jobs.
- **Auth:** MCP clients do not send our existing `X-API-Token` header, so the endpoint uses `Authorization: Bearer <PANTRY_MCP_TOKEN>` validated in constant time. OAuth 2.0 is the ChatGPT-native path but needs a registered authorization server; it is a follow-up, not first-version.
- **Exposure:** ChatGPT runs in the cloud and must reach the endpoint over public HTTPS. Default first version reuses the existing Cloudflare Tunnel pattern with ingress restricted to `/mcp*`, or a dedicated `pantry-mcp` tunnel. **This is an explicit security decision Brandon must approve**; the tunnel token and MCP token stay in local secret config.

### 2. Walmart lookup

- New module `backend/app/services/walmart.py` signs requests with RSA-SHA256 (headers `WM_CONSUMER.ID`, `WM_CONSUMER.INTIMESTAMP`, `WM_SEC.KEY_VERSION`, `WM_SEC.AUTH_SIGNATURE`), using the consumer ID, private key path, and optional publisher ID from settings.
- New route `GET /v1/shopping/walmart-lookup?q=<item name>` returns normalized results and persists them in a cache table with a fetch timestamp.
- The shopping list UI shows cached results with their fetch date, labeled possibly stale, plus a "search on Walmart" deep link. When credentials or WAN are missing it shows the dated cache or a clear unavailable state and everything else keeps working.
- **Credentials and publisher ID are never logged or shown in the UI.**

### 3. Settings

- A `Settings` page (or section) with masked display only: the MCP token status, the tunnel/exposure status, and Walmart credential status (configured / not).
- Stored via the existing settings/env mechanism (`app/config.py` reads env; secrets are set on the server in `.env`). The UI shows status, not the secret values.

## Safety and boundaries

- MCP tools are read-only and cannot bypass the existing write-token protection on Pantry Helper's write routes.
- The MCP endpoint never exposes inventory writes, deletion, vision ingestion, admin, or device-token management.
- The Walmart integration may not add items to a cart or place orders; it only looks up and links.
- No OpenAI inference is added to Pantry Helper; the existing vision-provider options are unchanged.
- Exposing `/mcp` publicly is a deliberate, reversible ingestion: it must be authenticated, restricted by path at the edge, and removable by deleting the tunnel ingress.

## Acceptance criteria

1. With the MCP connector configured, ChatGPT lists exactly the five read-only tools and can answer "what's on my shopping list" / "what's low in the pantry" from live data; no write/delete/admin tool is visible.
2. An unauthenticated or wrong-token MCP request is rejected with 401; a request to any non-MCP path on the tunnel is 404 at the edge.
3. With `PANTRY_MCP_TOKEN` removed, the `/mcp` endpoint is disabled and the rest of the API is unaffected.
4. With Walmart credentials configured and internet available, `walmart-lookup?q=milk` returns name, price, availability, image, and URL, and the result is cached with a fetch time.
5. With credentials absent or WAN disconnected, the lookup returns the dated cache (or a clear unavailable state) plus a Walmart search link, and the shopping list, inventory, and meal planning keep working.
6. Walmart credentials and the MCP token never appear in logs or UI responses (grep the logs after a lookup).
7. The Settings section shows configured/not-configured status for each integration without revealing secret values.

## Open items

- Approve exposing `/mcp` publicly (tunnel path/domain) and the auth method (bearer now, OAuth later).
- Walmart.io developer account, app registration, key pair, and publisher ID.
- Exact MCP tool schemas and the ChatGPT connection steps (Developer Mode connector vs Apps SDK app).
- Whether Walmart results should auto-attach to shopping rows or only be shown on demand.
