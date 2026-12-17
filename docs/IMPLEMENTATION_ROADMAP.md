# Fovea implementation roadmap

Based on `docs/PROJECT_MAP.md`. **Revision 2: awaiting approval.** Nothing here has been implemented.

Revision 2 records the approval of decisions D1–D5 and adds these clarifications:
- the inventory ledger: opening balances, a reconciliation rule and atomic writes
- no-show handling
- the evaluation-data migration
- agent safety rules
- implementation discipline: change sets, rollback and regression

---

## Ground rules (apply to every milestone)

- **Stack stays as it is:** FastAPI, sync SQLAlchemy 2.0, psycopg 3, Postgres 17 with pgvector, Alembic, React 19, Vite, Tailwind 4 and Recharts. **No new runtime dependencies.**
  - Rate limiting, background jobs and CSV export use the standard library and Postgres.
  - API tests use `fastapi.testclient` with the `httpx` already in `requirements.txt`.
- **Extend, don't rewrite.** Working modules (`run_agent`, `controller._evaluate`, `bakery.create_order`, `availability`, `rag`, `memory`) are extended in place. They are not replaced or reorganised.
- **Business writes live only in `services/`.** Routes and tools call services.
- **The agent path stays model → controller → confirmation → service → independent verifier.** See the agent safety rules below.
- **Every stock change goes through the ledger** (M2 onwards), in the same transaction as the business change. See the inventory ledger rules below.
- **Evaluation baselines are protected.** B0 keeps its current, deliberately unsafe behaviour, and new safeguards are switched on only in the controller path. A regression test (R2 below) fixes the expected outcome for every scenario and condition.

### Agent safety rules (binding for M1–M5)

| Rule | How it is enforced | Test |
|---|---|---|
| A1. Writes only run as model → controller → confirmation → service → verifier | Write tools have handlers that raise if called directly. The only executor entry point is `controller.execute_confirmed`. Every write tool must declare a verifier (M5 executor registry) | Calling a write handler directly raises. Registering a write tool without a verifier fails at import time |
| A2. No agent approves its own actions | Confirmation happens only through the human `POST /confirmations` route, for the authenticated session user who owns the confirmation. No tool can confirm, decline, approve or call `execute_confirmed`, and `ToolContext` exposes no confirmation API | No `TOOLS` entry maps to confirmation or approval actions. A confirmation token in a tool result can't be used by any tool |
| A3. Purchase approval is human-only | There is no approval tool. `purchasing.approve()` needs a human request (`actor_kind = "human"`) and an approver who is not the submitter. When an agent drafts or submits a purchase order, the human who confirmed that proposal is recorded as the submitter | An approval attempted through an agent is refused (eval scenario). Self-approval is refused |
| A4. Customer agents never receive staff-only tools | (1) New column `agents.audience` (`customer \| staff`). The config endpoint refuses staff-only tools on customer-audience agents. (2) `tools.specs()` filters by the user's role. (3) `ROLE_TOOLS` in the controller rejects any call that gets through. Staff-audience agents can only be chatted with by staff | Covers config refusal, the specs sent to the model for a customer, and a direct staff-tool call by a customer being rejected (`permission_failure`) |
| A5. The verifier is independent | Each verifier re-reads persisted state (`expire_all()`), never reads model output, and checks the result against the confirmed arguments | Each verifier fails when persisted state is tampered with |

### Inventory ledger rules (introduced in M2, binding afterwards)

- **Two stock buckets for products, one for ingredients.** `inventory.on_hand` stays as it is: sellable stock, and the input to availability. A new column `inventory.allocated` holds units set aside for active orders (confirmed or ready). Ingredients have one bucket, `ingredients.stock`.
- **Movement table:** `stock_movements(tenant, product_id XOR ingredient_id, bucket, delta ≠ 0, balance_after, reason, refs, actor, run_id, created_at)`. A check constraint enforces `delta <> 0` and exactly one item reference.
- **Rows only for real changes.** A row is written only when a bucket's quantity actually changes. State changes with no stock effect, such as a no-show recorded before its disposition, are order events, not movements.
- **Atomic writes.** One internal helper, `ledger.move(db, item, bucket, delta, reason, refs)`, runs inside the caller's transaction:
  1. lock the item row (`FOR UPDATE`, in a consistent id order);
  2. apply the delta;
  3. insert the movement with `balance_after`.
  The helper never commits; the business function commits once. Nothing else is allowed to write `on_hand`, `allocated` or `stock`.
- **Invariant.** For every item and bucket, `Σ delta == current quantity` and the latest `balance_after == current quantity`. Products also have a business invariant: `allocated == Σ quantities of order_items in orders with status confirmed or ready`. Ingredient quantities are compared after rounding to 3 decimal places, because `stock` is a float. The column type stays as it is, to avoid a risky change.
- **Enforcement.**
  1. Single write path: the helper, plus a review rule and a test that scans `app/` for direct assignments to these columns.
  2. `ledger.reconcile(db, tenant) → mismatches` runs in an **autouse pytest fixture after every DB test**.
  3. A staff endpoint, `GET /inventory/reconcile`.
  4. A daily worker job (M5) that records a failed audit event on any mismatch.
- **Opening balances.** The M2 migration backfills one `opening_balance` movement per product (`on_hand`), one per product (`allocated` = sum of quantities in currently confirmed orders, if greater than 0), and one per ingredient. Items at zero are skipped. `seed.py` writes opening balances through the helper, so freshly seeded data reconciles too.

### Implementation discipline

- **Small change sets.** Each milestone is split into the numbered change sets below. Each change set is one PR and passes:
  - `python -m pytest -q`
  - `npm run lint`
  - `npm run build`
  - the baseline evaluation test (R2)

  Each is independently revertible.
- **Migrations.** One Alembic revision per change set that needs schema changes, applied to `fovea`, `fovea_eval` and (automatically) `fovea_test`. Every revision has a working `downgrade()`.
  - **R1 (migration round-trip):** `upgrade head → downgrade -1 → upgrade head` on `fovea_test` for each new revision.
  - Downgrades that lose data, such as dropping ledger or purchase-order tables, are named in each milestone's rollback note. They require a `pg_dump` before running against non-demo data.
- **Regression tests.**
  - **R0:** the current 21 pytest cases stay green, unchanged unless a change set says otherwise.
  - **R2 (evaluation baseline):** `tests/test_eval_baseline.py` runs the deterministic evaluation (1 trial) and compares each scenario × condition outcome with a fixture captured **before M1** (`tests/fixtures/eval_baseline.json`). Intended changes, such as new scenarios, update the fixture in the same PR with a written reason.
  - **R3 (ledger reconciliation):** the autouse fixture described above.

---

## Decisions (approved)

| # | Decision |
|---|---|
| D1 | When an identical non-cancelled order exists from the last 10 minutes, `precheck_order` returns `clarify`. An explicit `allow_duplicate: true` argument lets the customer go ahead. `create_order` also gets an opt-in guard, checked under the slot lock and passed only by the controller |
| D2 | In-process sliding-window rate limiter, per user and per IP |
| D3 | `products.fulfilment = stock \| made_to_order`. Stock products use up ingredients when a production batch is completed. Made-to-order products use them up when the order is created |
| D4 | Staff create and submit purchase orders. Approval needs `admin`, or staff when the total is at or below a configurable threshold. Nobody approves their own submission, and humans only (A3) |
| D5 | Extend the existing agent loop, registry and controller. Staff tools go in a second agent config, `bakery-operations` (`audience = staff`), with rules A1–A5 |

---

## M1: Critical reliability and security

**Change sets**

| CS | Change |
|---|---|
| M1.0 | Capture the baseline: add R2 (`test_eval_baseline.py`, fixture taken from the current code), R1 tooling and `conftest` support. No app changes |
| M1.1 | `bakery.cancel_order`: lock the slot, then the inventory rows in product-id order, with `with_for_update()` |
| M1.2 | Duplicate guard (D1): `bakery.recent_duplicate()`, the opt-in `create_order(reject_recent_duplicate=…)`, `ProposeOrderArgs.allow_duplicate`, a `precheck_order` clarify. The verifier counts non-cancelled orders |
| M1.3 | JWT secret: a `Settings` validator refuses the default or placeholder secret or one under 32 characters, unless `ALLOW_INSECURE_DEV_SECRET=1`. The launchers generate a secret into `backend/.env` on first run, without overwriting an existing one. `docker-compose.yml` drops its default |
| M1.4 | Evaluation access control and legacy data (details below) |
| M1.5 | Paused agents: chat returns 409 unless `status == "active"`. Add `PATCH /agents/{id}` (staff) and `agents.audience` (A4) |
| M1.6 | `app/ratelimit.py` dependency on `/auth/login`, `/agents/*/chat` and `/confirmations`. Over the limit returns 429 |
| M1.7 | Redaction: store `ExecutionRun.request` and `messages` through `audit.redact`. Remove the unused `Tool.roles` field |
| M1.8 | `tests/test_api.py`: route-level authentication, role and tenant tests (this can also be developed alongside M1.1–M1.7) |

**M1.4: evaluation data migration (no ownership is guessed)**
- Migration `m1_eval_tenant` adds:
  - `evaluation_results.tenant_id` (nullable, foreign key, indexed);
  - `created_by` (nullable);
  - `legacy BOOLEAN NOT NULL DEFAULT false`.
- Steps:
  1. Set `legacy = true` on every existing row. **`tenant_id` stays NULL.** The current data records neither a tenant nor the user who started a batch, so ownership can't be verified.
  2. Then add `CHECK (tenant_id IS NOT NULL OR legacy)`, so every new row must have a tenant.
- **Access.**
  - All `/evaluations` routes require staff and filter on `tenant_id = user.tenant_id`.
  - Legacy rows (`tenant_id IS NULL`) are **never returned by any API route**.
  - The evaluation-batch list excludes them.
- **Handling unassignable legacy records.**
  - They are kept unchanged in place, so nothing is deleted.
  - They can be reached only through a new operator CLI, `python -m app.eval.legacy list | assign --batch <id> --tenant <id> --confirm | export`. `assign` needs an explicit operator decision, records `created_by = NULL`, clears `legacy` and prints an audit line.
  - The README results table, which cites a legacy batch, stays valid as a historical record and is labelled as such.
- **Going forward.** `run_batch` requires `tenant_id`, which the API passes. The CLI `python -m app.eval.runner` gets a required `--tenant` argument.
- **Rollback.** `downgrade` drops the three columns and the check. Tenant assignments made after the upgrade are lost, but the result rows are kept.

- **Reuse:** `services/bakery.py`, `audit.redact`, `security.require_staff`, `controller`, `verifier`.
- **Modify:** `services/bakery.py`, `core/tools.py`, `core/controller.py`, `core/verifier.py`, `core/agent.py`, `config.py`, `api/routes.py`, `eval/runner.py`, `models.py`, `start.bat`, `start.sh`, `docker-compose.yml`, `.env.example`, `tests/conftest.py`, `frontend/src/pages/Agents.tsx`, `frontend/src/pages/Evaluation.tsx`.
- **New:** `app/ratelimit.py`, `app/eval/legacy.py`, `tests/test_api.py`, `tests/test_eval_baseline.py`, `tests/fixtures/eval_baseline.json`. Migrations `m1_eval_tenant` and `m1_agent_audience`.
- **Dependencies:** none.
- **Tests:**
  - Regression: R0, R1, R2.
  - Concurrency: concurrent create and cancel across two sessions and threads keeps `on_hand` and `booked` exact, stable over 50 runs.
  - Duplicates: a duplicate gives `clarify`, and `allow_duplicate` goes ahead. B0 still double-writes (R2).
  - Configuration: the app refuses the default secret.
  - Evaluation access:
    - A customer gets 403 on `/evaluations`.
    - Tenant A can't see tenant B's batches.
    - Legacy rows are invisible to every route.
    - The CHECK rejects a new row without a tenant.
  - Paused agent: chat returns 409.
  - Rate limits: 429s on login, chat and confirmations.
  - Redaction: stored messages are redacted and continuation still works.
  - Staff-only routes return 403 for customers, and cross-tenant requests return 404.
- **Done when:**
  - All of the above pass.
  - R2 matches the pre-M1 baseline.
  - Legacy evaluation rows are kept but can't be reached through the API.
  - The app won't start with the default secret.

---

## M2: Core operational improvements

**Change sets**

| CS | Change |
|---|---|
| M2.1 | Ledger foundation: `stock_movements`, `inventory.allocated`, `services/ledger.py` (`move`, `reconcile`), opening-balance backfill, `seed.py` writing through the helper, R3 fixture, `GET /inventory/reconcile`. **No behaviour change yet** apart from the new rows. M2.1 and M2.2 ship together in one release, because `allocated` only stays correct once M2.2 lands. R3 checks the ledger-sum invariant from M2.1 and the allocated-equals-active-orders invariant from M2.2 |
| M2.2 | Move existing writes onto the ledger: `create_order` (on_hand −q `order`, allocated +q `order`) and `cancel_order` (allocated −q, on_hand +q, both `cancel`), in the same transaction as today's single commit |
| M2.3 | Audited staff adjustments: `PATCH /products/{id}` (`on_hand`) and `PATCH /ingredients/{id}` require a `reason` and go through `ledger.move` as `adjustment`. Also fixes the 500 when the inventory row is missing |
| M2.4 | Order statuses and events: `order_events`, `bakery.transition_order()`. The REST cancel writes an event. `stats`, the verifier and `orders_for` treat "active" as confirmed or ready |
| M2.5 | No-show handling (below) |
| M2.6 | Slot generation: `slot_templates`, `services/scheduling.py::ensure_slots` (idempotent through `UNIQUE(tenant_id, starts_at)`), a call at API startup (lifespan) and `POST /slots/generate` |
| M2.7 | Staff slot management: `POST /slots`, `DELETE /slots/{id}` (only if `booked == 0`), `GET/PUT /slot-templates`, UI in `Business.tsx` |
| M2.8 | Daily pickups: `orders_for(date, slot_id)`, `GET /pickups?date=`, `POST /orders/{id}/status`, `Pickups.tsx` |

**Order lifecycle and stock effects**

| Transition | Order event | Stock movements |
|---|---|---|
| create (confirmed) | `created` | on_hand −q, allocated +q (`order`) |
| confirmed → ready | `ready` | none |
| → collected | `collected` | allocated −q (`collected`) |
| → cancelled | `cancelled` | allocated −q, on_hand +q (`cancel`) |
| → no_show | `no_show` (always) | **none at this step.** Units stay allocated until a disposition is recorded |
| no-show disposition `restock` | `no_show_restocked` | allocated −q, on_hand +q (`no_show_restock`) |
| no-show disposition `discard` | `no_show_discarded` | allocated −q (`waste`). **The only deduction.** `on_hand` was already reduced at order time, so it is not reduced again |

- Disposition is recorded per item with `POST /orders/{id}/disposition`. It can be given together with the no-show transition in one request, which is the default in the Pickups UI.
- The `allocated` invariant guarantees that no-show units are never deducted twice or lost.

- **Reuse:** `bakery.open_slots`, `orders_for`, `order_view`, `cancel_order`, `PickupSlot.capacity` and `booked`, the `Business.tsx` patterns, `components/ui.tsx`.
- **Modify:** `services/bakery.py`, `models.py`, `seed.py`, `main.py`, `api/routes.py`, `core/verifier.py`, `core/tools.py` (`order_history` shows status), `frontend/src/pages/Business.tsx`, `frontend/src/App.tsx`.
- **New:** `services/ledger.py`, `services/scheduling.py`, `frontend/src/pages/Pickups.tsx`. Migrations: `m2_ledger` (M2.1, including the backfill), `m2_order_events` (M2.4/2.5), `m2_slots` (M2.6/2.7).
- **Rollback:**
  - `m2_ledger` downgrade drops `stock_movements` and `inventory.allocated`. `on_hand` values are untouched, so the business state survives. **The movement history is lost**, so take a `pg_dump` first.
  - `m2_order_events` downgrade turns `ready`, `collected` and `no_show` orders back into `confirmed`. This is documented as lossy.
  - `m2_slots` downgrade drops the templates and the unique index. Generated slots are kept.
- **Dependencies:** M1 (locking pattern, `test_api.py`, R1, R2).
- **Tests:** new `tests/test_ledger.py` and `tests/test_operations.py`.
  - Ledger:
    - The backfill produces reconciled balances on seeded data, including existing confirmed orders.
    - A failure injected after `ledger.move` but before commit leaves neither the business change nor the movement (atomicity).
    - The direct-write scan test.
    - The R3 fixture runs after every test.
  - Lifecycle:
    - Every lifecycle row above produces exactly the movements in the table.
    - A no-show without a disposition writes no movement.
    - A discard writes exactly one `waste` movement and `on_hand` doesn't change.
    - Illegal transitions are refused.
  - Slots: `ensure_slots` is idempotent and fills gaps; deleting a booked slot is refused.
  - Pickups: the pickup list grouping.
  - API: role checks on all new routes.
  - Regression: R0, R1, R2.
- **Done when:**
  - Reconciliation reports no mismatches after the whole test suite and after a demo session.
  - Bookable slots still exist 30 days after seeding (after a restart or a generate call).
  - A pickup day, including no-shows, can be run from the UI.

---

## M3: Inventory and production

**Change sets**

| CS | Change |
|---|---|
| M3.1 | `services/production.py`: `requirements(db, lines)` and `max_producible`. Read-only, no schema change |
| M3.2 | `products.fulfilment` (D3). `bakery.availability` returns `ingredient_limit` for made-to-order products, computed across the whole order so shared ingredients count once. The existing precheck and tools enforce this automatically |
| M3.3 | Made-to-order consumption: `create_order` writes ingredient `consumption` movements through `ledger.move` (locked in id order, same transaction). Cancellation reverses them (`cancel`) |
| M3.4 | Recipe management: `POST /products`, `GET/PUT /products/{id}/recipe`, `POST /ingredients`, `ingredients.allergens`. **A recipe change resets `allergens_verified = false`** and suggests allergens derived from the ingredients |
| M3.5 | Production: `production_batches`, `production_capacity`, `plan_batch` (capacity and ingredient sufficiency for the day's plan), `complete_batch` (ingredient `consumption` and product on_hand +baked (`production`), one transaction), `demand_for(date)`, `Production.tsx` |
| M3.6 | Waste from stock: `record_waste(item, qty, reason)` writes an on_hand −q `waste` movement for unsold or spoiled stock. This is separate from no-show discards (M2.5), which come from `allocated` |

- **Reuse:** the recipe tables, `bakery.availability` (extended), `ledger.move` and `reconcile`, the `with_for_update` patterns, the ingredients tab in `Business.tsx`.
- **Modify:** `services/bakery.py`, `models.py`, `seed.py` (one made-to-order product, ingredient allergens, capacity), `api/routes.py`, `frontend/src/pages/Business.tsx`.
- **New:** `services/production.py`, `frontend/src/pages/Production.tsx`. Migrations `m3_fulfilment` (M3.2), `m3_recipes` (M3.4), `m3_production` (M3.5).
- **Rollback:**
  - The `fulfilment` and `allergens` columns drop cleanly. Made-to-order products then fall back to stock behaviour, so check `on_hand` before downgrading.
  - `m3_production` downgrade drops the batch records, but their ledger movements stay. `reconcile` still holds, because movements are the source of truth.
- **Dependencies:** M2.1–M2.3.
- **Tests:** new `tests/test_production.py`.
  - The requirements maths, including a shared ingredient.
  - Made-to-order consumption and its reversal on cancellation.
  - Insufficient ingredients are refused with no side effects.
  - `complete_batch` is atomic (failure injection).
  - A capacity overflow is refused.
  - A recipe edit resets allergen verification.
  - A waste movement only on the `on_hand` bucket.
  - `test_core.py`: the agent refuses a made-to-order quantity above the ingredient limit.
  - Regression: R0–R3.
- **Done when:**
  - No path can make an ingredient negative.
  - Availability shown to customers is achievable.
  - A day's baking can be planned against capacity and completed with reconciled stock.

---

## M4: Purchasing

**Change sets**

| CS | Change |
|---|---|
| M4.1 | `suppliers`. Ingredient columns: `reorder_point`, `par_level`, `pack_size`, `unit_cost_cents`, `default_supplier_id` |
| M4.2 | `purchasing.shortages(db, tenant, horizon)`: stock minus the requirements of planned batches within the lead time, compared with the reorder point, rounded up to whole packs. Read-only |
| M4.3 | Drafts: `purchase_orders`, `purchase_order_lines`, `purchase_order_events`, `draft_from_shortages()` (one per supplier), editable until submitted |
| M4.4 | Approvals (D4, A3): submit, then approve or reject. Human only. Nobody approves their own submission. Role and threshold check |
| M4.5 | Receipts: `receive(po_id, lines, receipt_key)` is idempotent through unique `(po_id, receipt_key)`. Received quantity is at most the outstanding quantity. Ingredient stock +q `receipt` through `ledger.move` in the same transaction. The PO status advances |

- **Reuse:** `ledger.move`, `production.requirements`, `require_staff`, the key-plus-unique-constraint idempotency pattern.
- **Modify:** `models.py`, `seed.py`, `api/routes.py` (`/shortages`, `/purchase-orders/*`), `frontend/src/App.tsx`.
- **New:** `services/purchasing.py`, `frontend/src/pages/Purchasing.tsx`. Migrations `m4_suppliers` (M4.1) and `m4_purchase_orders` (M4.3–4.5).
- **Rollback:** dropping the purchase-order tables loses purchasing history. Receipt movements stay in the ledger, so stock remains reconciled.
- **Dependencies:** M3.1 and M3.5. Without them, shortages fall back to reorder points only.
- **Tests:** new `tests/test_purchasing.py`.
  - Shortage maths.
  - Grouping by supplier.
  - Every approval rule: self-approval, threshold, role, a non-human actor.
  - Illegal transitions.
  - A replayed receipt is a no-op.
  - Over-receipt is refused.
  - Partial receipt.
  - `test_api.py` role checks.
  - Regression: R0–R3.
- **Done when:**
  - A shortage turns into a human-approved purchase order.
  - Receiving it raises stock through the ledger.
  - Every step is attributable, and replaying a step changes nothing.

---

## M5: Agent improvements

**Change sets**

| CS | Change |
|---|---|
| M5.1 | Executor registry: each write `Tool` declares an `executor` and a `verifier`, and both are required (A1). `controller.execute_confirmed` dispatches through the registry. The existing `propose_order` and `cancel_order` behaviour is unchanged, protected by R0 and R2. The `allowed_actions` check comes from `TOOLS` |
| M5.2 | Role-filtered `tools.specs()` and enforcement of `agents.audience` in config validation and chat (A4) |
| M5.3 | New verifiers: `verify_cancel`, `verify_status_change`, `verify_stock_adjustment`, `verify_batch`, `verify_purchase_order`, `verify_receipt` (A5) |
| M5.4 | Staff tools, each added only after its service milestone. Read tools: `pickup_list`, `stock_levels`, `shortages`, `production_plan`, `purchase_orders`. Write tools: `update_order_status`, `record_no_show_disposition`, `adjust_stock`, `plan_production_batch`, `complete_production_batch`, `draft_purchase_order`, `submit_purchase_order`, `record_receipt`. **There is never an approval or confirmation tool** (A2, A3). Seed the `bakery-operations` agent (`audience = staff`). Add deterministic-provider rules for each tool so evaluation stays reproducible |
| M5.5 | Reflections: capture runs with any rejected tool call, confirm-time failures (from `execute_confirmed`) and declines (`info`). Candidates with the same category and reason are merged through `fingerprint` and `occurrences`. Add staff `PUT /reflections/{id}`. Lessons stay template-based and human-approved |
| M5.6 | Background jobs: a `jobs` table, `app/jobs.py`, `app/worker.py` (`FOR UPDATE SKIP LOCKED`). Job kinds: evaluation batch, `ensure_slots`, expiring stale confirmations and runs (new run status `expired`), daily `ledger.reconcile`, daily shortage scan. Started by the launchers and as a `docker-compose` service |
| M5.7 | Evaluation: `POST /evaluations` queues a job and returns `{batch_id, status}`; the UI polls. Staff can choose the provider (labelled when it is not an LLM). New scenarios: a customer calling a staff tool, a customer-audience config with staff tools, adjusting stock without a reason, a batch over capacity, receipt replay, approval through the agent (refused), self-approval (refused) |

- **Reuse:** `run_agent` (loop unchanged), `controller._evaluate` (checks unchanged), the `Tool` dataclass, `ROLE_TOOLS`, `CONDITIONS`, the services from M2–M4, `eval/runner.py` and `metrics`.
- **Modify:** `core/tools.py`, `core/controller.py`, `core/verifier.py`, `core/reflection.py`, `core/agent.py`, `api/routes.py`, `eval/scenarios.py`, `eval/runner.py`, `llm/providers.py` (deterministic rules only), `seed.py`, `start.bat`, `start.sh`, `docker-compose.yml`, `frontend/src/pages/Evaluation.tsx`, `frontend/src/pages/Workspace.tsx`.
- **New:** `app/worker.py`, `app/jobs.py`. Migrations `m5_reflections` (`fingerprint`, `occurrences`), `m5_jobs` (`jobs`, run status `expired`).
- **Rollback:**
  - Dropping `jobs` loses queued work only.
  - The reflection columns drop cleanly. Merged counts are lost, but the candidates are kept.
- **Dependencies:**
  - M5.1–M5.3 and M5.5–M5.6 need only M1.
  - Each M5.4 tool waits for its service: M2 for order status, no-shows and adjustments; M3 for production; M4 for purchasing.
- **Tests:**
  - A1–A5 tests (see the rules table).
  - Registry: every write tool needs a confirmation and a verifier.
  - Each new verifier fails on tampered state.
  - New `tests/test_worker.py`:
    - One job claimed by two workers runs once.
    - Retry, then marking failed.
    - Expiry of stale confirmations.
    - The reconcile job flags an injected mismatch.
  - Reflection capture and merging.
  - The new evaluation scenarios.
  - Regression: R2 with the existing scenarios unchanged; R0–R3.
- **Done when:**
  - Every M2–M4 operation can be proposed by the staff agent, and none runs without the controller, a human confirmation and a verifier.
  - Approval is impossible through any agent.
  - Customers never see staff tools.
  - Evaluation requests return immediately.
  - The README results are regenerated and labelled with their provider.

---

## M6: Reporting

| Report | Source | Notes |
|---|---|---|
| Sales and revenue | `orders`, `order_items` (price snapshot), `order_events` | Booked revenue (active orders) and collected revenue, by day, product and slot. No-show rate |
| Inventory | `stock_movements`, `inventory`, `ingredients.unit_cost_cents` | Levels per bucket, movement history by reason, value |
| Production history | `production_batches`, `production` movements | Planned vs baked, capacity use, sell-through |
| Ingredient waste | `waste` movements (on_hand stock waste and allocated no-show discards), recipe costs | **Every discarded unit appears exactly once**, guaranteed by the M2 rules |

**Change sets:** M6.1 sales and inventory (after M2). M6.2 production and waste (after M3; costs after M4.1). M6.3 CSV export and `Reports.tsx`.

- **Reuse:** the `stats` and `_by_day` patterns, the Recharts setup in `Overview.tsx` and `Evaluation.tsx`, `useResource`.
- **Modify:** `api/routes.py` (`/reports/*?from=&to=&format=json|csv`, staff only, tenant-filtered), `frontend/src/App.tsx`.
- **New:** `services/reporting.py` (read-only SQL aggregates, standard-library `csv`), `frontend/src/pages/Reports.tsx`. Migration: only indexes on `(tenant_id, created_at)` if profiling needs them. That downgrade is trivial.
- **Dependencies:** M2; M3 for production and waste; M4.1 for costs.
- **Tests:** new `tests/test_reporting.py`.
  - Fixed fixtures with known totals: cancelled orders are excluded, the waste count matches the movements with no double counting, UTC date boundaries, the CSV matches the JSON.
  - Staff only and tenant isolation.
  - Regression: R0–R3.
- **Done when:**
  - Every figure can be reproduced by hand from the ledger and order tables.
  - Reports load in under a second on the seed data plus 10k synthetic orders.

---

## Order and critical path

```
M1 ──► M2 ──► M3 ──► M4
 │      │      │      │
 └──► M5.1–5.3, 5.5–5.6 ──► M5.4 tools (per M2/M3/M4 service) ──► M5.7
        └──► M6.1 (after M2) ──► M6.2 (after M3/M4.1) ──► M6.3
```

M1.0 (baseline capture) is the first PR, before anything else.
