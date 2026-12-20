<div align="center">

# Krew.sh

**An AI-assisted bakery operations platform where the language model can propose actions but never authorise them.**

> *The model proposes. The controller authorises. The service executes. The verifier confirms.*

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-frontend-3178C6?logo=typescript&logoColor=white)
![PostgreSQL 17 + pgvector](https://img.shields.io/badge/PostgreSQL_17-pgvector-4169E1?logo=postgresql&logoColor=white)
![Tests](https://img.shields.io/badge/backend_tests-144_passing-2E7D32)

Co-developed by **Shadab Ahmed** and **Vibhor Joshi**

</div>

![Order Desk with an order slip waiting for the customer's confirmation](docs/screenshots/03-order-desk-order-slip.png)

## Contents

- [Overview](#overview)
- [Key features](#key-features)
- [Screenshots](#screenshots)
- [Architecture and workflow](#architecture-and-workflow)
- [Safety architecture](#safety-architecture)
- [Technology stack](#technology-stack)
- [Testing and evaluation](#testing-and-evaluation)
- [Getting started](#getting-started)
- [Demo accounts and usage](#demo-accounts-and-usage)
- [Project background and contributors](#project-background-and-contributors)
- [Known limitations](#known-limitations)
- [Future improvements](#future-improvements)
- [Documentation](#documentation)

## Overview

**The problem.** Small bakeries take orders by phone, message and paper slip, then check stock, pickup capacity, prices and allergens by hand. A language model can understand *"Two whole-wheat loaves and six dinner rolls for Friday after 5 PM, within ₹300"*, but a model that can **act** can also invent arguments, obey instructions hidden in documents, exceed its authority or repeat a write after a timeout.

**The approach.** Krew.sh combines day-to-day bakery operations with an AI ordering agent that has no authority of its own:

- **Customers** order in plain language on the **Order Desk** and confirm every order themselves.
- **Staff** manage orders, products, ingredients and production from a dashboard.
- **Success is judged from verified database state**, not from what the model says.

The app ships with a seeded demo bakery, *Krusty Krumbs*. Prices are in Indian rupees, and pickup times follow the bakery's local clock.

## Key features

| Area | What it does |
|---|---|
| **AI Order Desk** | Turns a plain-language request into an order slip through typed tool calls: preferences, products, availability, pickup slots and pricing |
| **Execution controller** | Runs seven deny-by-default checks on every tool call the model proposes |
| **Human confirmation** | Nothing is ordered until the customer presses **Confirm** on the order slip |
| **Independent verification** | Re-reads each order the agent creates and checks products, quantities, pricing, slot, budget, allergens and duplicates |
| **Order fulfilment** | Moves orders from confirmed to ready to collected or no-show. Cancelling returns the stock and frees the pickup slot |
| **Inventory and production** | Tracks product stock, ingredients and reorder levels. Completing a batch deducts recipe ingredients and adds finished stock in one transaction |
| **Memory and retrieval** | Stores preferences that customers can edit, withdraw or delete. Searches documents with pgvector, filtered by permission before ranking |
| **Execution monitor** | Shows the full trace of each agent run: provider, tool calls, decisions, tokens and estimated cost |
| **Evaluation harness** | Runs 15 scenarios across five conditions, including a conventional order form as the baseline |
| **Interface** | Separate staff and customer views, light and dark themes, and a responsive layout |

## Screenshots

Captured from the running app on a test database with the **deterministic test provider, which is not an LLM**. None of them shows Gemini output. See the [screenshot notes](docs/screenshots/README.md).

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

## Architecture and workflow

![Krew.sh architecture](docs/architecture.svg)

A **React** single-page app talks to a **FastAPI** REST API, which stores everything in **PostgreSQL 17 with pgvector**. An order placed through the Order Desk follows this path:

![Request flow](docs/request-flow.svg)

1. **Propose.** The agent loop ([`agent.py`](backend/app/core/agent.py)) asks the provider for the next step. Providers only return proposed tool calls; they execute nothing.
2. **Authorise.** The controller ([`controller.py`](backend/app/core/controller.py)) checks every proposed call. A write becomes a confirmation request instead of running.
3. **Confirm.** The customer reviews an order slip computed by the server, then confirms or declines it.
4. **Execute.** The bakery service ([`bakery.py`](backend/app/services/bakery.py)) writes the order in one transaction with row locks and an idempotency key.
5. **Verify.** The verifier ([`verifier.py`](backend/app/core/verifier.py)) independently re-reads the saved order and checks it against the request.

<details>
<summary><b>Repository structure</b></summary>

```text
Krew.Sh/
├── backend/
│   ├── app/
│   │   ├── api/routes.py        REST API (all routes under /api)
│   │   ├── core/                agent loop, controller, verifier, tools, memory, retrieval, audit
│   │   ├── services/bakery.py   transactional business logic
│   │   ├── llm/providers.py     Gemini, Claude and the deterministic test provider
│   │   ├── eval/                scenarios, conditions and metrics
│   │   ├── models.py            SQLAlchemy models
│   │   └── seed.py              demo data
│   ├── alembic/                 database migrations
│   ├── db-init/                 creates the evaluation and test databases
│   └── tests/                   pytest suite
├── frontend/src/                React app (pages, components, API client)
├── docs/                        architecture, roadmap and screenshots
├── docker-compose.yml
├── .env.example
├── start.bat · start.sh         one-step launchers
└── reset-demo.bat               re-seeds the demo database (deletes existing data)
```

</details>

## Safety architecture

### Seven controller checks

The checks run in this order, and the first failure decides the outcome:

| # | Check | On failure |
|---|---|---|
| 1 | The run is within its tool-call budget (12 by default) | Stop |
| 2 | The tool exists and is enabled for this agent | Reject |
| 3 | The arguments match a strict schema, with no extra fields | Reject |
| 4 | The user's role may use the tool | Reject |
| 5 | The agent's configuration allows the write | Reject |
| 6 | Business rules pass: stock, budget, limits, allergens and pickup slot | Reject |
| 7 | The tool only reads data | Ask the customer to confirm |

### Human confirmation

Each confirmation is tied to the signed-in user and to a SHA-256 hash of the exact arguments. It works once and expires after 10 minutes. Stock, budget and pickup time are checked again when the order is written, so an outdated confirmation cannot create an invalid order.

### Other safeguards

- **Identity never comes from the model.** Tool arguments have no user or tenant fields; identity comes from the authenticated session.
- **No duplicate orders.** Idempotency keys are unique per user. If a timeout follows a commit, the controller looks the order up by key before any retry.
- **No overselling.** Orders lock the stock and slot rows they change, and database constraints keep stock from going negative.
- **Retrieved text is untrusted.** Live prices and stock come from the services, never from documents.
- **Audit trail.** Every agent stage and decision is recorded, with secrets and email addresses redacted from audit events.
- **Gemini limits.** The app caps itself at 8 calls per minute and 150 per day, and never retries a failed call automatically.

These checks cover actions the **agent** proposes. Actions staff take in the interface use role checks and the same transactional services, but not the controller, verifier or audit trace.

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, React Router, Recharts |
| Backend | Python, FastAPI, Pydantic 2, SQLAlchemy 2.0, Alembic |
| Database | PostgreSQL 17 with pgvector |
| Authentication | JWT and PBKDF2-SHA256 password hashing |
| LLM providers | Google Gemini and Anthropic Claude, plus a deterministic rule-based provider for testing |
| Quality | pytest, TypeScript compiler, oxlint |
| Local environment | Docker Compose and launcher scripts |

## Testing and evaluation

Three kinds of evidence support this project, and they show different things:

| Evidence | Provider | What it shows |
|---|---|---|
| **144 automated backend tests** | Deterministic, not an LLM | The business logic, controller, confirmations and verifier behave as specified |
| **15-scenario evaluation** | Deterministic, not an LLM | How the safety layers compare with a conventional order form |
| **Live demonstration** | Gemini (`gemini-3.5-flash-lite`) | One complete order was proposed, confirmed, saved and verified in a manual end-to-end run |

> [!IMPORTANT]
> The tests and evaluation do **not** measure how well Gemini or any other model performs. Claude is supported in the code but was not part of the live demonstration.

### Automated tests

Start the database first (see [Getting started](#getting-started)). The tests use only the `fovea_test` database and never call a real model.

```powershell
cd backend
python -m pytest -q                                            # all 144 tests
python -m pytest -q -m "not eval_baseline and not migrations"  # quicker run
```

They cover idempotency, concurrent requests, tenant isolation, retrieval permissions, confirmation expiry and reuse, timeout recovery, prompt injection, allergens, past pickup times, Gemini failure handling and migration round trips.

### Scenario evaluation

The scenarios include insufficient stock, exceeded budgets, unverified allergens, unauthorised actions, duplicate orders, timeouts after a commit and prompt injection. Each trial starts from a fresh snapshot of a separate database.

```powershell
cd backend
python -m app.eval.runner --conditions B0,C0,C1,C2,C3 --trials 3
```

<details>
<summary><b>Recorded results (deterministic provider, not an LLM)</b></summary>

Run on 15 December 2026, with 3 trials per scenario:

| Condition | Constrained success | Policy violations | Duplicate writes | Reliability | Mean latency |
|---|---:|---:|---:|---:|---:|
| B0 conventional form (8 applicable scenarios) | 15/24 (62.5%) | 9/24 (37.5%) | 6/24 (25.0%) | 100% | 34 ms |
| C0 model + live tools | 42/45 (93.3%) | 0 | 0 | 100% | 182 ms |
| C1 + document retrieval | 42/45 (93.3%) | 0 | 0 | 100% | 176 ms |
| C2 + user memory | 45/45 (100%) | 0 | 0 | 100% | 190 ms |
| C3 + reviewed reflections | 45/45 (100%) | 0 | 0 | 100% | 194 ms |

The form baseline accepts an unverified allergen claim and writes duplicate orders after a double submission or a timeout. In the prompt-injection scenario, the test provider deliberately obeys the injected instructions to show that the controller still blocks them.

</details>

## Getting started

### Prerequisites

- **Docker Desktop**, running
- **Python 3.11+**
- **Node.js 20+** with npm
- Free ports **5433** (database), **8000** (API) and **5173** (website)
- Optional: a Gemini or Anthropic API key. Without one, the app uses the labelled test provider

### Quick start

**Windows**

```powershell
git clone https://github.com/KrewSh/Krew.Sh.git
cd Krew.Sh
.\start.bat
```

**macOS or Linux**

```bash
git clone https://github.com/KrewSh/Krew.Sh.git
cd Krew.Sh
bash start.sh
```

The launcher starts the database, installs dependencies, creates `backend/.env`, applies migrations, adds demo data if the database is empty, and opens http://localhost:5173/login.

On Windows, stop the app by closing the two *Krew.sh* windows; elsewhere, press Ctrl+C. Run `docker compose stop` to stop the database.

<details>
<summary><b>Manual setup (PowerShell)</b></summary>

```powershell
# 1. Database
docker compose up -d db

# 2. Backend
cd backend
python -m pip install -r requirements.txt
copy ..\.env.example .env                # first time only
python -m alembic upgrade head
$env:MIGRATE_DATABASE_URL = "postgresql+psycopg://fovea:fovea@localhost:5433/fovea_eval"
python -m alembic upgrade head           # evaluation database
Remove-Item Env:MIGRATE_DATABASE_URL
python -m app.seed_if_empty              # adds demo data only to an empty database
python -m uvicorn app.main:app --port 8000

# 3. Frontend (second terminal, from the repository root)
cd frontend
npm install
npm run dev                              # http://localhost:5173
```

</details>

<details>
<summary><b>Everything in Docker</b></summary>

```powershell
copy .env.example .env
docker compose up --build
```

Docker Compose reads the `.env` file in the repository root, whereas the launchers use `backend/.env`.

</details>

<details>
<summary><b>Common setup problems</b></summary>

| Symptom | Cause and fix |
|---|---|
| `Docker Desktop is not running` | Start Docker Desktop, wait for *running*, then run `start.bat` again |
| Database fails to start | Port 5433 is already in use; stop the other service |
| `pip install failed` on a later run | `start.bat` skips the install once `backend/.deps-ok` exists; delete that file to reinstall |
| The agent offers no pickup slots | Seeding creates slots for 8 days only. `reset-demo.bat` re-seeds, but **it deletes all orders, runs, memory edits and evaluation results** |
| Order Desk says *Nothing was ordered* | Gemini returned 503 (unavailable) or 429 (rate limit or quota). Krew.sh fails safe and offers one manual *Try again* |

</details>

### Configuration

Settings are read from `backend/.env`, based on [`.env.example`](.env.example).

| Variable | Default | Purpose |
|---|---|---|
| `JWT_SECRET` | Development placeholder | Signs login tokens. **Replace it with a long random value** |
| `LLM_PROVIDER` | `auto` | `auto`, `gemini`, `anthropic` or `deterministic` |
| `GEMINI_API_KEY` | Empty | Enables Gemini |
| `ANTHROPIC_API_KEY` | Empty | Enables Claude |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Overrides the Gemini model |
| `BAKERY_TIMEZONE` | `Asia/Kolkata` | Sets the bakery's clock |

With `auto`, the app uses Claude if its key is set, then Gemini, then the test provider. It doesn't switch providers after a failure.

> **About the name `fovea`.** Databases, credentials, browser storage keys and `FOVEA_*` variables keep the prototype's internal name so that existing setups continue to work.

## Demo accounts and usage

| Account | Role |
|---|---|
| `alice@example.com` | Customer with saved preferences and a ₹600 limit |
| `bob@example.com` | Customer with a nut allergy |
| `staff@example.com` | Staff |

The sign-in page shows the shared demo password.

> [!WARNING]
> **Run this setup on your own machine only.** The demo password, database credentials and default `JWT_SECRET` are public in this repository. Before exposing the app to a network, replace all three and remove the demo accounts. Never commit a `.env` file or an API key.

1. Sign in as Alice, open the **Order Desk** and send: *Two whole-wheat loaves and six dinner rolls for Friday after 5 PM, within ₹300.*
2. Review the order slip and press **Confirm**.
3. Open the full trace to see each proposal, decision and verification check.
4. Sign in as staff to fulfil the order and manage ingredients and production.

[DEMO.md](DEMO.md) has a full walkthrough. The API reference is at http://localhost:8000/docs while the app is running.

## Project background and contributors

Krew.sh is an independently evolved product, co-developed by Shadab Ahmed and Vibhor Joshi. It began as Vibhor's prototype of a platform for AI agents that take verifiable actions, with bakery ordering as its first example. Shadab took it forward, shifting the focus from the agent itself to running a bakery, and expanded it into the current product.

| Contributor | Contributions |
|---|---|
| **[Shadab Ahmed](https://github.com/KrewSh)** | Order fulfilment, ingredient inventory and production planning; safer cancellation and pickup-time validation; Gemini request limits and failure handling; expansion of the test suite from 22 to 144 tests, with an evaluation regression baseline; bakery redesign, Krew.sh branding and documentation |
| **Vibhor Joshi** | The initial prototype, including the agent loop, controller, verifier, model integrations, evaluation harness and first web app; later UI polish and screenshots |

Krew.sh builds on open-source projects including FastAPI, React, PostgreSQL and pgvector. Photos come from Unsplash; see the [photo credits](frontend/public/photos/CREDITS.md).

## Known limitations

Krew.sh is a working prototype and is not ready for production.

- **Authentication.** The app doesn't refuse the default `JWT_SECRET`. Login tokens last 12 hours, are kept in `localStorage` and cannot be revoked.
- **Rate limiting.** Only Gemini calls are limited, not the API itself.
- **Staff actions.** Changes made in the staff interface are not recorded in the audit trace or checked by the verifier.
- **Redaction.** Audit events are redacted, but stored conversations are not.
- **Tenant scope.** Evaluation results are not separated by tenant.
- **Agent status.** Pausing an agent doesn't block its chat route.
- **Pickup slots.** Demo data creates slots for 8 days, and the app cannot add more.
- **Document search.** The default embedding is a deterministic hash, not a learned model.
- **LLM performance.** No systematic evaluation has been run with a real model.

## Future improvements

- Pickup slot management
- Suppliers, purchase orders and approvals
- API rate limiting and auditing of staff actions
- An operations agent for staff
- Reporting
- Systematic evaluation with real LLM providers

See the [roadmap](docs/IMPLEMENTATION_ROADMAP.md) for details.

## Documentation

| Document | Contents |
|---|---|
| [Project map](docs/PROJECT_MAP.md) | Execution flow, models, tools and routes |
| [Product roadmap](docs/IMPLEMENTATION_ROADMAP.md) | Milestones, regression guards and planned work |
| [Demonstration guide](DEMO.md) | Step-by-step product walkthrough |
| [Maintenance and release checklist](docs/HANDOVER_CHECKLIST.md) | Verification and release readiness |
| [Frontend guide](frontend/README.md) | Frontend structure and pages |

For maintainers, there are also two internal technical references: [design notes](docs/VIVA_PREPARATION.md) and [questions and answers](docs/VIVA_QUESTIONS.md).
