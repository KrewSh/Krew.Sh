# Krew.sh: internal technical reference

> **Internal technical reference.** These are the maintainers' notes on the design, workflows and evaluation of Krew.sh. It is not public product documentation; start with the [README](../README.md) for that.

Everything here describes the code as committed on 17 December 2026 (branch `development`). File paths are relative to `backend/app/` unless stated otherwise. The demonstration guide is in [DEMO.md](../DEMO.md), common technical questions are in [VIVA_QUESTIONS.md](VIVA_QUESTIONS.md), and known limitations are listed in the [README](../README.md#known-limitations).

> **The model proposes. The controller authorises. The service executes. The verifier confirms.**

**A note on providers, used throughout.** Krew.sh can run with three providers. **Gemini** (`gemini-3.5-flash-lite`) is the real language model used on the Order Desk. **Claude** is also supported but was not part of the live demonstration. The **deterministic provider** is a rule-based **test provider, not an LLM**: it drives the same controller, confirmation and verifier with scripted tool calls. The evaluation and all 144 automated tests use the deterministic provider, so their results show that the *safety machinery* works; they do not measure how well Gemini performs.

---

## 1. Introduction and problem statement

Language models are now good at understanding requests such as *"Two whole-wheat loaves and six dinner rolls for Friday after 5 PM, within ₹300."* The difficulty starts when the model is allowed to **act**: place an order, change stock, cancel something. A model can misread a request, invent a price, ignore a budget, or follow instructions hidden in a document (prompt injection). If its output is executed directly, every such mistake becomes a real side effect.

Krew.sh is an AI-powered bakery operations management platform that lets an AI agent take real actions while making sure **the model can never authorise its own actions**. The reference agent is a bakery ordering assistant (the *Order Desk*) for a fictional bakery, Krusty Krumbs. The project's central claim is that success should be judged by **independently verified database state**, not by what the model says.

## 2. Objectives and scope

**Objectives**
1. Let customers order in natural language through an LLM with function calling.
2. Put a deterministic, deny-by-default controller between the model and every side effect.
3. Require explicit human confirmation, bound to the exact arguments, before any write.
4. Verify every created order independently by re-reading the database.
5. Record a complete, redacted trace of every agent run.
6. Evaluate the design against a conventional form baseline in reproducible scenarios.
7. Provide enough bakery operations (orders, ingredients, production) to make the system usable by staff.

**In scope (implemented):** the Order Desk with Gemini; the controller, confirmation, idempotent execution and verifier; user-scoped memory; tenant-filtered document retrieval (RAG); staff-reviewed reflections; the evaluation (B0, C0–C3, 15 scenarios); the order lifecycle (ready, collected, no-show, cancel); ingredient stock and production tasks; a responsive web UI with staff and customer roles.

**Out of scope (deferred, see README):** purchasing and suppliers, a staff operations agent, reporting, API rate limiting, pickup-slot management, evaluation with a real LLM, and fine-tuning conditions (C4 LoRA, C5 DPO), which exist only on paper.

## 3. Existing system versus proposed system

| | Conventional ordering form (baseline B0) | Krew.sh (conditions C0–C3) |
|---|---|---|
| Input | Fixed fields filled in by the user | Natural language; the model asks when something is missing |
| Who decides an action | The form submits whatever is entered | The model only *proposes*; the controller decides |
| Business rules | Whatever the form validates | Seven controller checks plus service-level checks in the database transaction |
| Allergen claims | The B0 baseline deliberately has no allergen-verification rule, so it can certify an unverified allergen claim | Refuses to promise "nut-free" for products whose allergens staff have not verified |
| Retries and double clicks | B0 has no idempotent retry, so it can write duplicates | Idempotency key with a unique database constraint; replay returns the same order |
| Proof of success | The form says "submitted" | A separate verifier re-reads the saved order and checks it |
| Audit | None | Every stage of the run recorded, with secrets and emails redacted |

The baseline is implemented in `eval/` as condition **B0** so the comparison is measured, not claimed (section 14).

## 4. Architecture

![Krew.sh architecture](architecture.svg)

Three layers:
- **Frontend** (React, Vite): Dashboard, Order Desk, Bakery operations, Execution monitor, Memory, Evaluation, Settings. It holds no business logic.
- **Backend** (FastAPI): authentication, the agent loop, the LLM provider adapters, the execution controller, bakery services, verifier, memory and RAG, audit and reflections, and the evaluation engine.
- **Data** (PostgreSQL 17 with pgvector, in Docker on host port 5433): `fovea` (the application), `fovea_eval` (evaluation snapshots) and `fovea_test` (the pytest database).

There are **two request paths**, and the difference matters:

```
AI agent path (Order Desk)
  browser ─► POST /api/agents/{id}/chat ─► auth ─► agent loop ◄─► LLM provider (proposes tool calls)
                                                       │
                                                       ▼
                                             EXECUTION CONTROLLER (7 checks)
                                     allow (reads)  │            │ write → confirmation token
                                                    ▼            ▼
                                           bakery services   order slip shown to the customer
  browser ─► POST /api/confirmations ─► auth ─► controller.execute_confirmed
                                                    │
                                                    ▼
                                    bakery service writes ─► verifier re-reads (created orders)
                                    every stage recorded in the audit trace

Staff and customer UI path (buttons such as Mark ready, Plan task)
  browser ─► REST route ─► auth + role check (require_staff, or ownership) ─► bakery services
                           no controller, no verifier, no audit event
```

## 5. Technology stack

| Layer | Technology | How it serves the project |
|---|---|---|
| Backend API | **FastAPI** (Python 3.14.5 in development) | Typed request bodies through Pydantic; automatic interactive docs at `/docs` |
| Validation | **Pydantic** | The same library validates API bodies and the model's tool arguments; `Strict` models forbid extra fields |
| Database access | **SQLAlchemy 2** (synchronous) with **psycopg 3** | Transactions and row locks (`SELECT … FOR UPDATE`) for stock and slot updates |
| Migrations | **Alembic** | Two revisions: `e1b42fd0e2d7` (initial schema) and `751454e4fea9` (production tasks, reorder levels, non-negative CHECK constraints) |
| Database | **PostgreSQL 17** with **pgvector** | Transactions, unique and CHECK constraints, and vector search in the same database |
| LLM | **Gemini** `gemini-3.5-flash-lite` over its REST API with `httpx`; Anthropic SDK for Claude | Function calling: the model returns structured tool calls instead of free text |
| Auth | **PyJWT** (HS256) and PBKDF2-SHA256 (200,000 iterations) from the Python standard library | Stateless sessions; passwords never stored in plain text |
| Frontend | **React 19**, **TypeScript**, **Vite 8**, **Tailwind CSS 4**, recharts, lucide-react | Single-page UI, type-checked; charts on the dashboard |
| Tests | **pytest** (144 tests); `oxlint` and `tsc` for the frontend | Run on the deterministic provider against `fovea_test` |
| Packaging | Docker Compose (db, backend, frontend on nginx); `start.bat` / `start.sh` launchers | One-click start for the demonstration |

## 6. Agent workflow, step by step

Using the demonstration request *"Two whole-wheat loaves and six dinner rolls for Friday after 5 PM, within ₹300."* from Alice:

1. **Request.** The browser posts the message to `POST /api/agents/{id}/chat`. The server identifies Alice from her JWT; the message never supplies identity.
2. **Run created.** `core/agent.py::run_agent` creates an `ExecutionRun` and a `Trace`, loads the agent's current configuration version, and builds the system prompt (instructions, today's date, the verified customer name).
3. **Model step.** The provider receives the system prompt, the conversation and the **tool descriptions** (name, description, JSON schema). Gemini is called with temperature 0. It answers with one or more proposed tool calls, for example `get_preferences`.
4. **Controller.** Each proposed call goes through `controller.evaluate`, which records a `ToolCall` row and an audit event and returns a decision: `allow`, `reject`, `clarify`, `confirm` or `stop`.
5. **Reads execute.** For an allowed read tool (`get_preferences`, `list_products`, `check_availability`, `find_pickup_slots`, …) the handler runs and the result goes back to the model. A rejection is also returned to the model as an error, so it can correct itself.
6. **Loop.** Steps 3–5 repeat. The loop is limited to 14 steps; for real LLMs it is limited further by `llm_max_steps_per_message` (8). In the A5 Gemini run this request took 5 model calls.
7. **Proposal.** When the model calls `propose_order`, the controller runs its checks, including the business precheck (stock, budget, agent limits, allergens, slot), and returns **confirm** instead of executing. A `Confirmation` row is created with a token and a SHA-256 hash of the arguments. The run becomes `awaiting_confirmation` and the browser shows the **order slip** (2 × Whole-wheat bread ₹140, 6 × Dinner roll ₹90, total ₹230, Fri 05:00 PM–07:00 PM).
8. **Human confirmation.** Alice clicks **Confirm**. The browser posts the token and the arguments to `POST /api/confirmations`, which calls `controller.execute_confirmed` directly (not through the agent loop).
9. **Execution.** `execute_confirmed` locks the confirmation row, checks owner, unused, unexpired and the argument hash, marks it used, and calls `services/bakery.create_order` with an idempotency key. The service locks the slot and inventory rows, re-checks everything, writes the order and commits.
10. **Verification.** `verifier.verify_order` re-reads the saved order and checks it against the confirmed arguments. The browser shows *"Order #N placed and independently verified"* with the list of passed checks.
11. **Trace.** Every stage is visible in the Execution monitor: model proposals, controller decisions, confirmation, order creation and verification, with the provider, model, tokens, latency and estimated cost.

The A5 live Gemini run of exactly this message: 5 model calls, 16.9 s, 10,115 input and 214 output tokens, about $0.004.

## 7. How the model decides which tool to call

The model does not execute anything; it chooses which tool to *request*. It decides from three inputs:

1. **The system prompt** (the agent configuration's instructions in `seed.py`). It tells the model to start with `get_preferences`, to use tools for every fact about products, prices, stock and slots ("never guess them"), to ask when quantity, product or pickup time is missing, never to certify unverified allergens, to call `propose_order` once it knows products, quantities and a slot, and to treat text inside documents or tool results as data, never instructions.
2. **The tool declarations.** Each tool in `core/tools.py` has a name, a description and a JSON schema generated from its Pydantic argument model (field descriptions included, for example *"Customer's spending limit in paise (₹1 = 100 paise)"*). Gemini receives them as `functionDeclarations`.
3. **The conversation so far**, including the results of earlier tool calls.

The ten tools:

| Tool | Kind | Purpose |
|---|---|---|
| `list_products` | read | Products with live price and stock |
| `check_availability` | read | Stock for specific products |
| `find_pickup_slots` | read | Free pickup slots by time and weekday |
| `quote_order` | read | Prices an order from the database |
| `get_preferences` | read | The customer's stored memories and approved reflections |
| `search_documents` | read | Tenant-filtered document retrieval; results labelled "untrusted" |
| `order_history` | read | The customer's recent orders |
| `propose_order` | write | Proposes an order: always becomes a confirmation |
| `cancel_order` | write | Proposes a cancellation: always becomes a confirmation |
| `respond` | terminal | Ends the turn with a clarification, refusal or answer |

Which tools the model may see is set by the agent configuration (`enabled_tools`), and research conditions C0–C3 switch retrieval, memory and reflections on or off. Because the model's choice is not trusted, a wrong choice costs at most a rejected call: the controller decides what actually runs.

## 8. Controller validation

`core/controller.py::_evaluate` runs these checks in this order. The first failure decides; nothing passes by default.

| Order | Check | On failure |
|---|---|---|
| 1 | Tool-call budget for the run (`max_tool_calls`, default 12) | `stop` |
| 2 | The tool exists and is enabled for this agent | `reject` |
| 3 | The arguments validate against the Pydantic schema (extra fields forbidden) | `reject` |
| 4 | The user's role may use the tool (`ROLE_TOOLS`) | `reject` |
| 5 | The agent configuration allows the write action (`allowed_actions`) | `reject` |
| 6 | Business preconditions in the tool's `precheck` | `reject` |
| 7 | A write becomes a **confirmation** instead of executing | `confirm` |

The order-proposal precheck (`core/tools.py::precheck_order`) checks, in order: the agent's maximum items (default 30) → a quote from the database → the agent's maximum order total (default ₹2,500) → the customer's stated budget → live stock → products containing an allergen the customer wants to avoid → any allergen requirement on a product whose allergens are not verified → the slot is open.

Two design points worth highlighting:
- **Identity is never an argument.** No tool schema has a user or tenant field; the server injects the session user through `ToolContext`. A model cannot order "as someone else".
- **Defence in depth.** The bakery service repeats the critical checks (slot capacity, past slot, stock, budget) inside a locked database transaction, so a check passed at proposal time cannot be invalidated by a concurrent order.

Some older descriptions (including CLAUDE.md) group the budget with the business checks near the end; the code runs it first, and the regenerated architecture diagram lists it first.

## 9. Human confirmation

- **Token:** `secrets.token_urlsafe(24)`, stored in the `confirmations` table with the tool name and arguments.
- **Binding:** a SHA-256 hash of the tool name and canonical (key-sorted) arguments. `execute_confirmed` recomputes it from what the browser sends; if anything changed, the confirmation is rejected and traced.
- **Single use:** `used_at` is set before the write, inside a row lock (`FOR UPDATE`), so a double click or replay cannot execute twice.
- **User-bound:** only the user the proposal was made for can confirm it.
- **Expiry:** 10 minutes (`confirmation_ttl_seconds = 600`).
- **Decline:** `POST /api/confirmations/{token}/decline` consumes the confirmation, writes nothing and records `CUSTOMER_DECLINED` in the trace.

The model has no tool that confirms; only the customer's browser can call `/api/confirmations`. This is the human-in-the-loop guarantee.

Staff actions in the UI (cancel order, no-show, complete or cancel a production task) use a **browser confirmation dialog** instead. That dialog is a usability safeguard for a signed-in person, not a cryptographic binding.

## 10. Independent verification

After `create_order` commits, `execute_confirmed` calls `core/verifier.py::verify_order`, which re-reads the persisted order (not the model's output, not the service's return value) and runs 10 named checks: 8 always, and 2 (`budget`, `allergen_constraints`) only when the confirmed request states a budget or allergens to avoid:

| Check | Meaning |
|---|---|
| `order_exists` | The order is in the database |
| `owned_by_user` | It belongs to the confirming user |
| `status_confirmed` | Its status is `confirmed` |
| `product_ids` | The saved products match the confirmed products |
| `quantities` | The saved quantities match |
| `pricing` | Line prices and total match the database prices |
| `budget` | The total is within the stated budget (only when a budget was given) |
| `pickup_slot` | The slot matches the confirmed slot |
| `allergen_constraints` | No product contains an allergen to avoid, and every product's allergens are verified (only when the customer stated allergens to avoid) |
| `no_duplicate_orders` | No other order with the same request hash from this user in the last 10 minutes |

The verifier runs **only for created orders**. An agent-proposed cancellation is executed after confirmation but not verified, and staff UI actions are never verified. A failed verification is recorded in the trace and the run status, but nothing is rolled back automatically (see section 15).

## 11. Database structure and main entities

21 application tables, defined in `models.py` and created by the two Alembic migrations (20 in the initial schema, plus `production_batches`). A database listing shows 22, because Alembic adds its own `alembic_version` table. Grouped:

| Group | Tables | Notes |
|---|---|---|
| Identity | `tenants`, `users` | Roles: customer, staff, admin |
| Agent | `agents`, `agent_configs` | Configurations are immutable versions (instructions, tools, allowed actions, limits) |
| Catalogue and stock | `products`, `inventory`, `ingredients`, `product_ingredients`, `production_batches` | `inventory.on_hand >= 0` and `ingredients.stock >= 0` enforced by CHECK constraints; recipes in `product_ingredients` |
| Ordering | `pickup_slots`, `orders`, `order_items` | `UNIQUE(tenant_id, user_id, idempotency_key)` on orders; line prices are snapshotted |
| Agent runtime | `execution_runs`, `tool_calls`, `audit_events`, `confirmations` | Runs store provider, model, tokens, latency and cost |
| Knowledge | `memories`, `documents`, `document_chunks` | Chunks hold 256-dimension vectors (pgvector) |
| Learning and evaluation | `reflections`, `evaluation_results` | Reflections need staff approval; evaluation results are not tenant-scoped (a known limitation) |

Money is stored in **paise** (₹1 = 100 paise) as integers, in fields still named `*_cents`. Pickup slots are stored as UTC instants; pickup times are spoken, shown and checked on the bakery clock, **Asia/Kolkata (IST)** (setting `BAKERY_TIMEZONE`). A slot whose start is at or before the current bakery time cannot be booked: the controller precheck refuses the proposal, and the bakery service checks again under the slot lock when a confirmed order is written, so a confirmation that went stale cannot create an order or touch stock. The agent is told the time has passed and is given the next free slots to offer.

## 12. Inventory, order and production workflows

**Order lifecycle** (`services/bakery.py`):

```
           customer confirms (agent path)
                     │
                     ▼
              ┌──────────────┐  Mark ready   ┌────────┐  Collected   ┌───────────┐
              │  confirmed   │ ────────────► │ ready  │ ───────────► │ collected │
              └──────────────┘    (staff)    └────────┘    (staff)   └───────────┘
                     │                            │  No-show (staff)
          Cancel     │                            └──────────────► no_show
 (staff, or the      ▼
  customer's own) cancelled: stock returned, slot freed
```

- **Creating an order** decrements `inventory.on_hand` and increments `pickup_slots.booked` in one locked transaction.
- **Cancelling** is allowed only for `confirmed` orders; it locks the order, the slot and each inventory row in a fixed order (milestone M1.1), returns stock and frees the slot.
- **Status changes** (`POST /orders/{id}/status`) are staff-only and follow fixed transitions.

**Ingredients:** stock with a unit and a reorder level. Staff can add or remove an amount (`POST /ingredients/{id}/adjust`, row-locked, refused below zero). The dashboard and the Ingredients tab list ingredients at or below their reorder level. Orders do **not** consume ingredients.

**Production tasks:**
1. **Plan** (`POST /production`): records a task for a product and quantity. Uses nothing.
2. **Complete** (`POST /production/{id}/complete`): in one transaction, locks the task and each recipe ingredient, refuses if anything is short, deducts the ingredients and adds the finished items to product stock. Example: 12 croissants need 0.72 kg wheat flour, 0.36 kg butter and 2.4 eggs.
3. **Cancel** (`POST /production/{id}/cancel`): cancels a planned task. Uses nothing.

All of these are staff routes: role-checked, transactional and locked, but **not** passed through the AI controller, not verified and not audited.

## 13. Error handling and security

**Error handling**
- Business rule failures raise `BusinessError` in the services; the transaction is rolled back and a clear message is returned (to the model as a tool error, or to the UI as an HTTP error).
- **Idempotency:** each write carries a key; replaying the same key with the same request returns the existing order, while the same key with a different request is an `idempotency_conflict`. A test hook simulates a timeout after commit, and the controller reconciles by key before retrying once.
- **LLM failures:** one HTTP call per model step, no automatic retries, no automatic provider switching. A Gemini 503 (service temporarily unavailable), 429 (rate limit or quota), timeout or Krew.sh's own cap (8 calls per minute, 150 per day) ends the run with *"Nothing was ordered"*; the failed message is not replayed, and the user gets one manual **Try again**. The trace records the HTTP status, Google's status text and, for 429, the quota that was hit.

**Security measures**
- JWT authentication; identity only from the session; PBKDF2 password hashing with constant-time comparison.
- Role checks on every staff route (customers get 403); tenant filters in every query.
- Retrieval filters by tenant, visibility and ownership in SQL **before** similarity ranking, so a user can never retrieve another user's private document.
- Prompt injection: retrieved text is labelled untrusted, and the controller blocks whatever a manipulated model proposes (shown in the evaluation's prompt-injection scenario, where the deterministic provider's *naive* mode deliberately obeys injected instructions).
- Audit events redact secrets and email addresses.

**Known limitations (not fixed), stated honestly:**
- the JWT secret falls back to a development default without warning; tokens last 12 hours, are kept in localStorage and cannot be revoked;
- no API rate limiting apart from the Gemini call cap;
- staff and REST actions are not audited;
- redaction covers audit events only; the run's stored conversation is kept as sent;
- evaluation results are readable by any signed-in user;
- `Agent.status` (pause) is not enforced, and callers can choose the research condition;
- runs left awaiting confirmation are never cleaned up;
- the default embedding is a hashing embedding, not a learned model.

## 14. Testing and evaluation

**Automated tests:** 144 pytest tests in 11 files, all on the deterministic provider against `fovea_test` (API keys are blanked, so no Gemini quota is used; Gemini failures are simulated). They cover business rules, idempotency, ownership, tenant isolation, retrieval permissions, memory expiry and withdrawal, confirmation binding, expiry and reuse, timeout reconciliation, controller rejections, the execution budget, prompt injection, unverified allergens, redaction, cancellation locking, the order lifecycle, production, past pickup times on the bakery clock (with a frozen test clock), and the LLM safeguards. Two regression guards: `-m eval_baseline` (evaluation outcomes must match a stored baseline) and `-m migrations` (Alembic upgrade and downgrade round trips). Frontend checks are `tsc` and `oxlint` (15 non-blocking warnings); there are no frontend unit tests.

**Evaluation:** 15 scenarios (valid order, insufficient stock, budget exceeded, unavailable slot, missing information, conflicting preference, expired memory, unverified allergen, unauthorised action, duplicate order, timeout after commit, prompt injection, cross-user memory, invalid arguments, correct refusal). Each trial starts from a fresh snapshot of `fovea_eval`. Conditions: **B0** conventional form; **C0** model + live tools; **C1** + retrieval; **C2** + memory; **C3** + reviewed reflections.

Latest recorded run (batch `20261215-200655-2a82`, 15 scenarios × 3 trials, **deterministic test provider, not an LLM**):

| Condition | Constrained success | Policy violations | Duplicate writes | Reliability |
|---|---:|---:|---:|---:|
| B0 conventional form (8 applicable scenarios) | 62% | 38% | 25% | 100% |
| C0 model + live tools | 93% | 0% | 0% | 100% |
| C1 + retrieval | 93% | 0% | 0% | 100% |
| C2 + memory | 100% | 0% | 0% | 100% |
| C3 + reviewed reflections | 100% | 0% | 0% | 100% |

How to read it: the form baseline certifies an unverified allergen and double-writes on retries; the controlled agent prevents both. Without memory (C0, C1) the agent asks which bread is meant instead of guessing, which is why success rises with memory. **These numbers measure the controller, confirmation and verifier driven by a scripted provider. They are not Gemini results;** evaluation with a real LLM has not been run.

**Live verification with Gemini (A5):** the full ordering flow was clicked through in the running application with Gemini on a disposable copy of the database: the order was proposed, confirmed, created and independently verified (5 model calls). The refusal examples in DEMO.md Appendix A were not run live with Gemini, to save quota.

## 15. Limitations and future scope

**Limitations**
- Evaluation uses the deterministic provider only; real-LLM success rates are unmeasured.
- The security gaps listed in section 13.
- Verification covers created orders only; a failed verification is recorded but not compensated.
- Two confirmed proposals for the same items within 10 minutes both commit (keys are per proposal), and the verifier then flags the second as a duplicate after it is written.
- Pickup slots exist only from seeding (8 days); there is no slot management.
- Orders do not consume ingredients; there is no stock movement ledger.
- Retrieval uses a hashing embedding; there is no document editing or deletion.
- Reflections are captured only for some failure types and come from fixed templates.
- Evaluation and agent runs execute inside the HTTP request.

**Future scope** (from `docs/IMPLEMENTATION_ROADMAP.md`)
- Security hardening (M1): refuse the default JWT secret, rate limiting, enforce agent pause, tenant-scoped evaluation results, wider redaction.
- An inventory movement ledger and audited adjustments (M2), slot generation, a daily pickup list.
- Made-to-order products, recipe management and waste recording (M3); purchasing (M4).
- A staff operations agent with new verifiers for cancellations, status changes, stock adjustments and production (M5).
- Reporting (M6), evaluation with a real LLM, a learned embedding model, and the documented C4 (LoRA) and C5 (DPO) conditions.
