# Fovea

**Authorised and verifiable execution by personalised AI agents.**

> **The model proposes. The controller authorises. The service executes. The verifier confirms.**

Fovea is a platform for AI agents that take real actions for users, built so that a language model can never authorise its own actions. Success is decided by independently verified database state, not by what the model says. The first reference agent is a **Bakery Ordering Agent** that takes pickup orders in plain language.

![Fovea architecture](docs/architecture.svg)

## Quick start

**Windows: double-click `start.bat`.** It starts the database in Docker, installs dependencies on the first run, applies migrations, loads demo data, starts the API and the website, and opens your browser. Run `reset-demo.bat` to reset the demo data.

**macOS / Linux:** `./start.sh`

Requirements: Docker Desktop (running), Python 3.11+, Node.js 20+.

Sign in at http://localhost:5173 (password `fovea-demo-123` for every account):

| Account | Role |
|---|---|
| `alice@example.com` | Customer with stored preferences (whole-wheat, ₹600 limit, Friday evening) |
| `bob@example.com` | Customer with a nut allergy |
| `staff@example.com` | Staff: configures agents, manages stock, runs evaluations, reviews reflections |

Try, as Alice on the **Order Desk**: *"Two whole-wheat loaves and six dinner rolls for Friday after 5 PM, within ₹300."* The viva demonstration script is in [DEMO.md](DEMO.md).

**Use a real LLM:** put `GEMINI_API_KEY=...` (free at aistudio.google.com) or `ANTHROPIC_API_KEY=...` in `backend/.env`. Without a key, Fovea runs a clearly labelled deterministic test provider.

## Status (A5, 17 December 2026)

### Completed and verified in the running application

| Area | What works |
|---|---|
| Sign-in and roles | Staff and customer sign-in; separate menus; customers see only their own orders, runs and memory; staff-only API endpoints return 403 for customers |
| Order Desk (Gemini) | Natural-language ordering with `gemini-3.5-flash-lite` function calling: preferences → products → availability → pickup slots → order slip. Prices in ₹ (Indian digit grouping); pickup times on the bakery clock |
| Controller, confirmation, verification | Seven deny-by-default checks per tool call; writes need customer confirmation (SHA-256-bound, single use, 10 min); idempotent write; independent verifier re-reads the saved order |
| Gemini safeguards | 8 calls/min and 150/day cap, one HTTP call per step, no automatic retries or provider switching. A 503/429 shows "Nothing was ordered", one manual Try again, and the failed message is not replayed |
| Order lifecycle (A2) | confirmed → ready → collected (or no-show); cancelling a confirmed order returns stock and frees the slot, with a confirmation dialog |
| Products and ingredients (A3) | Price and stock edits; ingredient add/remove; stock can never go negative (database constraints) |
| Production (A3) | Plan a task (uses nothing), complete it (deducts recipe ingredients and adds stock in one transaction, refused if short), cancel it |
| Monitoring and research pages | Execution monitor with full traces (provider, model, tool calls, decisions, tokens, cost); memory; evaluation (B0, C0–C3); reflections; versioned agent configuration |
| Design (A4) | Artisan bakery light theme and the original dark theme; responsive down to 390 px |

The deterministic provider is a **test provider, not an LLM**. The Order Desk shows a *Test mode · not an LLM* badge whenever it is active, Settings names it, and runs and evaluation batches record it as `deterministic`.

### Deferred (not implemented)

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
python -m app.seed && uvicorn app.main:app --reload        # API docs: http://localhost:8000/docs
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

## LLM providers

| `LLM_PROVIDER` | Provider |
|---|---|
| `anthropic` | Claude tool use (`claude-opus-5-5`) |
| `gemini` | Gemini function calling (`gemini-3.5-flash-lite`, set with `GEMINI_MODEL`) |
| `deterministic` | Rule-based **test provider (not an LLM)** that drives the same tool loop for offline demos and reproducible evaluation |
| `auto` (default) | Anthropic if its key is set, else Gemini, else deterministic |

The UI always shows which provider is active. Results from the deterministic provider are labelled as such and are not presented as LLM results.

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

134 tests, all on the deterministic provider (API keys are blanked in tests, so they never spend Gemini quota; Gemini failures are simulated). `-m eval_baseline` guards the evaluation outcomes and `-m migrations` the Alembic round trips. Covers business rules, idempotency, ownership, tenant isolation, retrieval permissions, memory expiry/withdrawal, the full spec example end to end, confirmation binding/expiry/reuse, timeout reconciliation, schema and permission rejections, execution budget, prompt injection, unverified allergens and log redaction.

## API

FastAPI serves interactive docs at http://localhost:8000/docs. Main routes: `/api/auth/login`, `/api/agents`, `/api/agents/{id}/chat`, `/api/confirmations`, `/api/memories`, `/api/products`, `/api/slots`, `/api/orders`, `/api/documents`, `/api/runs/{id}`, `/api/stats`, `/api/evaluations`, `/api/reflections`, `/api/settings`.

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
  tests/                   pytest suite (134 tests)
frontend/src/pages/        Overview (dashboard), Agents + Workspace (Order Desk), Business (bakery operations), Memory, Monitor, Evaluation, Settings
start.bat · start.sh       one-click launchers
```

## Limits

This is a research prototype. Passing these tests does not make it production-grade secure: there is no API rate limiting (only the Gemini call cap), the JWT is stored in localStorage, and the default embedding is a deterministic hashing embedding rather than a learned model. Gemini's free tier can return temporary 503 errors; Fovea fails safe (nothing is ordered) but does not retry automatically.
