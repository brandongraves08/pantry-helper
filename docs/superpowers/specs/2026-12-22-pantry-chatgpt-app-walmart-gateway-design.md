# Pantry Helper ChatGPT App + Walmart Agent Gateway hand-off — design

**Status:** approved approach (Brandon, 2026-12-22: "do your rec"). Supersedes the Walmart-lookup half of `2026-12-13-chatgpt-walmart-integration-design.md`. Nothing here authorizes deployment or credentials by itself; Pantry Helper is live on CT202 and a deploy needs Brandon's go.

## Intent

Let the household use Pantry Helper's read-only data from ChatGPT through an MCP app built with the OpenAI Apps SDK, and give the shopping list a real path into Walmart shopping through Walmart's own agent surface (Agent Gateway / Agent Profiles) instead of scraping the site.

## Decisions

- **ChatGPT is a client, not a backend.** OpenAI is never an inference backend for Pantry Helper's own AI, and no Pantry Helper workflow may depend on it.
- **The ChatGPT integration follows the `chatgpt-apps` skill.** Archetype `tool-only`: MCP server, no widget UI in v1. If a UI is wanted later it becomes `vanilla-widget` or `react-widget` and gets its own design pass.
- **Walmart shopping is agent-to-agent, and it is not built inside `pantry-api`.** Walmart Agent Gateway is an MCP server for approved agents that routes shopping through Walmart's assistant Sparky. Pantry Helper's job is to produce the list and hand it off; the shopping agent (Hermes or another approved agent) holds the Gateway connection and the Agent Profile.
- **No cart, checkout, or order automation from Pantry Helper.** No browser automation of walmart.com checkout, no credential handling for Brandon's Walmart account.
- **Settings for both integrations live inside the Pantry Helper app**, masked-status only.

## What Walmart Agent Gateway actually is (researched 2026-12-22)

- Announced 2026-10-21. An MCP server for approved agents: the agent talks to Sparky, Walmart's assistant, which does the shopping on Walmart's side. The agent does not get raw catalog or checkout access.
- **Agent Profiles** give each agent an identity inside the customer's Walmart account: per-purchase approval or a spend cap ($50/$100/$200), separate purchase history, delete-anytime kill switch. First consumer use was Meta Muse on 2026-11-24.
- Guardrails (spend limits, category restrictions, purchase frequency) are enforced on Walmart's server, not in an agent prompt.
- Checkout uses a short-lived Scoped Access Token bound to merchant, cart, amount and session, plus a signed Agent Mandate. Out-of-policy orders trigger a Human Consent Gate rather than a hard rejection.
- **Access is an invite-only beta for companies and developers.** Request form: `https://corporate.walmart.com/agent-gateway-request`. No public endpoint or tool list is published.
- Browser agents that click through walmart.com hit a Human Consent Gate at every checkout; only Gateway agents check out on their own within limits.
- The Marketplace/Developer Docs MCP at `developer.walmart.com/mcp` (2026-10-14) is seller API documentation, not shopping. Do not confuse the two.

Sources are recorded in `docs/SOURCES.md`.

## Approaches considered

1. **Gateway-first, agent-side (chosen).** Pantry Helper stays a read-only data app; the approved shopping agent connects to the Gateway; the pantry provides the list. Honest about the beta gate, inside Walmart's terms, no anti-bot war.
2. **Browser cart-fill interim.** Agent fills the signed-in cart and stops before payment. Terms-compliant only with human checkout, and it repeats the August anti-bot failure. Rejected as the primary path; it remains a manual fallback Brandon can do himself with a search link.
3. **Affiliate-API lookup only.** Product data, no shopping. Kept as an optional fallback when credentials exist, but it does not deliver what Brandon asked for.

## Design

### 1. Pantry Helper ChatGPT app (MCP server)

- New package `backend/app/mcp/` served in-process by `pantry-api` at `/mcp` (Streamable HTTP via the Python `mcp` SDK).
- Archetype `tool-only`. Because this is a read-only knowledge source, the tool surface starts with the **standard `search` and `fetch`** shapes (one `content` item, JSON-encoded text) and adds pantry tools that complement them:
  - `search(query)` → `{results: [{id, title, url}]}` across inventory, shopping list, meal plans, gear.
  - `fetch(id)` → `{id, title, text, url, metadata}` for one record.
  - `get_shopping_list()` → current list rows.
  - `get_low_stock(min_confidence)` → below-par items.
  - `get_meal_plans()` → plans and recipes.
  - `get_health()` → DB reachability, item counts, no secrets.
- Every tool is `readOnlyHint: true`, `openWorldHint: false`, `destructiveHint: false`. No tool writes, deletes, triggers Celery, or touches admin/device-token/settings-write paths.
- Handlers open a `SessionLocal()` per call and reuse existing service functions where they exist.
- Canonical `url` values come from a `PANTRY_PUBLIC_BASE_URL` setting (default `http://pantry-helper.thelab.lan:3000`) so citations resolve to real app pages.

### 2. Auth and exposure

- MCP clients do not send the existing `X-API-Token`. v1 validates `Authorization: Bearer <PANTRY_MCP_TOKEN>` in constant time (`hmac.compare_digest`).
- Unset token = `/mcp` disabled (404) and every other route unaffected.
- ChatGPT runs in the cloud and needs public HTTPS. Two-stage:
  - **LAN/dev stage:** localhost/LAN testing with MCP Inspector; no tunnel needed.
  - **ChatGPT stage:** a Cloudflare Tunnel with ingress restricted to `/mcp*` (reuse the `pantry-voice` pattern or a dedicated `pantry-mcp` tunnel). **This is an explicit security decision for Brandon.**
- Open item: if ChatGPT Developer Mode cannot send a static bearer header, move to OAuth 2.1 (a small authorization server) or a tunnel-level access policy plus OAuth follow-up. The code must work without public exposure either way.

### 3. Walmart hand-off

- **Now (no Gateway access):** the shopping list UI keeps a per-row "Search on Walmart" deep link (`https://www.walmart.com/search?q=<item>`), and an optional Affiliate-API lookup if Brandon supplies consumer ID, key and publisher ID.
- **Gateway track (access pending):** document and support the hand-off, not the shopping. The shopping agent is the MCP client of the Gateway; it reads the list from Pantry Helper (`get_shopping_list`) and sends the basket to the Gateway. Agent Profile approval and spend limits stay on Walmart's side. Pantry Helper never sees card data, never stores Walmart credentials, and never places an order.
- **Beta request:** already submitted 2026-11-07 (Brandon Graves / Gravey Studios, brandongraves08@gmail.com) at `corporate.walmart.com/agent-gateway-request`; Walmart's page confirmed "Thank you for submitting the form." No acceptance email as of 2026-12-22; access stays invitation-only. No Gateway code is written against an unpublished endpoint; the design only fixes the interface boundary (MCP client, list in, order out).

### 4. Settings

- New read-only status route `GET /v1/settings/integrations` returning booleans only:
  `{"mcp": {"configured": bool, "endpoint": "/mcp"}, "walmart": {"gateway_request": "pending|approved|none", "affiliate_configured": bool}}`.
- A React Settings page shows masked status and where each secret is set (server env). It never displays or accepts secret values.

## Safety and boundaries

- MCP tools are read-only and cannot bypass the existing Bearer protection on write routes.
- The MCP surface never exposes inventory writes, deletion, vision ingest, admin, device tokens, or settings writes.
- No OpenAI inference is added to Pantry Helper.
- No Walmart credentials or card data are stored by Pantry Helper; no checkout automation.
- Public `/mcp` is authenticated, path-restricted at the edge, and reversible by deleting the tunnel ingress.

## Acceptance criteria

1. `search` and `fetch` exist with the standard shapes, and all tools are annotated read-only; no write/delete/admin tool is visible in the MCP descriptor.
2. Unauthenticated or wrong-token MCP requests get 401; with `PANTRY_MCP_TOKEN` unset `/mcp` is 404/disabled while `/v1/*` and `/health` keep working.
3. A request to any non-MCP path on the tunnel is 404 at the edge.
4. `get_shopping_list`, `get_low_stock`, `get_meal_plans` return live data matching the web UI.
5. The shopping list shows a working Walmart search link per row; with no Walmart credentials everything else still works.
6. `GET /v1/settings/integrations` returns booleans only; grep of responses and logs finds no token or credential value.
7. Backend tests pass in a clean Python 3.12 venv; web tests and build pass.

## Open items

- Approve public `/mcp` exposure (tunnel path/domain) and the auth method (bearer now vs OAuth).
- Gateway beta acceptance; until then the Walmart track is documentation plus deep links.
- Whether a widget UI is wanted later.
- Exact MCP tool schemas after reading current Apps SDK docs (`apps-sdk/build/mcp-server`, `apps-sdk/plan/tools`).
