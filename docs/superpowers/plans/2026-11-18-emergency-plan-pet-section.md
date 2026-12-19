# Emergency Plan Pet Supplies Section Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a browser-local section to the Emergency Plan for tracking dog/cat food, treats, and medicines.

**Architecture:** Extend the existing `EmergencyPlan` React page with a self-contained pet-supply section and its own versioned localStorage key. Keep the section independent of pantry inventory, shopping, human food totals, and existing checklist progress.

**Tech Stack:** React, Tailwind CSS, localStorage, Vitest, React Testing Library.

**Spec:** `docs/superpowers/specs/2026-11-18-emergency-plan-pet-section-design.md`

## Global Constraints

- Use existing React/Tailwind patterns; add no dependency or backend.
- Persist only this section's data under a distinct versioned localStorage key.
- Track pet type (dog/cat), supply type (food/treats/medicine), supply name, amount on hand, target amount, and unit; notes and expiration date are optional.
- Reject blank names and negative amounts; do not calculate diets, calories, or medicine doses.
- Maintain accessible labels and the existing responsive visual language.
- Do not alter existing checklist state, human food/water targets, inventory, or shopping data.

## Review Focus

- Malformed, wrong-shaped, or unavailable localStorage: render safely without crashing and retain in-memory usability.
- Blank names, negative amounts, non-numeric amounts, and missing units: reject invalid submission without saving it.
- Edit/remove actions: affect only the selected entry; removal is explicit and stable across reload.
- Existing emergency-plan checklist state: remains unchanged when pet entries are created or edited.
- Desktop/mobile widths and keyboard use: controls remain legible, labeled, focusable, and unclipped.

---

### Task 1: Add local pet-supply tracking to Emergency Plan

**Files:**
- Modify: `web/src/pages/EmergencyPlan.jsx`
- Modify: `web/src/test/EmergencyPlan.test.jsx`
- Modify: `README.md`
- Create: `docs/screenshots/emergency-plan/pet-supplies-desktop.png`
- Create: `docs/screenshots/emergency-plan/pet-supplies-mobile.png`

**Interfaces:**
- Consumes: existing `EmergencyPlan` page, React hooks, Tailwind styles, and Vitest setup.
- Produces: a Pet Supplies section with add/edit/remove for local entries. Entry fields: `id`, `petType`, `supplyType`, `name`, `amountOnHand`, `targetAmount`, `unit`, `notes`, `expiresAt`.

- [ ] **Step 1: Add failing component tests**
  - In `web/src/test/EmergencyPlan.test.jsx`, assert the initial empty state and labeled dog/cat + food/treats/medicine controls.
  - Assert a valid entry can be created with amounts/unit, persists after unmount/remount using a separate storage key, and can be edited and removed.
  - Assert blank name, negative amount, non-numeric amount, and missing unit are rejected without creating an entry.
  - Assert malformed/wrong-shaped saved data is ignored and existing `pantry-helper-emergency-plan-v1` checklist progress remains unchanged.
  - Assert localStorage write failure leaves the section usable for the current render.
- [ ] **Step 2: Run the focused tests and confirm expected failures**
  - Run: `cd web && npm test -- --run src/test/EmergencyPlan.test.jsx`
  - Expected: new Pet Supplies queries fail because the section and controls do not exist.
- [ ] **Step 3: Implement the smallest section in `EmergencyPlan.jsx`**
  - Add an isolated versioned storage key and safe reader/writer for pet entries.
  - Render a labeled form with pet type, supply type, name, on-hand amount, target amount, unit, optional notes, and optional expiration date.
  - Provide edit and remove controls, an empty state, and validation; keep state separate from `checked` and existing `STORAGE_KEY`.
- [ ] **Step 4: Re-run focused tests and full web checks**
  - Run: `cd web && npm test -- --run src/test/EmergencyPlan.test.jsx`
  - Run: `cd web && npm test -- --run`
  - Run: `cd web && npm run build`
  - Expected: all tests pass and Vite build exits 0.
- [ ] **Step 5: Document and visually verify the real page**
  - Update the README with verified pet-section behavior and the browser-local storage limit.
  - Run the app locally with synthetic data only; exercise empty, create, edit, invalid, remove, and reload behavior at desktop and mobile widths.
  - Capture and inspect both screenshots; check focus, labels, hierarchy, clipping, and horizontal overflow.
  - Run `git diff --check` and inspect the final scoped diff; preserve pre-existing unrelated dirty files.

## Release boundary

This plan covers local implementation, documentation, and verification only. Do not push, publish, or deploy without explicit authorization for that external release action.
