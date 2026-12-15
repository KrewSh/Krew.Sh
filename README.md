# Fovea

**Authorised and verifiable execution by personalised AI agents.**

> The model proposes. The controller authorises. The service executes. The verifier confirms.

Fovea is a platform for AI agents that take real actions for users, built so that a language model can never authorise its own actions. Success is decided by independently verified database state, not by what the model says. The first reference agent is a **Bakery Ordering Agent**.

## Quick start

```bash
cp .env.example .env          # optionally add ANTHROPIC_API_KEY or GEMINI_API_KEY
docker compose up --build
```

Open http://localhost:5173 and sign in with a demo account (password `fovea-demo-123`):

| Account | Role |
|---|---|
| `alice@example.com` | Customer with stored preferences (whole-wheat, €20 limit, Friday evening) |
| `bob@example.com` | Customer with a nut allergy |
| `staff@example.com` | Staff: configures agents, manages stock, runs evaluations, reviews reflections |

Try: *"I want two nut-free loaves and six rolls for Friday after 5 PM, within €20."*

### Local development (without Docker for the app)

```bash
docker compose up -d db
cd backend && pip install -r requirements.txt
alembic upgrade head
MIGRATE_DATABASE_URL=postgresql+psycopg://fovea:fovea@localhost:5433/fovea_eval alembic upgrade head
python -m app.seed && uvicorn app.main:app --reload        # http://localhost:8000/docs
cd ../frontend && npm install && npm run dev               # http://localhost:5173
```

## How a request flows

```
user ─► agent loop ─► LLM proposes tool call ─► EXECUTION CONTROLLER ─► business service ─► database
                                                 1 tool exists & enabled       (deterministic,
                                                 2 Pydantic schema               transactional,
                                                 3 user role permits it          idempotent)
                                                 4 agent config allows action          │
                                                 5 business preconditions              ▼
                                                 6 execution budget            INDEPENDENT VERIFIER
                                                 7 confirmation for writes     re-reads the saved order
```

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
| `gemini` | Gemini function calling (`gemini-2.5-flash`) |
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

Latest local run (15 scenarios × 3 trials, deterministic test provider, **not an LLM**; batch `20261215-200655-2a82`):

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

Covers business rules, idempotency, ownership, tenant isolation, retrieval permissions, memory expiry/withdrawal, the full spec example end to end, confirmation binding/expiry/reuse, timeout reconciliation, schema and permission rejections, execution budget, prompt injection, unverified allergens and log redaction.

## API

FastAPI serves interactive docs at http://localhost:8000/docs. Main routes: `/api/auth/login`, `/api/agents`, `/api/agents/{id}/chat`, `/api/confirmations`, `/api/memories`, `/api/products`, `/api/slots`, `/api/orders`, `/api/documents`, `/api/runs/{id}`, `/api/stats`, `/api/evaluations`, `/api/reflections`, `/api/settings`.

## Limits

This is a research prototype. Passing these tests does not make it production-grade secure: there is no rate limiting, the JWT is stored in localStorage, and the default embedding is a deterministic hashing embedding rather than a learned model.
