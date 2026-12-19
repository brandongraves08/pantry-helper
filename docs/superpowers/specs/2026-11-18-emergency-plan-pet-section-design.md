# Emergency Plan Pet Supplies Section

## Intent
Add a dedicated pet-supplies section to the existing 90-day Emergency Plan so people can track dog and cat food, treats, and medicines while planning household preparedness.

## Goals
- Keep pet supplies distinct from human food targets and calorie totals.
- Let the user record each supply's amount on hand and amount needed, with optional notes for pet/product details.
- Persist entries locally in the browser, consistent with the existing checklist's local-only behavior.
- Make clear that feeding quantities come from product labels and medicine details from a veterinarian; the app does not calculate diets or doses.

## Non-goals
- No backend, shared pantry inventory, shopping-list changes, medication schedule, dose guidance, or pet-specific calorie/water calculations.

## Approaches
1. **Standalone local pet section (chosen):** extend the existing Emergency Plan with editable pet-supply entries and browser-local persistence. This matches the user's request for a new pet section and preserves the page's existing separation from inventory.
2. **Shared pantry inventory integration:** model supplies as pantry stock and connect expiry/restocking to shared inventory and shopping. Broader behavior and data changes than requested.

## Design
Add a clearly labeled Pet Supplies section within the Emergency Plan. Each entry records pet type (dog/cat), supply type (food/treats/medicine), supply name, amount on hand, target amount, and unit; optional notes and expiration date support product and medicine details. Users can add, edit, and remove entries. Persist only this section's data in its own versioned localStorage key so it does not alter existing checklist progress. Empty state explains how to add an entry; validation prevents blank supply names and negative amounts. Keep existing human food/water totals unchanged.

Use the existing React/Tailwind visual language and accessible labeled controls. Verify the real page at desktop and mobile widths, including empty and populated states, add/edit/remove, reload persistence, and invalid input.

## Risk / limits
Data is browser-local, not synced to another device. Users must confirm food quantities from packaging and medicine instructions with their veterinarian; this section is a record, not veterinary advice.
