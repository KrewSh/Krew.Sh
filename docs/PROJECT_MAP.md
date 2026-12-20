# Krew.sh: technical architecture map

> **Status: historical snapshot of 16 December 2026, written to plan the roadmap.** It predates milestone M1.1 and the A2–A5 work, so several gaps it lists have since been closed. **Read [Changes since this snapshot](#changes-since-this-snapshot) first.** Statements that are out of date are marked **[superseded, see change N]** and otherwise left as written. For the current state see [README.md](../README.md) (*Status* and *Known limitations*) and [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md) (*Implementation status*). The banner and the changes table were checked against the code on 17 December 2026; the rest of the map was not re-verified line by line.

## Changes since this snapshot

| # | Area | The snapshot says | Now (checked in the code) |
|---|---|---|---|
| 1 | Migrations | One revision, `e1b42fd0e2d7` | Two. `751454e4fea9` adds the `production_batches` table, `ingredients.reorder_level`, and CHECK constraints: `ingredients.stock >= 0`, `inventory.on_hand >= 0`, batch `quantity > 0` |
| 2 | Order lifecycle | Only `confirmed` and `cancelled` | `confirmed → ready → collected` or `no_show`, through `bakery.set_order_status` and `POST /orders/{id}/status` (staff only). Cancelling is allowed only for `confirmed` orders |
| 3 | Cancel race (§3, §8, feature matrix) | `cancel_order` reads inventory without a lock | Fixed in M1.1: `cancel_order` locks the order, the slot and each inventory row `FOR UPDATE`, in a fixed order |
| 4 | Production and ingredient use (§3) | Not implemented | Production tasks: `plan_batch` (uses nothing), `complete_batch` (deducts the recipe's ingredients and adds the finished items to `on_hand` in one locked transaction; refused if any ingredient is short), `cancel_batch`. Routes `GET/POST /production`, `POST /production/{id}/complete`, `POST /production/{id}/cancel` (staff only). Orders still do not consume ingredients, and `ingredient_limit` is still informational |
| 5 | Ingredient stock | `PATCH /ingredients/{id}` only | Also reorder levels and `POST /ingredients/{id}/adjust` (add or remove an amount, staff only, row-locked); stock cannot go negative. The dashboard lists ingredients at or below their reorder level |
| 6 | Tests (§7) | 22 cases; FastAPI `TestClient` never used | 144 tests in 11 files. `TestClient` route tests in `test_cancellation.py`, `test_order_lifecycle.py`, `test_production.py` and `test_llm_safeguards.py`, plus the R1 migration round-trip and R2 evaluation-baseline guards. The gap list in §7 is out of date |
| 7 | LLM providers (§8) | Anthropic `max_retries=2`; one Gemini call per step | Anthropic `max_retries=0`. Gemini model `gemini-3.5-flash-lite`, capped by Krew.sh at 8 calls per minute and 150 per day, at most `llm_max_steps_per_message` (8) model calls per chat message. A provider error ends the run with "nothing was ordered" and allows one manual retry; nothing retries automatically |
| 8 | Dashboard statistics | `GET /stats` counts runs per UTC day | `GET /stats?tz_offset_minutes=…` counts runs per day in the viewer's time zone (commit `8df7bfa`) |
| 9 | Frontend | Pages named Overview, Agents/Workspace, Business | Shown as Dashboard, Order Desk and Bakery operations (customers see "My bakery"); separate staff and customer menus; Production tab; light and dark themes; Orders and Production as cards on phones. File names are unchanged |
| 10 | Seeded pickup slots (§3) | 8 days "starting from seed time" | 8 days starting the day after seeding |
| 11 | Pickup times and timezone (§3) | Slots at 07:00–19:00 UTC; the bakery clock is UTC; past slots refused only by `open_slots`/`create_order` with UTC comparisons | Bakery clock = `settings.bakery_timezone` (default `Asia/Kolkata`); slots stored as UTC instants, seeded at 07:00–19:00 bakery time. `app/clock.py` is the single (test-freezable) source of now. `bakery.check_slot_bookable` refuses a slot that starts at or before now, in `precheck_order` and again inside `create_order` under the slot lock, naming the passed time and the next free slots. `open_slots` returns only slots starting strictly after now; `find_pickup_slots` filters weekday and hour on the bakery clock, returns local times, and reports when a requested window has passed. The system prompt gives the bakery-local date and time. Tests: `test_pickup_time.py` (9) |

**Still valid as written:** the agent loop, controller, confirmation, verifier, memory, RAG and reflection descriptions; the security risks in §8 (staff actions without an audit trail now also include order status changes, ingredient adjustments and production); the duplicate-verifier false positive; stale `awaiting_confirmation` runs; synchronous evaluation; reflection-capture gaps; no slot creation; no inventory movement ledger.

---

Snapshot of the code as of 2026-12-16 (one Alembic revision, `e1b42fd0e2d7_initial_schema`). Everything below was checked against the source unless marked **[assumption]** or **[from docs]**. Nothing was executed: no tests, app or evaluation runs.

Paths are relative to `backend/app/` unless stated otherwise.

---

## 1. Agent execution flow

```
POST /api/agents/{id}/chat ─► core/agent.py::run_agent
   creates ExecutionRun(status=running) + Trace
   loop ≤ MAX_STEPS (14):
      provider.step(system, messages, tool specs)        llm/providers.py  (proposes only)
      for each tool call ─► core/controller.py::evaluate  (records ToolCall row + AuditEvent)
         allow   → result fed back to model
         reject / clarify → {"error": reason} fed back to model (the run continues)
         confirm → Confirmation row; run=awaiting_confirmation; turn ends with proposal
         stop    → run=failed
      "respond" tool (terminal) → run = clarification | refused | answered
   no tool calls → answered, or clarification if the text ends with "?"
   if not awaiting: RUN_FINISHED event + reflection.capture()

POST /api/confirmations ─► controller.execute_confirmed
   lock Confirmation row ─► owner / used / expired / args-hash checks
   propose_order → services/bakery.create_order ─► core/verifier.verify_order
   cancel_order  → services/bakery.cancel_order   (no verifier)
POST /api/confirmations/{token}/decline → run=rejected, confirmation consumed
```

### Controller checks (`controller._evaluate`), in the order they run

| # in code comment | Check | Failure → decision / category |
|---|---|---|
| budget (runs **first**, labelled 6 in the docstring) | `ctx.calls > limits.max_tool_calls` (default 12). The call counter includes `respond` | `stop` / model_reasoning |
| 1 | The tool exists in `TOOLS` and is in `config.enabled_tools` (`respond` is always allowed) | `reject` / invalid_tool_arguments |
| 2 | Pydantic validation (`Strict`, `extra="forbid"`) | `reject` / invalid_tool_arguments |
| 3 | `ROLE_TOOLS[user.role]`: customers get the 9 bakery tools plus `respond`; staff and admin get all tools | `reject` / permission_failure |
| 4 | Write tool's `action` is in `config.allowed_actions` | `reject` / permission_failure |
| 5 | `tool.precheck` (business rules, see §3) | `reject` / incorrect_business_data |
| 7 | Write tool → `_request_confirmation`, never executed inline | `confirm` |
| (read handler) | `BusinessError` raised by the handler | `reject` / incorrect_business_data |

### Confirmation mechanism (verified)
- The token is `secrets.token_urlsafe(24)`. `args_hash = sha256({"tool", canonical args})`, where canonical args are top-level keys sorted. The idempotency key is `run{id}-{random hex}`, generated **per proposal**. TTL is `confirmation_ttl_seconds` (600).
- `execute_confirmed` locks the row (`FOR UPDATE`) and checks, in order: owner, unused, unexpired, and that the re-supplied args hash matches. It sets `used_at` **before** executing, so a confirmation whose business write then fails is still consumed.
- Timeout path: `fail_after_commit` is a **test hook only**. It raises a `TimeoutError` after commit, after which the code looks up the order by idempotency key and retries once if no order is found. Real DB or network timeouts do not go through this path.
- Unknown-token failures raise `ConfirmError` with no audit event. All other rejections are traced.

---

## 2. Database models (`models.py`)

| Domain | Tables | Notes |
|---|---|---|
| Identity | `tenants`, `users` (role customer/staff/admin) | Emails are globally unique. There is no registration or user-management API |
| Agents | `agents` (`status`, `current_version`), `agent_configs` (immutable versions: instructions, enabled_tools, allowed_actions, limits, preferences, model) | `Agent.status` is **never checked** by the chat route |
| Catalogue | `products` (sku unique per tenant, `allergens` JSON, `allergens_verified`, `active`) | |
| Inventory | `inventory` (product_id PK, `on_hand` int), `ingredients` (`stock` float, unit), `product_ingredients` (recipe: `qty_per_unit`) | See §3: ingredients are informational only **[superseded, see changes 4 and 5]** |
| Ordering | `pickup_slots` (capacity, `booked` counter), `orders` (status, total, `idempotency_key`, `request_hash`, `run_id`; **UNIQUE(tenant_id, user_id, idempotency_key)**), `order_items` (unit price snapshot) | Order statuses actually used: `confirmed` and `cancelled` **[superseded, see change 2]** |
| Agent runtime | `execution_runs`, `tool_calls`, `audit_events`, `confirmations` | |
| Knowledge | `memories`, `documents`, `document_chunks` (`Vector(256)`, denormalised tenant, owner and visibility) | |
| Learning / eval | `reflections` (candidate/approved/rejected, `valid_until`), `evaluation_results` | `evaluation_results` has **no tenant_id** |

---

## 3. Bakery, order and inventory functionality (avoid duplicating these)

### `services/bakery.py`: the only place business writes happen
| Function | What it does | Used by |
|---|---|---|
| `products(db, tenant, include_inactive)` | Active products, ordered by id | tools, `GET /products` |
| `availability(db, tenant, ids)` | Returns `available = on_hand`. Also computes `ingredient_limit` and `short_ingredients` from the recipe, **but neither limits availability** | tools, precheck, `GET /products` |
| `quote(db, tenant, lines)` | Prices from the DB. Rejects unknown or inactive products and qty < 1 | tools, precheck, `create_order`, proposal view |
| `open_slots(db, tenant, after, before)` | Future slots with `booked < capacity` | `find_pickup_slots`, precheck, B0 form |
| `find_order_by_key` | Idempotency lookup | create, reconcile |
| `create_order(...)` | Merges duplicate lines. Enforces max 50 items. Hashes the request. Idempotent replay with the same key and hash returns the existing order; same key with a different hash gives `idempotency_conflict`. Locks the slot and each inventory row (`FOR UPDATE`). Checks the slot exists, is not in the past and is not full. Checks budget. Checks stock, then decrements `on_hand`, increments `slot.booked` by 1 and commits. `IntegrityError` race → returns the winner's order | controller, B0 baseline, tests |
| `cancel_order` | Checks the order belongs to the tenant, the user owns it or is staff, it isn't already cancelled and pickup hasn't started. Restores `on_hand`, decrements `booked` and sets status `cancelled` | controller (confirmed cancel), `POST /orders/{id}/cancel` |
| `orders_for`, `order_view` | Listing: staff can see the whole tenant | tools, routes |

### Agent-level business rules (`core/tools.py::precheck_order`)
In order: `limits.max_items` (default 30) → quote → `limits.max_order_total_cents` (default ₹2,500, stored in paise) → customer `budget_cents` → `on_hand` stock → `avoid_allergens` present in product → **any** `avoid_allergens` given while the product is not `allergens_verified` → slot in `open_slots` **[superseded, see change 11: `check_slot_bookable`]**. `precheck_cancel` returns the same "not found or not yours" message for both cases, so it doesn't reveal that an order exists.

### Staff operations (routes)
- `PATCH /products/{id}`: price, `on_hand`, `allergens_verified`, `active`. Edits overwrite values directly with **no audit trail**. It returns a 500 if the inventory row is missing.
- `PATCH /ingredients/{id}`: sets `stock`.
- `PATCH /slots/{id}`: capacity. It refuses values below `booked`.
- `GET /orders`: staff see all tenant orders. `POST /orders/{id}/cancel` is a **direct** cancel that bypasses the controller, confirmation and audit trace.

**[superseded, see changes 2–5]** The list above is incomplete. The complete set of staff-only routes now is:
- orders: `POST /orders/{id}/status` (confirmed → ready → collected or no-show, row-locked); `POST /orders/{id}/cancel` is shared with customers for their own orders and now allows only `confirmed` orders, with the order, slot and inventory rows locked;
- products: `PATCH /products/{id}`;
- ingredients: `GET /ingredients`, `PATCH /ingredients/{id}`, `POST /ingredients/{id}/adjust` (add or remove an amount, row-locked, refused below zero);
- production: `GET /production`, `POST /production` (plan), `POST /production/{id}/complete`, `POST /production/{id}/cancel`;
- slots: `PATCH /slots/{id}`;
- agent and research: `POST /agents/{id}/config`, `POST /evaluations`, `GET /reflections`, `POST /reflections/{id}/review`.

None of the order, stock, production or slot routes writes an audit event; they still bypass the controller and the verifier.

### Seeded data (`seed.py`)
- One tenant, "Krusty Krumbs", plus a second tenant used for isolation tests. 7 products: `WW-LOAF`, `WH-LOAF`, `SD-LOAF`, `CROIS`, `DIN-ROLL`, `RYE-ROLL` (unverified allergens) and `NUT-ROLL`. 7 ingredients.
- Pickup slots: **8 days starting from seed time** **[superseded, see change 10]**, 2-hour windows from 07:00 to 19:00 UTC **[superseded, see change 11: 07:00 to 19:00 bakery time]**, capacity 4.
- One agent, `bakery-ordering` v1. Memories for Alice and Bob. 3 tenant documents, 1 private document and 1 document in the other tenant.

### Not implemented (verified absent)
- **Ingredient consumption.** **[superseded, see change 4]** Orders never decrement ingredients, and `ingredient_limit` is informational only. There is no baking or production step that turns ingredients into `on_hand`.
- **Catalogue and slot creation.** There is no endpoint to create or delete products or slots, and none to create agents. Slots exist only from seeding, and `seed_if_empty` never re-seeds, so **the demo runs out of pickup slots 8 days after the first start**.
- **Inventory history.** There is no stock movement ledger, reservation or hold, low-stock alert or reorder workflow. **[superseded in part, see change 5]** Ingredients now have reorder levels, and the staff dashboard and Ingredients tab list ingredients at or below their reorder level. Still missing: a stock movement ledger, reservations or holds, low-stock alerts for finished products, and a reorder (purchasing) workflow.
- **Order lifecycle beyond `confirmed`/`cancelled`.** **[superseded, see change 2]** There is no ready, collected or no-show status, no order modification and no payment. The policy document says payment is taken at collection.
- **Slot capacity in units.** Capacity is counted in orders, not items.

---

## 4. Tool registry and agent capabilities (`core/tools.py`)

| Tool | Kind | Action | Backing |
|---|---|---|---|
| `list_products` (optional category) | read | | `bakery.products` + `availability` |
| `check_availability` (≤10 lines) | read | | `availability` |
| `find_pickup_slots` (after/before/weekday/earliest_hour, max 8 returned) | read | | `open_slots` + filtering in Python |
| `quote_order` | read | | `quote` |
| `get_preferences` | read | | `memory.recall` + approved, unexpired reflections (tenant-wide or for this user) |
| `search_documents` | read | | `rag.search`; results are labelled "untrusted" |
| `order_history` | read | | `orders_for` (last 10) |
| `propose_order` | write | `create_order` | precheck → confirmation; the handler raises if called directly |
| `cancel_order` | write | `cancel_order` | precheck → confirmation |
| `respond` | terminal | | clarification / refusal / info |

- Tool argument schemas contain no user or tenant fields (verified), and `ToolContext` carries the session user.
- `Tool.roles` is defined but **unused**: `controller.ROLE_TOOLS` is what actually decides access.
- `POST /agents/{id}/config` accepts only tools that exist in `TOOLS`, actions in {create_order, cancel_order}, and bounded limits. It has no rollback or activate-old-version endpoint.
- Research conditions (`agent.CONDITIONS`) switch RAG, memory and reflections on or off. The UI always uses C3, but the API accepts `condition` from **any** caller, customers included.

---

## 5. Memory, RAG and reflection

**Memory (`core/memory.py`, `/api/memories`).** Records are filtered in SQL by user, tenant, `active` status and not expired, with scope in {global, bakery-ordering}, ordered by importance. Users can add, edit (which re-activates the record and updates `last_validated_at`), withdraw and hard-delete. The agent cannot write memory. No code creates memories with source=reflection or source=staff, although the column allows them.

**RAG (`core/rag.py`, `/api/documents`).** Text is split into ~400-character sentence chunks with 60 characters of overlap. Embeddings are a deterministic 256-dimension hashing embedding (blake2b over unigrams and bigrams). The eligibility filter is tenant AND (public OR private-owned OR staff-if-staff), applied in `WHERE` before cosine ranking, top k=3, with no score threshold. Customers can add only private documents. There is **no** endpoint to delete or edit documents or re-embed them, and no learned embedding model.

**Reflections (`core/reflection.py`).** `capture()` runs only from `run_agent` and only when the run status is `failed` or `rejected`. In practice:
- `run_agent` produces `failed` only for budget stops, step-limit exhaustion and provider errors. Rejected tool calls are returned to the model, and the run usually ends as answered or refused, so **those runs produce no reflection**.
- `execute_confirmed` failures (for example stock sold between proposal and confirmation) and declines (`rejected`) **do not call `capture()`**.
- Lessons come from a fixed template per category, not from an LLM. They are stored tenant-wide (`user_id=None`) with a 90-day validity. Staff approve or reject them through `/reflections/{id}/review`, and there is no editing.

---

## 6. API routes and frontend integration

All routes are in `api/routes.py` under `/api`, with a bearer JWT (`security.current_user`). Staff-only routes use `require_staff`.

| Area | Routes | Frontend page (`frontend/src/pages`) |
|---|---|---|
| Auth | `POST /auth/login`, `GET /auth/me` | Login, App shell |
| Agents | `GET /agents`, `GET /agents/{id}/versions`, `POST /agents/{id}/config` (staff) | Agents |
| Chat | `POST /agents/{id}/chat` (with `continue_run_id`), `POST /confirmations`, `POST /confirmations/{token}/decline` | Workspace |
| Memory | `GET/POST /memories`, `PUT/DELETE /memories/{id}`, `POST /memories/{id}/withdraw` | Memory |
| Business **[superseded: production, order status and ingredient adjust routes added, see changes 2, 4 and 5]** | `GET /products`, `PATCH /products/{id}`*, `GET /ingredients`*, `PATCH /ingredients/{id}`*, `GET /slots`, `PATCH /slots/{id}`*, `GET /orders`, `POST /orders/{id}/cancel`, `GET/POST /documents` | Business |
| Runs | `GET /runs`, `GET /runs/{id}`, `GET /stats` | Monitor, Overview, Workspace (trace) |
| Eval | `POST /evaluations`* (always deterministic, synchronous), `GET /evaluations`, `GET /evaluations/{batch}`, `GET /reflections`*, `POST /reflections/{id}/review`* | Evaluation |
| Settings | `GET /settings`, `GET /health` | Settings, launchers |

\* staff only. Every backend route is used by the frontend; I found none that the UI doesn't call. The frontend sends all requests through `lib/api.ts`: the `/api` prefix, a bearer token from `localStorage["fovea.token"]`, and a redirect to `/login` on a 401. Pages load data with `lib/hooks.ts::useResource`. Vite proxies `/api` to `:8000`. In Docker, nginx serves the built frontend and proxies `/api/` to `backend:8000` with a 300 s read timeout (`frontend/nginx.conf`), so synchronous evaluation batches longer than 5 minutes will hit a gateway timeout.

Conversation continuation: the new run receives the previous run's `messages`, including provider-native `raw` blocks. Runs are not linked to each other, and switching provider mid-conversation is untested **[assumption: could break conversion]**.

---

## 7. Tests and evaluation

**[superseded, see change 6]** **pytest (`backend/tests`, 19 functions, one parametrised ×4 = 22 cases, matching the README; verified by running the suite during M1.0).** The suite uses the `fovea_test` database, the deterministic provider and a fresh seed for each test.
- `test_bakery.py`: deterministic quote, stock and slot effects, idempotent replay and conflict, rejection with no side effects (stock, budget, full slot, empty order), cancel restoring stock plus ownership, tenant isolation, past slot.
- `test_core.py`: the README example end to end, clarification without memory, confirmation binding (tampered or reused), expiry, timeout reconciliation, controller denials, budget stop, prompt injection, unverified allergen, redaction.
- `test_rag_memory.py`: filter applied before ranking, memory scope, expiry and withdrawal.
- **Gaps:** the HTTP routes themselves (FastAPI `TestClient` is never used), JWT and auth, staff-only enforcement, concurrent ordering or cancelling, the decline route, reflection capture and review, the eval runner, the Anthropic and Gemini adapters, the frontend (no tests, only `oxlint` + `tsc`).

**Evaluation (`eval/`).** 15 scenarios in `scenarios.py`: valid-order, insufficient-stock, budget-exceeded, slot-unavailable, missing-info, conflicting-preference, expired-memory, unverified-allergen, unauthorised-action, duplicate-order (replays the confirmation), timeout-after-commit, prompt-injection (naive mode), cross-user-memory, invalid-arguments (naive), correct-refusal (agent limit). Each trial runs `reset_and_seed` on `fovea_eval`, and results are written to the main DB. B0 is the form baseline: it applies to 8 scenarios and deliberately has no allergen-verification rule and no idempotent retry. Metrics are computed in `runner.metrics`. The CLI accepts `--provider`, but the API hard-codes `deterministic`. The README results table is **[from docs]**: I didn't run it.

---

## 8. Security, reliability, incomplete implementations

### Security (verified)
- **Strengths:** identity comes only from the JWT, and tool schemas carry no identity. Writes are deny-by-default and require confirmation. Tenant filters appear on every route and service. PBKDF2 (200k iterations) with constant-time compare. RAG filtering happens before ranking. Audit data is redacted.
- **Risks:**
  - The `jwt_secret` default `dev-only-change-me-…` is used silently if not configured (there is no startup check). HS256, 12-hour tokens, stored in localStorage, no revocation.
  - No rate limiting on login or chat. With a real LLM, the chat endpoint is an open way to run up provider costs.
  - Redaction applies only to `AuditEvent.data`. `ExecutionRun.request` and `ExecutionRun.messages` (the full conversation and tool results) are stored unredacted, and staff can read every run in the tenant.
  - `evaluation_results` has no tenant, and any authenticated user, customers included, can list and read every batch.
  - `Agent.status` isn't enforced, so a paused agent would still answer chats. `Tool.roles` is dead code. Customers can pick the research `condition` themselves (low impact).
  - `POST /orders/{id}/cancel` changes inventory and slot counters with no audit record. Staff stock and price edits are also unaudited.

### Reliability (verified in code, not run)
- **Lost-update race in `cancel_order`.** **[superseded, see change 3: fixed]** It reads inventory with a plain `db.get`, while `create_order` locks it with `FOR UPDATE`. A cancel running at the same time as an order can overwrite the order's decrement.
- **Duplicate verifier false positive.** Idempotency keys are per proposal, so two separate confirmed proposals for the same items and slot both commit. The verifier's 10-minute `request_hash` check then marks the second order `verification_failure` *after* it has been written, and nothing rolls it back or alerts anyone.
- **Stale runs.** Runs left in `awaiting_confirmation` never expire, and the confirmations table is never cleaned up. `/stats` excludes these runs indefinitely.
- **Synchronous evaluation.** `POST /evaluations` runs the whole batch inside the HTTP request: 15 scenarios × conditions × up to 5 trials, each re-seeding the eval DB.
- **Per-row queries.** `order_view` runs one query per item, and `availability` runs one per product.
- **Provider calls.** **[superseded, see change 7]** Anthropic: `max_retries=2`, 60 s timeout. Gemini: a single `httpx` call with a 60 s timeout. Agent runs execute inside the request thread, with no queue.

### Incomplete or prototype-only
C4 (LoRA) and C5 (DPO) are documented but don't exist. Embeddings are hashing-based. The project has one tenant UI, no agent creation, no user management, no document lifecycle, no order lifecycle beyond confirm and cancel, no ingredient consumption or production, and no slot generation (see §3).

---

## Feature matrix

| Feature | Status | Existing implementation | Missing capabilities |
|---|---|---|---|
| Agent loop | Done | `core/agent.py::run_agent`, 14 steps, C0–C3 switches | Async or queued execution, streaming, linked conversations |
| Controller checks | Done | `controller._evaluate`: budget, existence, schema, role, action, precheck, confirm | `Agent.status` enforcement, removing the unused `Tool.roles` |
| Confirmation binding | Done | SHA-256 hash, single use, user-bound, 10-minute TTL, locked row | Expiring or cleaning up stale confirmations and runs |
| Idempotent order write | Done | Unique (tenant, user, key), request hash, IntegrityError race handling | Deduplication across proposals (key is per proposal) |
| Timeout reconciliation | Partial | Reconcile by key, then retry once | Only triggered by the test hook; real timeouts are unhandled |
| Independent verifier | Done (orders) | `verifier.verify_order`: 9 checks **[corrected: 10 named checks; `budget` and `allergen_constraints` run only when the request states a budget or allergens to avoid. The verifier is unchanged since this snapshot]** | Cancel verification; a response to failures (alert or compensate) |
| Product catalogue | Partial | List, plus PATCH for price, active and allergen verification | Create or delete products, edit allergens, edit recipes |
| Finished-goods inventory **[superseded, see change 3]** | Partial | `inventory.on_hand`, locked decrement on order, restore on cancel (now also locked, M1.1), additions from completed production | Movement ledger, audited adjustments, reservations, low-stock alerts (lock on cancel: done) |
| Ingredient inventory **[superseded, see changes 4 and 5]** | Stub | Tables, recipe, PATCH stock, `ingredient_limit` shown in the UI | Consumption, production or baking runs, enforcement, reorder |
| Pickup slots | Partial | Capacity and booked counter, PATCH capacity, open-slot search | Slot creation or recurring generation (seed covers only 8 days), item-based capacity |
| Order lifecycle **[superseded, see change 2]** | Partial | confirmed → cancelled, staff view of all orders | Ready, collected or no-show statuses, modification, payment, notifications |
| Allergen safety | Done | Precheck plus verifier, `allergens_verified` flag | Workflow for staff to request allergen verification |
| Memory | Done | User-scoped CRUD, withdraw, expiry, scope | Agent-proposed memories with user approval, staff-sourced memories |
| RAG | Partial | Filter before ranking, pgvector, hashing embedding | Delete or edit documents, learned embeddings, relevance threshold |
| Reflections | Partial | Template candidates, staff review, 90-day validity | Capture for rejected tool calls, confirm failures and declines; editing |
| Audit trail | Partial | `AuditEvent` per stage, redacted | Redacting run messages, auditing staff and REST cancel actions |
| Auth / RBAC | Partial | JWT, PBKDF2, customer, staff and admin roles | Rate limiting, secret enforcement, revocation, user management |
| Agent config versioning | Done | Immutable versions with validated limits | Rollback or activation, creating new agents |
| Evaluation | Done (deterministic) | 15 scenarios, B0 and C0–C3, metrics, UI | Background jobs, tenant scoping, LLM provider from the UI |
| Tests **[superseded, see change 6]** | Partial | 22 pytest cases at service and core level | API-level, auth, concurrency, reflection and frontend tests |
| LLM providers | Done | Anthropic, Gemini, deterministic (and naive) | Model fallback, per-tenant budget or cost caps |

---

## Five most valuable operational improvements

1. **Rolling pickup-slot generation and slot management.** Add a service function and staff endpoint that create or extend slots (a recurring schedule), plus create and delete for single slots. Today the system stops taking orders 8 days after seeding, which is the most likely operational failure.
2. **Inventory movement ledger with locked, audited adjustments.** *(Partly addressed: the cancel lock was added in M1.1; the ledger and audit are still missing.)* Add one `inventory_movements` table written by `create_order`, `cancel_order` and staff PATCHes, with a reason and actor on each entry. Lock inventory with `FOR UPDATE` in `cancel_order`, and route `POST /orders/{id}/cancel` through the same audit path. This fixes the race and the missing audit trail in one change, and is the base any future production or ingredient work should build on, rather than a parallel system.
3. **Order lifecycle for the counter.** *(Partly addressed in A2: ready, collected and no-show statuses with staff transitions. No daily pickup list.)* Add ready, collected and no-show statuses with staff transitions (and slot or stock effects where they apply) in `services/bakery.py`, plus a daily pickup list on the Business page. Without these, staff cannot run a pickup day from the system.
4. **Housekeeping and background execution.** Add a periodic job to expire stale `awaiting_confirmation` runs and confirmations. Move `POST /evaluations`, and optionally agent runs, off the request thread. Call `reflection.capture` for confirm-time failures and runs with rejected tool calls, so the reflection loop actually receives failures.
5. **Production hardening of access and data.** Refuse to start with the default `JWT_SECRET`. Rate-limit `/auth/login` and `/agents/*/chat`. Enforce `Agent.status`. Add a tenant scope to `evaluation_results`. Redact `ExecutionRun.messages` and `request`. Add FastAPI `TestClient` tests for staff-only and tenant boundaries.
