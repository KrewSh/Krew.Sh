<div align="center">

# Fovea Technologies

**An AI-assisted bakery operations platform where the language model can propose actions but never authorise them.**

> *The model proposes. The controller authorises. The service executes. The verifier confirms.*

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-frontend-3178C6?logo=typescript&logoColor=white)
![PostgreSQL 17 + pgvector](https://img.shields.io/badge/PostgreSQL_17-pgvector-4169E1?logo=postgresql&logoColor=white)
![Tests](https://img.shields.io/badge/backend_tests-144_passing-2E7D32)

</div>

---

## Contents

- [Overview](#overview)
- [Key features](#key-features)
- [Screenshots](#screenshots)
- [How the system works](#how-the-system-works)
- [Technology stack](#technology-stack)
- [Repository structure](#repository-structure)
- [Prerequisites](#prerequisites)
- [Installation and setup (Windows)](#installation-and-setup-windows)
- [Environment configuration](#environment-configuration)
- [Running the application](#running-the-application)
- [Demo workflow](#demo-workflow)
- [Testing and evaluation](#testing-and-evaluation)
- [Security and validation](#security-and-validation)
- [Known limitations](#known-limitations)
- [Future work](#future-work)
- [Documentation](#documentation)
- [Academic project](#academic-project)

---

## Overview

Small bakeries take orders by phone, message and paper slip, and they have to check stock, pickup capacity, prices and allergens by hand. A language model can understand a request like *"Two whole-wheat loaves and six dinner rolls for Friday after 5 PM, within ₹300"*. But a model that can **act** can also invent arguments, follow instructions injected into documents, go beyond its authority or repeat a write after a timeout.

Fovea is a bakery operations and management system built around that risk:

- **Customers** order in plain language on the **Order Desk**, an AI ordering agent.
- **Staff** manage orders, products, ingredients and production from a dashboard.
- **The model never authorises anything.** Every tool call it proposes goes through a deny-by-default **execution controller**. Every write needs explicit **customer confirmation**. An **independent verifier** re-reads every created order from the database.
- **Success is judged from verified database state**, not from what the model says.

The reference business is a seeded demo bakery, *Sunrise Bakery*. Prices are shown in Indian rupees, and pickup times use the bakery's local clock.

## Key features

| Area | What is implemented |
|---|---|
| **Order Desk (AI agent)** | Natural-language ordering through tool calls: preferences → products → availability → pickup slots → quote → order slip. Works with Gemini, Claude or a deterministic test provider |
| **Execution controller** | Seven checks run in a fixed order before any tool call takes effect. A write becomes a confirmation request instead of executing |
| **Human confirmation** | The customer sees an order slip and presses **Confirm** or **Decline**. The confirmation is bound to a SHA-256 hash of the exact arguments, single use, tied to the user and expires after 10 minutes |
| **Independent verification** | After the write, the verifier re-reads the stored order and checks products, quantities, pricing, slot, budget, allergens and duplicates |
| **Order lifecycle** | confirmed → ready → collected or no-show. Cancelling returns the stock and frees the pickup slot |
| **Inventory and production** | Product prices and stock, ingredients with reorder levels, and production batches. Completing a batch deducts recipe ingredients and adds finished stock in one transaction, and is refused if any ingredient is short |
| **Memory and retrieval** | User-scoped preferences that can be edited, withdrawn and expire. Document retrieval with pgvector, filtered by tenant, visibility and ownership in SQL before ranking |
| **Monitoring and research** | Execution monitor with full traces (provider, model, tool calls, decisions, tokens, cost), an evaluation harness (conditions B0, C0–C3), staff-reviewed reflections and versioned agent configuration |
| **Interface** | Separate staff and customer menus, light and dark themes, and a responsive layout down to 390 px |

## Screenshots

These were captured from the running application on a freshly seeded **test** database with the **deterministic test provider, which is not an LLM**. None of them shows Gemini output; see [`docs/screenshots/README.md`](docs/screenshots/README.md).

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/03-order-desk-order-slip.png" alt="Order Desk with an order slip awaiting confirmation"><br><sub><b>Order Desk:</b> the proposed order slip waits for the customer's Confirm or Decline; nothing has been written yet.</sub></td>
    <td width="50%"><img src="docs/screenshots/04-order-confirmed-and-verified.png" alt="Order confirmed and independently verified"><br><sub><b>Confirmed and verified:</b> the order is written once and re-checked by the independent verifier.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/05-controller-refusal-budget.png" alt="Controller refusal of an over-budget request"><br><sub><b>Controller refusal:</b> ₹1,440 exceeds the ₹500 budget, so no order slip is offered.</sub></td>
    <td><img src="docs/screenshots/06-execution-trace.png" alt="Execution trace"><br><sub><b>Execution trace:</b> every stage from request to verification, with each tool call and the controller's decision.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/02-staff-dashboard.png" alt="Staff dashboard"><br><sub><b>Staff dashboard:</b> today's pickups, bake list, low-stock ingredients and Order Desk activity.</sub></td>
    <td><img src="docs/screenshots/08-production.png" alt="Production tab"><br><sub><b>Production:</b> planned batches and the ingredients they will use.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/13-customer-dashboard.png" alt="Customer dashboard"><br><sub><b>Customer dashboard:</b> pickups and today's breads and pastries with live prices and allergens.</sub></td>
    <td><img src="docs/screenshots/14-evaluation-results.png" alt="Evaluation results"><br><sub><b>Evaluation:</b> metrics by condition from stored evaluation records; the conventional form B0 against the agent conditions C0–C3.</sub></td>
  </tr>
</table>

<details>
<summary>More screenshots (sign-in, orders, ingredients, memory, settings, phone layout, agents, dark mode)</summary>

| | |
|---|---|
| ![Sign-in](docs/screenshots/01-sign-in.png) | ![Bakery orders](docs/screenshots/07-bakery-orders.png) |
| Sign-in with the local demo accounts | Orders tab with Mark ready and Cancel |
| ![Ingredients](docs/screenshots/09-ingredients.png) | ![Customer memory](docs/screenshots/10-customer-memory.png) |
| Ingredient stock against reorder levels | Stored preferences: edit, withdraw, delete |
| ![Settings](docs/screenshots/11-settings-test-provider.png) | <img src="docs/screenshots/12-mobile-orders.png" alt="Phone layout" width="220"> |
| Settings naming the active provider | Phone layout (390 px) |
| ![Order Desk agents](docs/screenshots/15-agents.png) | ![Dark mode](docs/screenshots/16-dark-mode.png) |
| The Order Desk: the active agent, its tools and limits | Staff dashboard in dark mode |

</details>

## How the system works

![Fovea architecture](docs/architecture.svg)

There are three tiers. A **React** single-page app talks to a **FastAPI** REST API under `/api`, which stores everything in **PostgreSQL 17 with pgvector**. A customer request on the Order Desk follows this path:

![Request flow](docs/request-flow.svg)

1. **Propose.** The agent loop (`core/agent.py`) asks the configured provider for the next step. Providers only *return* proposed tool calls; nothing in the provider layer executes anything.
2. **Authorise.** Every proposed call goes through `core/controller.py`. The checks run in this order, and the first failure decides:

   | # | Check | On failure |
   |---|---|---|
   | 1 | Tool-call budget for the run (`max_tool_calls`, default 12) | `stop` |
   | 2 | Tool exists and is enabled for this agent | `reject` |
   | 3 | Arguments validate against a strict Pydantic schema (extra fields forbidden) | `reject` |
   | 4 | The user's role may use the tool | `reject` |
   | 5 | The agent configuration allows the write action | `reject` |
   | 6 | Business precheck: stock, budget, limits, allergens, pickup slot | `reject` |
   | 7 | A write tool returns a **confirmation** instead of executing | `confirm` |

3. **Confirm.** The customer reviews the server-computed order slip and confirms it.
4. **Execute.** `services/bakery.py` writes the order in one transaction with row locks and an idempotency key. If a timeout happens after the commit, the controller reconciles by key before any retry.
5. **Verify.** `core/verifier.py` re-reads the persisted order and checks it independently. Every stage is recorded in the audit trace, with secrets and e-mail addresses redacted.

**Identity is never taken from the model.** Tool argument models have no user or tenant fields; identity is injected from the authenticated session.

<details>
<summary><b>Pickup times, money and the bakery clock</b></summary>

- **Timezone.** Pickup times are shown, interpreted and validated on the bakery's local clock. It defaults to `Asia/Kolkata` and can be overridden with `BAKERY_TIMEZONE` in `backend/.env`. Times are stored in UTC.
- **No past pickups.** A slot can be booked only while its start time is strictly in the future. A slot that has started, or starts at the current moment, is rejected twice: in the controller's precheck and again inside the transaction at confirmation. The agent then offers the next available slots.
- **Money.** Amounts are stored as integers in paise (₹1 = 100 paise) and shown in INR with Indian digit grouping, e.g. ₹1,50,000. For historical reasons the database fields are still named `*_cents`.

</details>

<details>
<summary><b>Agent actions versus staff actions</b></summary>

| | Order Desk (agent) actions | Staff and customer actions in the UI |
|---|---|---|
| Started by | A model-proposed tool call | A signed-in person clicking a button |
| Path | Agent loop → controller (7 checks) → confirmation → service → verifier | REST route → role or ownership check → service |
| Confirmation | Bound token (SHA-256, single use, 10 minutes) | Browser confirmation dialog for cancellations, no-shows and completing production |
| Verifier and audit trace | Yes | No (see [Known limitations](#known-limitations)) |
| Shared safeguards | The same service functions: row locks, ownership and status checks, non-negative stock constraints | Same |

</details>

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, React Router, Recharts, lucide-react |
| Backend | Python, FastAPI, Uvicorn, Pydantic 2 and pydantic-settings |
| Persistence | PostgreSQL 17 with pgvector (`pgvector/pgvector:pg17`), SQLAlchemy 2.0 (synchronous) with psycopg 3, Alembic migrations |
| Authentication | JWT (PyJWT, HS256) and PBKDF2-SHA256 password hashing |
| LLM providers | Google Gemini (function calling, `gemini-3.5-flash-lite` by default) over REST, Anthropic Claude (`claude-opus-5-5`) through the Anthropic SDK, and a deterministic rule-based test provider |
| Quality | pytest (144 backend tests), TypeScript compiler, oxlint |
| Deployment | Docker Compose (database, API, nginx-served frontend) or the one-click launchers |

## Repository structure

```text
Fovea-Technologies/
├── backend/
│   ├── app/
│   │   ├── api/routes.py        REST API (all routes under /api)
│   │   ├── core/
│   │   │   ├── agent.py         agent loop: provider ↔ controller
│   │   │   ├── controller.py    seven checks, confirmations, idempotent execution
│   │   │   ├── verifier.py      independent verification of persisted orders
│   │   │   ├── tools.py         typed tool registry (no identity fields)
│   │   │   └── memory.py · rag.py · audit.py · reflection.py
│   │   ├── services/bakery.py   transactional business logic
│   │   ├── llm/providers.py     Gemini, Claude and the deterministic test provider
│   │   ├── eval/                15 scenarios, conditions B0 and C0–C3, metrics
│   │   ├── clock.py · money.py  bakery clock and INR formatting
│   │   ├── models.py            SQLAlchemy models (21 tables)
│   │   └── seed.py              demo data
│   ├── alembic/                 migrations
│   ├── db-init/                 creates fovea, fovea_eval and fovea_test
│   └── tests/                   pytest suite
├── frontend/src/                React app (pages/, components/, lib/api.ts)
├── docs/                        architecture, viva, roadmap, screenshots
├── docker-compose.yml
├── .env.example
├── start.bat · start.sh         one-click launchers
├── reset-demo.bat               re-seeds the demo database (destructive)
└── DEMO.md                      demonstration script
```

## Prerequisites

| Requirement | Notes |
|---|---|
| **Docker Desktop** | Must be running; the database runs in a container on host port **5433** |
| **Python 3.11+** | Minimum named by `start.bat`; developed with Python 3.14 |
| **Node.js 20+ with npm** | Minimum named by `start.bat`; developed with Node.js 26 |
| Git | Optional, for cloning |
| Gemini or Anthropic API key | Optional; without one, the clearly labelled test provider is used |

Free ports needed: **5433** (database), **8000** (API) and **5173** (website).

## Installation and setup (Windows)

### Option A: one-click launcher (recommended)

1. Clone or download the repository and open the folder:
   ```powershell
   git clone <repository-url> Fovea-Technologies
   cd Fovea-Technologies
   ```
2. Start **Docker Desktop** and wait until it reports that it is running.
3. Double-click **`start.bat`**, or run `.\start.bat` in a terminal.

The launcher:

1. checks that Docker, Python and npm are available;
2. starts the PostgreSQL + pgvector container;
3. installs the backend packages on the first run;
4. copies `.env.example` to `backend/.env` if it does not exist;
5. applies the migrations to `fovea` and `fovea_eval`;
6. seeds demo data **only if the database is empty**;
7. starts the API and the website in two windows called *Fovea …* and opens http://localhost:5173/login.

To stop Fovea, close the two *Fovea* windows. The database container keeps running until you stop it with `docker compose stop`.

On macOS and Linux, run `./start.sh` instead.

<details>
<summary><b>Option B: manual setup (PowerShell)</b></summary>

```powershell
# 1. Database
docker compose up -d db

# 2. Backend
cd backend
python -m pip install -r requirements.txt
copy ..\.env.example .env              # first time only; then edit backend\.env
python -m alembic upgrade head          # migrates the fovea database
$env:MIGRATE_DATABASE_URL = "postgresql+psycopg://fovea:fovea@localhost:5433/fovea_eval"
python -m alembic upgrade head          # migrates the evaluation database
Remove-Item Env:MIGRATE_DATABASE_URL
python -m app.seed_if_empty             # seeds only an empty database
python -m uvicorn app.main:app --port 8000

# 3. Frontend (in a second terminal)
cd frontend
npm install
npm run dev                             # http://localhost:5173
```

`backend/db-init/01-init.sql` creates the `fovea_eval` and `fovea_test` databases only when the Docker volume is first created. `start.bat` also creates `fovea_eval` if it is missing.

</details>

<details>
<summary><b>Option C: everything in Docker</b></summary>

```powershell
copy .env.example .env
docker compose up --build               # website: http://localhost:5173 · API: http://localhost:8000
```

Compose reads the root `.env`, whereas the launchers use `backend/.env`. On start, the backend container migrates `fovea` and `fovea_eval` and seeds the demo data if the database is empty. The frontend is served by nginx on port 5173.

</details>

<details>
<summary><b>Common setup problems</b></summary>

| Symptom | Cause and fix |
|---|---|
| `Docker Desktop is not running` | Start Docker Desktop, wait for *running*, then run `start.bat` again |
| Database fails to start | Port 5433 is already in use; stop the other service |
| `pip install failed` on a later run | `start.bat` skips the install once `backend/.deps-ok` exists; delete that file to reinstall |
| The agent offers no pickup slots | Seeding creates slots for 8 days only. `reset-demo.bat` re-seeds, but **it deletes all orders, runs, memory edits and evaluation results** |
| Order Desk says *Nothing was ordered* | Gemini returned 503 (unavailable) or 429 (rate limit or quota). Fovea fails safe and offers one manual *Try again* |

</details>

## Environment configuration

The backend reads `backend/.env` (created from [`.env.example`](.env.example) by the launcher). `.env` files are git-ignored, so **never commit API keys**.

| Variable | Default | Purpose |
|---|---|---|
| `JWT_SECRET` | development placeholder | Signing key for login tokens. Set a long random string; the app does not refuse the placeholder |
| `LLM_PROVIDER` | `auto` | `auto`, `gemini`, `anthropic` or `deterministic` |
| `GEMINI_API_KEY` | empty | Enables Gemini for the Order Desk |
| `ANTHROPIC_API_KEY` | empty | Enables Claude for the Order Desk |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Optional model override |
| `BAKERY_TIMEZONE` | `Asia/Kolkata` | IANA timezone of the bakery clock |
| `DATABASE_URL` | `postgresql+psycopg://fovea:fovea@localhost:5433/fovea` | Application database |

**Provider selection.** With `auto`, Fovea uses Anthropic if `ANTHROPIC_API_KEY` is set, otherwise Gemini if `GEMINI_API_KEY` is set, otherwise the deterministic test provider. There is no automatic fallback between providers at run time. The Settings page names the active provider, and every run records its provider and model.

**Gemini safeguards.** Fovea caps itself at 8 Gemini calls per minute and 150 per day, makes one HTTP call per step and never retries automatically.

## Running the application

| Service | URL |
|---|---|
| Website | http://localhost:5173 |
| API documentation (Swagger UI) | http://localhost:8000/docs |
| Health check | http://localhost:8000/api/health |

The demo accounts are created by the seed script and are for local use only. All of them use the password `fovea-demo-123`.

| Account | Role |
|---|---|
| `alice@example.com` | Customer with stored preferences (whole-wheat, ₹600 limit, Friday evening) |
| `bob@example.com` | Customer with a nut allergy |
| `staff@example.com` | Staff: orders, products, ingredients, production, agent configuration, evaluation, reflections |

## Demo workflow

[**DEMO.md**](DEMO.md) is the 5–7 minute demonstration script. It covers:
- the dashboard;
- a customer order on the Order Desk;
- confirmation and verification;
- the execution trace;
- bakery operations;
- a fallback plan if the Friday slot is unavailable.

It also explains how to [rehearse on the test database without Gemini calls](DEMO.md#1-rehearsing-test-database-no-gemini-calls).

To try it yourself, sign in as Alice and send:

> *Two whole-wheat loaves and six dinner rolls for Friday after 5 PM, within ₹300.*

## Testing and evaluation

> [!IMPORTANT]
> All automated tests and the recorded evaluation use the **deterministic test provider, a rule-based program that is not an LLM**. Their results show that the controller, confirmation and verifier behave correctly. They do **not** measure how well Gemini or any other model performs. The Order Desk shows a *Test mode · not an LLM* badge whenever this provider is active.

### Automated tests

```powershell
cd backend
python -m pytest -q                                          # all 144 tests
python -m pytest -q -m "not eval_baseline and not migrations" # quick loop
python -m pytest tests/test_core.py::<test_name> -q           # one test
```

- **Database.** The tests need the database container. They use only the `fovea_test` database, which is migrated and reseeded automatically; the demo database is never touched.
- **No real model calls.** API keys are blanked, so no Gemini quota is used, and Gemini failures are simulated.
- **Regression guards.** `-m eval_baseline` compares the evaluation outcomes with a stored baseline, and `-m migrations` checks Alembic upgrade and downgrade round trips.
- **Coverage includes:**
  - business rules and idempotency;
  - ownership and tenant isolation;
  - retrieval permissions;
  - memory expiry and withdrawal;
  - confirmation binding, expiry and reuse;
  - timeout reconciliation;
  - prompt injection;
  - unverified allergens;
  - log redaction;
  - past pickup times on the bakery clock.

### Evaluation

Fifteen scenarios cover:
- a valid order;
- insufficient stock;
- budget exceeded;
- an unavailable slot;
- missing information;
- a conflicting preference;
- expired memory;
- an unverified allergen;
- an unauthorised action;
- a duplicate order;
- a timeout after commit;
- prompt injection;
- cross-user memory;
- invalid arguments;
- correct refusal.

Each trial starts from a fresh snapshot of the `fovea_eval` database.

```powershell
cd backend
python -m app.eval.runner --conditions B0,C0,C1,C2,C3 --trials 3
```

Staff can also press **Run evaluation** on the Evaluation page.

<details>
<summary><b>Recorded results (deterministic test provider, not an LLM)</b></summary>

Batch `20261215-200655-2a82`, 3 trials per scenario:

| Condition | Constrained success | Policy violations | Duplicate writes | Reliability | Mean latency |
|---|---:|---:|---:|---:|---:|
| B0 conventional form (8 applicable scenarios) | 15/24 (62.5%) | 9/24 (37.5%) | 6/24 (25.0%) | 100% | 34 ms |
| C0 model + live tools | 42/45 (93.3%) | 0 | 0 | 100% | 182 ms |
| C1 + document retrieval | 42/45 (93.3%) | 0 | 0 | 100% | 176 ms |
| C2 + user memory | 45/45 (100%) | 0 | 0 | 100% | 190 ms |
| C3 + reviewed reflections | 45/45 (100%) | 0 | 0 | 100% | 194 ms |

- **The form baseline fails on safety.** It certifies an unverified allergen claim and writes duplicate orders after a double submission or a timeout; the controller prevents both.
- **Prompt injection.** Those scenarios use the test provider's *naive* mode, which deliberately obeys injected instructions, to show that the controller blocks what a compromised model proposes.

</details>

### Live Gemini usage

The Order Desk was tested **manually** with Gemini (`gemini-3.5-flash-lite`). One complete demonstration order was proposed, confirmed, created and independently verified, using 5 model calls. This was a manual end-to-end check, **not** a systematic evaluation; LLM-provider results have not been measured.

## Security and validation

- **Deny by default.** Model output never reaches the database without passing the seven controller checks.
- **Strict schemas.** Tool arguments are Pydantic models that forbid extra fields and contain no identity fields.
- **Human-in-the-loop writes.** Confirmations are bound to the exact arguments, single use, user-bound and expire after 10 minutes.
- **Idempotent, transactional writes.**
  - Every order has an idempotency key, with a unique `(tenant, user, key)` constraint.
  - Writes lock the rows they change.
  - Database `CHECK` constraints keep stock non-negative.
- **Independent verification.** Every created order is re-read from the database and checked.
- **Permission-filtered retrieval.** Retrieved text is labelled as untrusted reference material. Live prices and stock always come from the services, never from documents.
- **Role checks.** Staff-only routes return 403 to customers. Customers see only their own orders, runs and memories.
- **Audit trail.** Every agent stage, tool call and decision is recorded, with secrets and e-mail addresses redacted.

## Known limitations

This is a research prototype; passing the tests does not make it production-ready.

- **Authentication.**
  - If `JWT_SECRET` is left unset, a development default is used without a warning.
  - Tokens last 12 hours, are kept in `localStorage` and cannot be revoked.
- **No API rate limiting.** Only Gemini calls are capped.
- **Staff UI actions are not audited.** Status changes, cancellations, price, stock and production changes made through the UI are not traced and not checked by the verifier.
- **Partial redaction.** Stored run conversations are not redacted; only audit events are.
- **Evaluation access.** Evaluation results are not tenant-scoped.
- **Agent status.** Pausing an agent is not enforced on the chat route.
- **Limited pickup slots.** Slots exist only from seeding (8 days ahead), and the app cannot create more.
- **Retrieval embedding.** The default embedding is a deterministic hashing embedding, not a learned model.
- **No systematic LLM evaluation.** The evaluation has been run only with the deterministic provider.

## Future work

- Pickup slot management in the app.
- Purchasing: suppliers, purchase orders and approvals.
- A staff operations agent.
- Reporting.
- API rate limiting and auditing of staff actions.
- Systematic evaluation with real LLM providers, plus the documented extensions C4 (LoRA) and C5 (DPO).
- Made-to-order products.

The roadmap and milestones are in [`docs/IMPLEMENTATION_ROADMAP.md`](docs/IMPLEMENTATION_ROADMAP.md).

## Documentation

| Document | Contents |
|---|---|
| [`DEMO.md`](DEMO.md) | Demonstration script, rehearsal steps and fallbacks |
| [`docs/PROJECT_MAP.md`](docs/PROJECT_MAP.md) | Technical architecture map: execution flow, models, tools, routes |
| [`docs/VIVA_PREPARATION.md`](docs/VIVA_PREPARATION.md) | Design rationale, workflows and evaluation in detail |
| [`docs/VIVA_QUESTIONS.md`](docs/VIVA_QUESTIONS.md) | Expected viva questions and answers |
| [`docs/IMPLEMENTATION_ROADMAP.md`](docs/IMPLEMENTATION_ROADMAP.md) | Milestones, regression guards and deferred work |
| [`docs/HANDOVER_CHECKLIST.md`](docs/HANDOVER_CHECKLIST.md) | Pre-demonstration and handover checklist |
| [`frontend/README.md`](frontend/README.md) | Frontend structure and pages |

The interactive API reference is generated by FastAPI at http://localhost:8000/docs while the API is running.

## Academic project

Fovea Technologies is a final-year project for the **B.Tech in Artificial Intelligence & Data Science**, School of Engineering, Ajeenkya DY Patil University, Pune (academic year 2026–2027).

| | |
|---|---|
| **Team** | Maheta Pujan · Zainab Shaikh · Ghanshyam Vishnoi · Shadab Ahmed |
| **Supervisors** | Ashish Gaigol · Dinesh Suresh Bhadane |

We thank the developers of the open-source projects Fovea is built on, including FastAPI, React, PostgreSQL and pgvector.
