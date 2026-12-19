# Roadmap

Open items only. This is a snapshot grounded in repo planning notes and known gaps; re-validate against the issue tracker before starting work.

## From `docs/PHASE_5_ROADMAP.md` (remaining / follow-up)

The Phase 5 roadmap (`docs/PHASE_5_ROADMAP.md`) tracks household meal-planning work. Completed milestones are recorded there; remaining follow-up items to confirm/finish include:

- **Phase 5.6 — E2E verification & polish:** run full end-to-end verification (backend tests, frontend build, Docker build, real API smoke) and fix any rough edges found (loading states, mobile layout, error surfacing).
- **Future enhancements (post-Phase 5):** recipe import from URL, auto-suggest meals from on-hand inventory, nutrition totals per day/week, servings scaling, print/share shopping list, barcode-scan to add recipe ingredients.

## Known gaps / tech debt

- **Dependency upgrades / security advisories:** GitHub reports 58 advisories for the repository. Triage and upgrade dependencies (backend Python pins, web npm packages, base images/GitHub Actions) with regression testing.
- **Dashboard stat-card accuracy:** audit dashboard cards against real API aggregates (counts/low-stock/expiring/review-queue) and fix mismatches.
- **OpenAPI security declarations on write routes:** write routes are protected by shared-token middleware, but OpenAPI security schemes/declarations are not consistently declared; document and add proper security metadata.
- **Settings API URL persistence:** the web Settings flow should reliably persist/display the configured API URL/token behavior (and make the "source of truth" clear for build-time vs runtime config).
- **Household member editing:** household member create/list exists; add/edit UX and API support for updating member details/restrictions as needed.

## How to use this page

- Move items into issues/PRs when work starts; keep this page as a lightweight index.
- When an item ships, remove it from here and record the verification in the relevant PR/release notes.
