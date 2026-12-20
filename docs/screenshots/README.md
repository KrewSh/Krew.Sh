# Screenshots

Captured on 17 December 2026 from the running application with the API connected to the **`fovea_test`** database (freshly seeded) and the **deterministic test provider, which is not an LLM**. The Order Desk shows its *Test mode · not an LLM* badge, and the trace and Settings name the deterministic provider. None of these screens shows Gemini output, and the live `fovea` database was not used.

Desktop screenshots are 1440 px wide; `12-mobile-orders.png` is 390 px wide (phone layout).

| File | Signed in as | What it shows |
|---|---|---|
| `01-sign-in.png` | — | Sign-in page with the local demo accounts |
| `02-staff-dashboard.png` | staff | Staff dashboard: day figures, *Today's board* (pickups, bake list, low-stock pantry), *Order Desk activity* |
| `03-order-desk-order-slip.png` | Alice | The demonstration request and the order slip awaiting **Confirm** / **Decline** (₹230, Fri 05:00 PM–07:00 PM, budget ₹300) |
| `04-order-confirmed-and-verified.png` | Alice | After **Confirm**: "Order #1 placed and independently verified" with the verifier's checks (9 shown; `allergen_constraints` runs only when allergens to avoid are stated) |
| `05-controller-refusal-budget.png` | Alice | A refused request: ₹1,440 is over the ₹500 budget, so no order slip is offered |
| `06-execution-trace.png` | staff | Execution trace of the confirmed order: every stage from request to independent verification, run details and each tool call with the controller's decision |
| `07-bakery-orders.png` | staff | Bakery operations, Orders tab, with **Mark ready** and **Cancel** |
| `08-production.png` | staff | Production tab: planning form and a planned task listing the ingredients it would use |
| `09-ingredients.png` | staff | Ingredients tab: stock against reorder levels |
| `10-customer-memory.png` | Alice | Stored preferences with edit, withdraw and delete |
| `11-settings-test-provider.png` | Alice | Settings: active provider "Deterministic test provider (not an LLM)", confirmation expiry 10 minutes |
| `12-mobile-orders.png` | staff | Phone layout: orders shown as cards with their action buttons |
| `13-customer-dashboard.png` | Alice | Customer dashboard: pickups and today's breads and pastries with prices and allergens |
| `14-evaluation-results.png` | staff | Evaluation: metrics by condition and the success/violations/duplicates chart after a two-trial run (cropped to the top of the page) |
| `15-agents.png` | staff | Order Desk: the Bakery Ordering Agent with its tools and execution limits |
| `16-dark-mode.png` | staff | Staff dashboard in dark mode |

Screenshots 13–16 were added on 18 December 2026 under the same conditions (`fovea_test`, freshly seeded, deterministic test provider), also at 1440 px wide.

All sixteen screenshots were retaken on 18 December 2026 after the UI redesign (pull request #3), under the same conditions: `fovea_test` freshly seeded, the deterministic test provider, 1440 px wide (`12-mobile-orders.png` 390 px). File names and scenes are unchanged.

All sixteen were retaken again on 19 December 2026 after the rebrand to Krew.sh and Krusty Krumbs, with the same scenes, sizes and test provider, on a temporary test database (`fovea_test` in a separate container), so the existing databases were not used.
