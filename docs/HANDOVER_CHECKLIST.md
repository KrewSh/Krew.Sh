# Krew.sh: handover checklist

A checklist for submitting the project and for anyone who takes it over. Tick each box. Commands are for Windows PowerShell from the project root unless stated otherwise; `start.sh` covers macOS and Linux. Setup details are in the [README](../README.md) and the demonstration script is in [DEMO.md](../DEMO.md).

---

## 1. What is in the repository

- [ ] `backend/`: FastAPI application (`app/`), Alembic migrations (`alembic/`, two revisions: `e1b42fd0e2d7`, `751454e4fea9`), database init script (`db-init/01-init.sql`), tests (`tests/`, 144 tests in 11 files), `requirements.txt`, `Dockerfile`.
- [ ] `frontend/`: React app (`src/`), product photos with credits (`public/photos/CREDITS.md`), `nginx.conf`, `Dockerfile`, [frontend README](../frontend/README.md).
- [ ] Root: `README.md`, `DEMO.md`, `CLAUDE.md`, `docker-compose.yml`, `.env.example`, `start.bat`, `start.sh`, `reset-demo.bat`.
- [ ] `docs/`: `architecture.svg`, `IMPLEMENTATION_ROADMAP.md`, `PROJECT_MAP.md` (historical snapshot with a "changes since" table), `VIVA_PREPARATION.md`, `VIVA_QUESTIONS.md`, this checklist.

**Not in the repository, by design** (git-ignored): `backend/.env` (secrets), `backend/.deps-ok` (launcher marker), `frontend/node_modules/`, `frontend/dist/`, Python caches. The database lives in the Docker volume, not in the repository.

## 2. Secrets and configuration

- [ ] `backend/.env` is **not** committed: `git ls-files | Select-String "\.env"` should list only `.env.example`.
- [ ] The submitted archive contains no API key (see section 7).
- [ ] Before any shared or public deployment, set a strong `JWT_SECRET`: the code falls back to a development default without warning.
- [ ] If the Gemini key was ever shown on screen or shared, rotate it in Google AI Studio after the viva.
- [ ] Provider choice: `LLM_PROVIDER` in `backend/.env` (`auto`, `gemini`, `anthropic` or `deterministic`). With no key, `auto` falls back to the deterministic **test provider, which is not an LLM**; the UI then shows a *Test mode · not an LLM* badge.

## 3. Prerequisites on a new machine

- [ ] Docker Desktop installed and running.
- [ ] Python and Node.js installed. `start.bat` names Python 3.11+ and Node.js 20+ but only checks that they exist; the project was developed with Python 3.14.5, Node.js 26.15, npm 11.21 and Docker 29.10.
- [ ] Ports free: 5433 (PostgreSQL), 8000 (API), 5173 (frontend).

## 4. First run

- [ ] Run `start.bat` (or `./start.sh`). It starts the database container, installs dependencies, creates `backend/.env` from `.env.example` if missing, migrates `fovea` and `fovea_eval`, seeds the demo data **only if the database is empty**, and starts the API and the frontend.
- [ ] Open http://localhost:5173 and sign in with a demo account (password `fovea-demo-123`): `alice@example.com` (customer with preferences), `bob@example.com` (nut allergy), `staff@example.com` (staff).
- [ ] http://localhost:8000/api/health answers, and http://localhost:8000/docs shows the API.
- [ ] Settings shows the expected provider (Gemini for the live demonstration).

Alternative: everything in Docker with `docker compose up --build` after copying `.env.example` to `.env` (see README).

## 5. Verification before submission

Run these against the **test** database only. `tests/conftest.py` points pytest at `fovea_test` and forces the deterministic provider, so the tests never touch the demo data or spend Gemini quota.

- [ ] Database container running (`docker compose up -d db`). The test fixtures migrate `fovea_test` to the latest revision automatically before the tests start.
- [ ] Full test suite: `cd backend; python -m pytest -q` → 144 passed.
- [ ] Regression guards (included in the full run): `python -m pytest -m eval_baseline` and `python -m pytest -m migrations`.
- [ ] Frontend: `cd frontend; npm run build` (type-check and build) and `npm run lint` (15 known non-blocking warnings, no errors).
- [ ] The architecture diagram renders in the README on the repository page.

Do **not** edit `backend/tests/fixtures/eval_baseline.json` by hand; regenerate it only for an intended change (see CLAUDE.md).

## 6. Demonstration readiness

Follow [DEMO.md](../DEMO.md); this is only the short list.

- [ ] Rehearse on `fovea_test` with the deterministic provider, using the guarded commands in DEMO.md section 1. They refuse to run unless connected to `fovea_test` with the test provider.
- [ ] Pickup slots: seeding creates 8 days of slots starting the day after seeding. The current `fovea` database's slots end on Thursday 24 December 2026. The demonstration request asks for **Friday** after 5 PM, so check on the day that a future Friday slot exists (DEMO.md section 2 and its fallbacks).
- [ ] Gemini quota: avoid unnecessary live messages before the viva. Krew.sh caps itself at 8 calls per minute and 150 per day; one demonstration order took 5 calls.
- [ ] Have the fallback ready: an existing successful run in the Execution monitor (DEMO.md section 4).
- [ ] Resetting the demo data (`reset-demo.bat` or `python -m app.seed`) **erases all orders, runs and memories** in `fovea`. Use it only deliberately.

## 7. Packaging the submission

- [ ] Working tree clean: `git status` shows nothing to commit.
- [ ] Create the archive from the committed state, which automatically leaves out `.env`, `node_modules` and other ignored files:
  ```powershell
  git archive --format=zip -o ..\krew-sh-submission.zip HEAD
  ```
- [ ] Open the zip and confirm it has no `.env` file, no `node_modules` and no `dist`.
- [ ] If a GitHub repository is required, push only when you decide to; the repository currently has no remote.

## 8. Evaluation and results: how to report them

- [ ] The recorded evaluation (batch `20261215-200655-2a82`, 15 scenarios × 3 trials) used the **deterministic test provider, not an LLM**. Report it as evidence that the controller, confirmation, idempotency and verifier enforce the constraints, not as Gemini accuracy.
- [ ] Gemini was verified manually in milestone A5 (one complete order: proposed, confirmed, created and verified; 5 model calls). The refusal examples were not run live with Gemini.
- [ ] Rerunning the evaluation (`python -m app.eval.runner …`) adds new results to the `fovea` database; it is not needed for submission.

## 9. Known limitations to hand over

These are documented in the README (*Known limitations*) and planned in `docs/IMPLEMENTATION_ROADMAP.md`. None is fixed in this version.

- [ ] Security: development JWT secret fallback; 12-hour tokens in localStorage, no revocation; no API rate limiting besides the Gemini cap; staff and REST actions not audited; redaction covers audit events only; evaluation results readable by any signed-in user; `Agent.status` not enforced; callers can choose the research condition.
- [ ] Verification covers created orders only; a failed verification is recorded but not rolled back or alerted.
- [ ] Two confirmed proposals for the same items within 10 minutes both commit; the verifier flags the second afterwards.
- [ ] No pickup-slot management: slots come only from seeding (8 days).
- [ ] Orders do not consume ingredients; no stock movement ledger.
- [ ] Hashing embedding instead of a learned model; no document editing or deletion.
- [ ] Reflections captured only for failures inside the agent loop.
- [ ] Evaluation and agent runs execute inside the HTTP request.
- [ ] Runs left awaiting confirmation are never cleaned up.
- [ ] Gemini errors (503 unavailable, 429 rate limit or quota, timeouts) end the run with "Nothing was ordered"; there is one manual Try again and no automatic retry or fallback.
- [ ] No frontend unit tests.

## 10. Documentation notes for the next maintainer

- [ ] `docs/PROJECT_MAP.md` is a snapshot of 16 December 2026. Read its *Changes since this snapshot* table first; out-of-date statements are marked **[superseded]**.
- [ ] Counts used in the documents, verified on 17 December 2026: 21 application tables (22 in the database with `alembic_version`); 10 named verifier checks, 2 of them conditional; controller checks with the tool-call budget first, as in the README, the diagram and the code.
- [ ] `docs/architecture.svg` is generated by a script that is not in the repository; edit the SVG directly or regenerate it with an equivalent script.
- [ ] Next milestones in order of value: M1 security hardening, an audit trail and verifiers for staff actions (M5), slot management and an inventory ledger (M2), and an evaluation with a real LLM.
