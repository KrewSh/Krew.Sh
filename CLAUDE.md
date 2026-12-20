# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Krew.sh: an AI-powered bakery operations management platform where AI agents take real actions (reference agent: bakery pickup ordering) under the rule **"The model proposes. The controller authorises. The service executes. The verifier confirms."** The LLM must never be able to authorise its own actions; success is judged from verified DB state, not model output. Preserve this invariant in every change.

Naming: the product is **Krew.sh** and the demo bakery is **Krusty Krumbs**. Internal identifiers deliberately keep the original name `fovea` (databases and credentials, demo password, `localStorage` keys, `FOVEA_*` variables, test names): do not rename them.

## Commands

Postgres (pgvector, PG17) runs in Docker on **host port 5433**. `backend/db-init/01-init.sql` creates three databases on first volume creation: `fovea` (app), `fovea_eval` (evaluation), `fovea_test` (pytest).

- One-shot start: `start.bat` (Windows) / `./start.sh` — starts db, installs deps, migrates both `fovea` and `fovea_eval`, seeds if empty, runs API (:8000) and Vite (:5173).
- Reset demo data: `cd backend && python -m app.seed` (or `reset-demo.bat`).
- Migrations (run from `backend/`): `alembic upgrade head`. `alembic/env.py` uses `MIGRATE_DATABASE_URL` if set, else `DATABASE_URL`, so the eval DB must be migrated separately:
  `MIGRATE_DATABASE_URL=postgresql+psycopg://fovea:fovea@localhost:5433/fovea_eval alembic upgrade head`
  New migration: `alembic revision --autogenerate -m "..."` (models in `app/models.py`).
- API: `cd backend && uvicorn app.main:app --reload` (docs at http://localhost:8000/docs, health at `/api/health`).
- Tests (need the db container): `cd backend && python -m pytest -q`; single test: `python -m pytest tests/test_core.py::test_name -q`. `tests/conftest.py` forces `LLM_PROVIDER=deterministic`, points `DATABASE_URL` at `fovea_test` (override with `TEST_DATABASE_URL`), auto-migrates it, and reseeds per test via `reset_and_seed`.
- Regression guards: `python -m pytest -m eval_baseline` (R2: deterministic evaluation vs `tests/fixtures/eval_baseline.json`) and `python -m pytest -m migrations` (R1: Alembic upgrade/downgrade round trips on `fovea_test`). Exclude them for a fast loop with `-m "not eval_baseline and not migrations"`. Never edit the baseline fixture by hand: regenerate it only for an intended change, with `FOVEA_UPDATE_EVAL_BASELINE="<reason>" python -m pytest tests/test_eval_baseline.py`. Plan and milestones: `docs/IMPLEMENTATION_ROADMAP.md`.
- Evaluation: `cd backend && python -m app.eval.runner --conditions B0,C0,C1,C2,C3 --trials 3` (uses `fovea_eval`, fresh snapshot per trial).
- Frontend (`frontend/`): `npm run dev`, `npm run build` (`tsc -b && vite build`), `npm run lint` (oxlint). Vite proxies `/api` to `localhost:8000`.
- Everything in Docker: `cp .env.example .env && docker compose up --build`.

## Configuration

`backend/app/config.py` (pydantic-settings, reads `backend/.env`). `LLM_PROVIDER`: `auto` (default: Anthropic if `ANTHROPIC_API_KEY`, else Gemini if `GEMINI_API_KEY`, else deterministic), `anthropic`, `gemini`, `deterministic`. The deterministic provider is a rule-based **test provider, not an LLM**; results from it must always be labelled as such and never presented as LLM results (UI and README do this deliberately).

## Architecture

Request path for a chat turn (`/api/agents/{id}/chat` in `app/api/routes.py`):

1. `app/core/agent.py::run_agent` loops provider ↔ tools. Providers (`app/llm/providers.py`) only return proposed tool calls in a neutral message format; nothing there executes.
2. Every proposed call goes through `app/core/controller.py::evaluate`, the only path to side effects. Checks in order, deny-by-default: (1) tool exists and is enabled for the agent, (2) Pydantic args validate, (3) user role may use it (`ROLE_TOOLS`), (4) agent config allows the write action, (5–6) business preconditions / limits via the tool's `precheck`, plus a max-tool-call budget, (7) writes return a **confirmation** instead of executing. Decisions: allow | reject | clarify | confirm | stop.
3. Confirmations are bound to a SHA-256 of canonical args, single use, user-bound, expire after `confirmation_ttl_seconds` (600). `execute_confirmed` (via `/api/confirmations`) performs the write with an idempotency key (unique `(tenant, user, key)`); on timeout-after-commit it reconciles by key before any retry.
4. `app/core/verifier.py::verify_order` independently re-reads the persisted order and checks products, quantities, pricing, slot, budget, allergens, duplicates.
5. `app/core/audit.py::Trace` records every stage with secrets/emails redacted.

Tool registry: `app/core/tools.py` (`TOOLS`, `ToolContext`). Arg models subclass `Strict` (extra fields forbidden) and **must not contain user/tenant/identity fields** — identity is injected from the authenticated session in `ToolContext`. Adding a tool means: arg model + handler (+ optional `precheck`), register in `TOOLS`, add to `ROLE_TOOLS` in the controller where appropriate, and enable it in agent config.

Other core modules: `services/bakery.py` (deterministic, transactional business logic; raises `BusinessError`), `core/rag.py` (pgvector; tenant/visibility/ownership filtered in SQL **before** similarity ordering; default embedding is a deterministic 256-d hashing embedding; live prices/stock always come from services, never documents), `core/memory.py` (user-scoped, editable, withdrawable, expiring; current request overrides memory, permissions override both), `core/reflection.py` (failed runs → candidate lessons; only staff-approved, unexpired ones reach the agent).

Evaluation (`app/eval/`): 15 scenarios in `scenarios.py`; conditions B0 (conventional form baseline), C0 (model + tools), C1 (+ retrieval), C2 (+ memory), C3 (+ reviewed reflections). Prompt-injection scenarios use the deterministic provider's *naive* mode, which deliberately obeys injected instructions to show the controller blocks them.

Backend uses sync SQLAlchemy 2.0 + psycopg 3 (`app/db.py`; `get_db` dependency). Frontend: React 19 + TS + Tailwind 4, pages in `frontend/src/pages/`, shared UI in `components/ui.tsx`, fetch wrapper and JWT (localStorage key `fovea.token`) in `lib/api.ts`.

## Demo accounts

Password `fovea-demo-123`: `alice@example.com` (customer with preferences), `bob@example.com` (nut allergy), `staff@example.com` (staff). Demo script in `DEMO.md`.
