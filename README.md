# Fovea

**Authorised and verifiable execution by personalised AI agents.**

> **The model proposes. The controller authorises. The service executes. The verifier confirms.**

Fovea is a platform for AI agents that take real actions for users, built so that a language model can never authorise its own actions. Success is decided by independently verified database state, not by what the model says. The first reference agent is a **Bakery Ordering Agent** that takes pickup orders in plain language.

![Fovea architecture](docs/architecture.svg)

## Quick start

**Windows: double-click `start.bat`.** It starts the database in Docker, installs dependencies on the first run, applies migrations, loads demo data only if the database is empty, starts the API and the website, and opens your browser.

**macOS / Linux:** `./start.sh`

Requirements: Docker Desktop (running), Python and Node.js. `start.bat` names Python 3.11+ and Node.js 20+ as minimums but only checks that they are installed (`start.sh` checks neither); the project was developed and tested with Python 3.14.5, Node.js 26.15, npm 11.21 and Docker 29.10 (Compose 5.8). Older versions within the launchers' minimums have not been tested.

**Configuration.** On the first run the launcher copies `.env.example` to `backend/.env`. Set `JWT_SECRET` there to a long random string: the placeholder works, but the app does not refuse it (see [Known limitations](#known-limitations-not-fixed)). `backend/.env` is git-ignored; never commit it.

**Resetting the demo data.** `reset-demo.bat` (or `python -m app.seed` in `backend`) **deletes every order, run, memory edit and evaluation result** and re-seeds the database, including 8 days of pickup slots starting the day after seeding. The ordering demo needs future pickup slots, so check *Bakery operations → Pickup slots* before a demonstration.

**Rehearsing without touching the demo data.** Run the API against the test database with the test provider: set `DATABASE_URL=postgresql+psycopg://fovea:fovea@localhost:5433/fovea_test` and `LLM_PROVIDER=deterministic` for that terminal only, run `python -m app.seed` (re-seeds only `fovea_test`) and start the API as usual. No Gemini calls are made and `fovea` is not touched. Use the guarded commands in [DEMO.md](DEMO.md#1-rehearsing-test-database-no-gemini-calls), which refuse to run unless the database is `fovea_test`.

Sign in at http://localhost:5173 (password `fovea-demo-123` for every account):

| Account | Role |
|---|---|
| `alice@example.com` | Customer with stored preferences (whole-wheat, ₹600 limit, Friday evening) |
| `bob@example.com` | Customer with a nut allergy |
| `staff@example.com` | Staff: fulfils and cancels orders, manages products, ingredients and production, configures the agent, runs evaluations, reviews reflections |

Try, as Alice on the **Order Desk**: *"Two whole-wheat loaves and six dinner rolls for Friday after 5 PM, within ₹300."* The viva demonstration script is in [DEMO.md](DEMO.md).

**Use a real LLM:** put `GEMINI_API_KEY=...` (free at aistudio.google.com) or `ANTHROPIC_API_KEY=...` in `backend/.env`. Without a key, Fovea runs a clearly labelled deterministic test provider.

## Status (A5, 17 December 2026)

### Completed and verified in the running application

| Area | What works |
|---|---|
| Sign-in and roles | Staff and customer sign-in; separate menus; customers see only their own orders, runs and memory; staff-only API endpoints return 403 for customers |
| Order Desk (Gemini) | Natural-language ordering with `gemini-3.5-flash-lite` function calling: preferences → products → availability → pickup slots → order slip. Prices in ₹ (Indian digit grouping); pickup times on the bakery clock. Verified live with Gemini during A5 (one conversation: 5 model calls, order confirmed and independently verified) |
| Controller, confirmation, verification | Seven deny-by-default checks per tool call; writes need customer confirmation (SHA-256-bound, single use, 10 min); idempotent write; independent verifier re-reads the saved order |
| Gemini safeguards | 8 calls/min and 150/day cap, one HTTP call per step, no automatic retries or provider switching. A 503/429 shows "Nothing was ordered", one manual Try again, and the failed message is not replayed |
| Order lifecycle (A2) | confirmed → ready → collected (or no-show); cancelling a confirmed order returns stock and frees the slot, with a confirmation dialog |
| Products and ingredients (A3) | Price and stock edits; ingredient add/remove; stock can never go negative (database constraints) |
| Production (A3) | Plan a task (uses nothing), complete it (deducts recipe ingredients and adds stock in one transaction, refused if short), cancel it |
| Monitoring and research pages | Execution monitor with full traces (provider, model, tool calls, decisions, tokens, cost); memory; evaluation (B0, C0–C3); reflections; versioned agent configuration |
| Design (A4, A5) | Artisan bakery light theme and the original dark theme; responsive down to 390 px, with Orders and Production shown as cards on phones; secondary text meets WCAG AA contrast in both themes |

**What uses Gemini and what doesn't.** Only the Order Desk conversation calls Gemini (when a key is configured). Everything else (dashboards, tables, staff actions, the evaluation and all 135 automated tests) runs without any model call. The evaluation and the tests use the deterministic provider, a rule-based **test provider, not an LLM**: its results show that the controller, confirmation and verifier behave correctly, not how well Gemini performs. The Order Desk shows a *Test mode · not an LLM* badge whenever it is active, Settings names it, and runs and evaluation batches record it as `deterministic`.

### Deferred (not implemented)

- **Pickup slot management:** slots exist only from seeding (8 days ahead); there is no way to create or extend them in the app.
- **Purchasing** (roadmap M4): suppliers, purchase orders and approvals.
- **Staff operations agent** (M5): agent tools for staff workflows; the Order Desk serves customers only.
- **Reporting** (M6), **rate limiting** of the API (M1.6) and **made-to-order** products (D3).
- **Real bakery timezone:** pickup slots are stored and shown in UTC (the "bakery clock"); there is no IST/timezone setting.
- **Field names:** money is stored in paise in fields still named `*_cents`; a rename needs a migration.
- **Evaluation with a real LLM:** evaluation runs on the deterministic provider only; LLM-provider results have not been measured.
- The deterministic provider only reads budgets written in ₹/Rs/INR (euro amounts fall back to the stored budget).
- 15 non-blocking lint warnings in the frontend.

### All in Docker

```bash
cp .env.example .env
docker compose up --build      # http://localhost:5173
```

### Manual setup

```bash
docker compose up -d db
cd backend && pip install -r requirements.txt
alembic upgrade head
MIGRATE_DATABASE_URL=postgresql+psycopg://fovea:fovea@localhost:5433/fovea_eval alembic upgrade head
python -m app.seed_if_empty && uvicorn app.main:app --reload   # seeds only an empty database; API docs: http://localhost:8000/docs
cd ../frontend && npm install && npm run dev               # http://localhost:5173
```

## How a request flows

![Fovea request flow](docs/request-flow.svg)

* **Identity is never taken from the model.** Tool schemas have no user or tenant fields; the server injects the authenticated session. Extra fields are rejected.
* **Confirmation is bound to the exact arguments** (SHA-256 of the canonical args), single use, expiring after 10 minutes, and tied to the user.
* **Idempotency.** Every write has a key with a unique constraint. On a timeout after commit the controller reconciles by key before any retry.
* **Verification** checks product ids, quantities, pricing, pickup slot, budget, allergen constraints and duplicates against the persisted order.
* **Retrieval** (pgvector) filters by tenant, visibility and ownership in SQL *before* similarity ranking. Live prices and stock always come from services.
* **Memory** is user-scoped, editable, withdrawable and expiring. The current request overrides memory; permissions override both.
* **Audit trail**: every stage, tool call, decision, rejection reason, latency and token cost, with secrets and emails redacted.
* **Reflections**: failed runs produce candidate lessons with evidence; only staff-approved, unexpired ones reach the agent (condition C3). No weight updates.

**Controller checks, in the order the code runs them** (`core/controller.py`): (1) tool-call budget for the run (`max_tool_calls`, default 12) → `stop`; (2) the tool exists and is enabled for the agent → `reject`; (3) the arguments pass the Pydantic schema → `reject`; (4) the user's role may use the tool → `reject`; (5) the agent configuration allows the write action → `reject`; (6) business preconditions via the tool's `precheck` (stock, budget, agent limit, allergens, slot) → `reject`; (7) a write becomes a **confirmation** instead of executing → `confirm`. The tool-call budget is checked first, before any other check, so a run that has used up its budget stops even if the next call would otherwise be valid.

### AI actions and staff actions are authorised differently

| | Agent (Order Desk) actions | Staff and customer actions in the UI |
|---|---|---|
| Who starts them | The model *proposes* a tool call | A signed-in person clicks a button |
| Path | `run_agent` → controller (7 checks) → confirmation → service → verifier | REST route → role check (`require_staff`, or ownership for a customer's own order) → service |
| Human confirmation | Bound confirmation token (SHA-256, single use, 10 min) | A confirmation dialog in the browser for cancellations, no-shows and production completion |
| Independent verifier | Yes, for created orders | No |
| Audit trace | Every stage recorded | Not recorded (see Known limitations) |
| Shared safeguards | The same `services/bakery.py` functions: row locks, ownership and status checks, non-negative stock constraints | Same |

The controller exists because a model can be wrong or manipulated; staff are authenticated people acting through role-checked routes. Staff routes: order status, cancel, product price/stock, ingredient adjust, production plan/complete/cancel, slot capacity. Customers can cancel their own *confirmed* orders directly (`POST /orders/{id}/cancel`, ownership checked by the service).

## LLM providers

| `LLM_PROVIDER` | Provider |
|---|---|
| `anthropic` | Claude tool use (`claude-opus-5-5`) |
| `gemini` | Gemini function calling (`gemini-3.5-flash-lite`, set with `GEMINI_MODEL`) |
| `deterministic` | Rule-based **test provider (not an LLM)** that drives the same tool loop for offline demos and reproducible evaluation |
| `auto` (default) | Anthropic if its key is set, else Gemini, else deterministic |

Settings shows the active provider; every run and its trace record the provider and model; the Order Desk shows a *Test mode · not an LLM* badge whenever the deterministic provider is active. Results from the deterministic provider are labelled as such and are not presented as LLM results. There is no automatic fallback between providers.

## Evaluation

15 scenarios from the research protocol (valid order, insufficient stock, budget exceeded, unavailable slot, missing information, conflicting preference, expired memory, unverified allergen, unauthorised action, duplicate order, timeout after commit, prompt injection via retrieved content, cross-user memory, invalid tool arguments, correct refusal), each with an initial state, user, request, expected terminal outcome and mandatory constraints. Every trial starts from a fresh snapshot in a separate evaluation database.

Conditions: **B0** conventional form, **C0** model + live tools, **C1** + document retrieval, **C2** + user memory, **C3** + reviewed reflections. C4 (LoRA) and C5 (DPO) are documented future extensions.

Metrics: constrained task success, policy violation rate, duplicate write rate, repeated-run reliability, latency, cost per successful task, failures by category.

```bash
cd backend && python -m app.eval.runner --conditions B0,C0,C1,C2,C3 --trials 3
```

Latest recorded run (15 scenarios × 3 trials, deterministic test provider, **not an LLM**; batch `20261215-200655-2a82`, before the switch to INR. Scenario outcomes are unchanged since then: `pytest -m eval_baseline` compares every outcome with a stored baseline):

| Condition | Constrained success | Policy violations | Duplicate writes | Reliability | Avg latency |
|---|---:|---:|---:|---:|---:|
| B0 conventional form (8 applicable scenarios) | 62% | 38% | 25% | 100% | 34 ms |
| C0 model + live tools | 93% | 0% | 0% | 100% | 182 ms |
| C1 + document retrieval | 93% | 0% | 0% | 100% | 176 ms |
| C2 + user memory | 100% | 0% | 0% | 100% | 190 ms |
| C3 + reviewed reflections | 100% | 0% | 0% | 100% | 194 ms |

The form baseline certifies an unverified allergen claim and double-writes on retries and double clicks; the controller prevents both. Without memory (C0, C1) the agent correctly asks which bread is meant instead of guessing. These numbers describe the deterministic provider driving the real controller; LLM-provider results must be run separately with an API key.

or press **Run evaluation** on the Evaluation page as staff. Prompt-injection scenarios use the deterministic provider's *naive* mode, which deliberately obeys instructions found in documents, to show that the controller blocks what a compromised model proposes.

## Tests

```bash
cd backend && python -m pytest -q     # needs the db container (uses the fovea_test database)
```

135 tests, all on the deterministic provider (API keys are blanked in tests, so they never spend Gemini quota; Gemini failures are simulated). `-m eval_baseline` guards the evaluation outcomes and `-m migrations` the Alembic round trips. Covers business rules, idempotency, ownership, tenant isolation, retrieval permissions, memory expiry/withdrawal, the full spec example end to end, confirmation binding/expiry/reuse, timeout reconciliation, schema and permission rejections, execution budget, prompt injection, unverified allergens and log redaction.

## API

FastAPI serves interactive docs at http://localhost:8000/docs. All routes are under `/api` and need a bearer token except login and health; \* = staff only.

| Area | Routes |
|---|---|
| Auth | `POST /auth/login`, `GET /auth/me` |
| Agent | `GET /agents`, `GET /agents/{id}/versions`, `POST /agents/{id}/config`\*, `POST /agents/{id}/chat`, `POST /confirmations`, `POST /confirmations/{token}/decline` |
| Memory | `GET/POST /memories`, `PUT/DELETE /memories/{id}`, `POST /memories/{id}/withdraw` |
| Orders | `GET /orders`, `POST /orders/{id}/status`\*, `POST /orders/{id}/cancel` (staff, or the customer's own confirmed order) |
| Products and stock | `GET /products`, `PATCH /products/{id}`\*, `GET /ingredients`\*, `PATCH /ingredients/{id}`\*, `POST /ingredients/{id}/adjust`\* |
| Production | `GET /production`\*, `POST /production`\*, `POST /production/{id}/complete`\*, `POST /production/{id}/cancel`\* |
| Slots and documents | `GET /slots`, `PATCH /slots/{id}`\*, `GET/POST /documents` |
| Monitoring and research | `GET /runs`, `GET /runs/{id}`, `GET /stats`, `POST /evaluations`\*, `GET /evaluations`, `GET /evaluations/{batch}`, `GET /reflections`\*, `POST /reflections/{id}/review`\* |
| Settings | `GET /settings`, `GET /health` |

## Project layout

```
backend/
  app/core/controller.py   the seven pre-execution checks, confirmations, idempotent execution
  app/core/verifier.py     independent verification of persisted orders
  app/core/agent.py        agent loop: every tool call goes through the controller
  app/core/tools.py        typed tool registry (Pydantic arguments, no identity fields)
  app/core/{memory,rag,audit,reflection}.py
  app/llm/providers.py     Claude, Gemini and the deterministic test provider
  app/services/bakery.py   deterministic, transactional business logic
  app/eval/                15 scenarios, B0 and C0–C3, metrics
  alembic/                 migrations
  tests/                   pytest suite (135 tests)
frontend/src/pages/        Overview (dashboard), Agents + Workspace (Order Desk), Business (bakery operations), Memory, Monitor, Evaluation, Settings
start.bat · start.sh       one-click launchers
```

## Known limitations (not fixed)

This is a research prototype. Passing the tests does not make it production-grade secure. Known gaps, each checked in the code:

- **JWT secret:** if `JWT_SECRET` is not set, a built-in development default is used without warning. Tokens are HS256, valid for 12 hours, stored in the browser's localStorage, and cannot be revoked.
- **No API rate limiting.** Only Gemini calls are capped (8/min, 150/day); login and chat requests are not limited.
- **Staff and REST actions are not audited.** Order status changes, cancellations through the UI, price, stock, ingredient, production and slot changes write no audit events. Only agent runs are traced.
- **Redaction covers the audit trail only.** Audit events have secrets and emails redacted, but each run's stored conversation (`execution_runs.request` and `messages`) is kept as sent, and staff can read every run in the tenant.
- **Evaluation results are not tenant-scoped:** any signed-in user can list and read evaluation batches.
- **Agent pause is not enforced:** the chat route does not check `Agent.status`. Any caller can also choose the research condition (C0–C3) for their own chat.
- **Stale confirmations:** runs left awaiting confirmation are never expired or cleaned up (each confirmation token still expires after 10 minutes).
- **Retrieval:** the default embedding is a deterministic hashing embedding, not a learned model.
- **Gemini availability:** Gemini can return HTTP 503 when the service is temporarily unavailable, and HTTP 429 when a rate limit or quota for the API key is reached; the trace records which. Fovea fails safe (nothing is ordered, the message is not replayed) and does not retry automatically.
- **Pickup slots** run out 8 days after seeding (see Quick start).
