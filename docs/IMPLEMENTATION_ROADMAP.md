# Krew.sh product roadmap

What Krew.sh has delivered, what is planned next, and the engineering rules each milestone follows. Based on the [project map](PROJECT_MAP.md). **Revision 3: approved.**

## Product status (17 December 2026)

The current version was delivered through a shorter track of releases (A2–A5), which implements **simplified** versions of some milestones below rather than their full specification. The full milestones remain the design for future work, and the roadmap still applies to everything marked deferred.

| Milestone | Status | What exists |
|---|---|---|
| M1.0 baseline and migration safeguards | **Done** | `pytest -m eval_baseline` (R2) and `-m migrations` (R1) |
| M1.1 cancellation locking | **Done** | Order, slot and inventory rows locked in a fixed order |
| M1.2–M1.8 | Deferred | Not implemented. Only the Gemini call cap (8/min, 150/day) exists; it is not the API rate limiter of M1.6 |
| M2 order lifecycle | **Partly (A2)** | `POST /orders/{id}/status` (staff): confirmed → ready → collected / no-show. Cancel is limited to confirmed orders, with a row lock and stock returned. Deferred: the stock ledger (M2.1–M2.3), `order_events`, no-show dispositions, slot generation and templates, a daily pickups page |
| M3 inventory and production | **Partly (A3)** | Ingredient stock with reorder levels and add/remove adjustments. Production tasks: plan (uses nothing), complete (deducts the recipe and adds stock in one locked transaction, refused if short), cancel. Non-negative CHECK constraints. Deferred: made-to-order products and reservation (D3, M3.2–M3.3), recipe management (M3.4), production capacity, waste recording (M3.6), audited adjustment reasons |
| M4 purchasing | Deferred | Not started |
| M5 agent improvements | Deferred | Not started. Done instead: the Gemini integration (model `gemini-3.5-flash-lite`, call ids, safe failure handling with no automatic retry) |
| M6 reporting | Deferred | Not started |
| A4 design and currency | **Done** | Artisan bakery theme (light and dark), Order Desk naming, INR prices stored in paise |
| A5 verification | **Done** | Full click-through in the running app with Gemini; bakery-clock pickup times; mobile layout fixes; product demonstration guide (`DEMO.md`) |
| A5 UI polish (commit `8df7bfa`) | **Done** | On phones, Orders and Production are shown as cards with their action buttons visible; secondary text meets WCAG AA contrast in light and dark themes; small links get larger tap areas. The dashboard counts runs per day in the viewer's time zone (`GET /stats?tz_offset_minutes=…`), with a test in `test_core.py`. No database or migration changes |
| Pickup-time validation and bakery timezone | **Done** | Pickup times are on the bakery's local clock, `BAKERY_TIMEZONE` (default `Asia/Kolkata`); slots stay stored as UTC instants. A slot whose start is at or before the current bakery time is refused by `bakery.check_slot_bookable` in the agent's precheck and again under the row lock in `create_order`, so a stale confirmation cannot create an order, reserve stock or take capacity. The refusal names the passed time and the next free slots. `app/clock.py` supplies a freezable clock; 9 regression tests in `test_pickup_time.py`. No migration; the evaluation baseline is unchanged |

Other deferred items found during A5:
- renaming the `*_cents` money fields (they hold paise);
- evaluation with a real LLM (evaluation uses the deterministic test provider only);
- 15 non-blocking frontend lint warnings.

**Revision history**
- **Revision 2** recorded the approval of decisions D1–D5 and added rules for the inventory ledger, no-show handling, the evaluation-data migration, agent safety and implementation discipline.
- **Revision 3** resolves six review issues:
  1. the ledger's tenant and item consistency in the database, append-only history, and how reconciliation treats deliberately corrupted test data;
  2. cancelling made-to-order items, including after ingredients are physically used;
  3. rate limiting: the single-process limit and handling client IPs behind proxies;
  4. a durable audit record for manual reassignment of legacy evaluation results;
  5. the full order lifecycle;
  6. coverage of redaction across everything stored, and what can't safely be redacted.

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

- **Stock buckets.**
  - Products: `inventory.on_hand` stays as it is (sellable stock, and the input to availability). A new column, `inventory.allocated` (M2), holds finished units set aside for order items.
  - Ingredients: `ingredients.stock` (free stock). A new column, `ingredients.allocated` (M3.3), holds ingredients reserved for made-to-order items that haven't been produced yet.
- **Movement table:** `stock_movements(id, tenant_id, product_id | ingredient_id, bucket, delta, balance_after, reason, order_id, order_item_id, batch_id, po_id, reverses_movement_id, actor_user_id, run_id, note, created_at)`.

#### Database-level consistency (M2.1 migration)

Every rule below is a constraint or trigger in the database, not just application code.

| Rule | Mechanism |
|---|---|
| Exactly one item | `CHECK ((product_id IS NULL) <> (ingredient_id IS NULL))` |
| Valid bucket for the item type | `CHECK (bucket IN ('on_hand','allocated'))`. For ingredients the buckets mean free stock and reserved stock respectively |
| No zero rows | `CHECK (delta <> 0)` |
| Known reasons | `CHECK (reason IN (…))`, using the list of reasons below. New reasons need a migration |
| Tenant matches the item | Add `UNIQUE (id, tenant_id)` to `products`, `ingredients` and `orders` (and later to `production_batches` and `purchase_orders`). Then composite foreign keys: `(product_id, tenant_id) → products(id, tenant_id)`, `(ingredient_id, tenant_id) → ingredients(id, tenant_id)`, `(order_id, tenant_id) → orders(id, tenant_id)`. A movement can't name one tenant's item under another tenant |
| Tenant matches the inventory row | Composite foreign key `inventory(product_id, tenant_id) → products(id, tenant_id)`. Today nothing stops these from differing |
| History can't disappear | Every foreign key from `stock_movements` uses `ON DELETE RESTRICT`. Products and ingredients are deactivated, never deleted, once they have movements |
| Append-only | A trigger, `stock_movements_append_only`, runs `BEFORE UPDATE OR DELETE` and raises an exception. Mistakes are fixed with a new `correction` movement that sets `reverses_movement_id`, never by editing |
| Pre-migration check | Before adding the constraints, the migration counts rows where `inventory.tenant_id` differs from the product's tenant. If any exist, it **aborts and lists them**; it never fixes them silently |

- **TRUNCATE exception.** `seed.reset()` truncates every table to rebuild the demo, evaluation and test databases. The append-only trigger deliberately doesn't block `TRUNCATE`. Resetting a whole database isn't editing history, and only the demo, evaluation and test reset paths do it. No route or tool can truncate.
- **Production hardening (optional, documented).** Run the API as a non-owner database role with `UPDATE`/`DELETE` revoked on `stock_movements`. This is not required for the prototype, which connects as the database owner.
- **Reasons:**
  - `opening_balance`, `order`, `cancel`, `collected`
  - `no_show_restock`, `no_show_release`, `waste`
  - `adjustment`, `correction`
  - `production`, `consumption`, `receipt`
- **Rollback.** The `m2_ledger` downgrade drops the trigger first, then the constraints, then the table.
- **Rows only for real changes.** A row is written only when a bucket's quantity actually changes. State changes with no stock effect, such as a no-show recorded before its disposition, are order events, not movements.
- **Atomic writes.** One internal helper, `ledger.move(db, item, bucket, delta, reason, refs)`, runs inside the caller's transaction:
  1. lock the item row (`FOR UPDATE`, in a consistent id order);
  2. apply the delta;
  3. insert the movement with `balance_after`.
  The helper never commits; the business function commits once. Nothing else is allowed to write `on_hand`, `allocated` or `stock`.
- **Invariants.**
  - **Ledger sum:** for every item and bucket, `Σ delta == current quantity`, and the latest `balance_after == current quantity`.
  - **Product allocation:** `inventory.allocated == Σ quantity` of order items whose `fulfilment_state = 'allocated'` (see the order lifecycle in M2).
  - **Ingredient reservation (from M3.3):** `ingredients.allocated == Σ order_item_ingredients.qty` for items with `fulfilment_state = 'pending_production'`.
  - **No negatives:** every bucket is ≥ 0. Database `CHECK` constraints on `inventory.on_hand`, `inventory.allocated`, `ingredients.stock` and `ingredients.allocated`.
  - **Rounding:** ingredient quantities are compared after rounding to 3 decimal places, because `stock` is a float. The column type stays as it is, to avoid a risky change.
- **Enforcement.**
  1. Single write path: the helper, plus a review rule and a test that scans `app/` (not `tests/`) for direct assignments to these columns.
  2. `ledger.reconcile(db, tenant) → mismatches` runs in an **autouse pytest fixture after every DB test** (R3).
  3. A staff endpoint, `GET /inventory/reconcile`.
  4. A daily worker job (M5) that records a failed audit event on any mismatch.
- **Deliberately corrupted test data.** Some tests corrupt state on purpose: verifier-tampering tests (A5), reconcile-job tests and the append-only test.
  - **Declare it.** Such a test must use the marker `@pytest.mark.ledger_corruption(expected=[…])`, listing the item, bucket and kind of each mismatch it introduces.
  - **Fixture checks the exact list.** For marked tests, the R3 fixture doesn't skip. It asserts that `reconcile()` reports **exactly** the declared mismatches, no more and no fewer. Undeclared corruption fails the test, and so does a reconciler that misses the declared corruption.
  - **How corruption is done.** Through direct SQL `UPDATE` on the quantity columns (`inventory`, `ingredients`) or on order-item states, which the trigger doesn't protect. **Never by editing `stock_movements`**: the append-only test asserts that `UPDATE` and `DELETE` there raise an error. Disabling triggers (`session_replication_role`) is forbidden in tests.
  - **No leakage.** The `db` fixture re-seeds before every test, so corruption can't leak into the next one. The marker is the only way to opt out of a clean check, and a lint test lists every marked test so reviewers can see them.
- **Opening balances.** The M2 migration backfills `opening_balance` movements:
  - one per product for `on_hand`;
  - one per product for `allocated`, equal to the sum of quantities in currently confirmed orders, when greater than 0. Those items get `fulfilment_state = 'allocated'`;
  - one per ingredient for `stock`.

  Items at zero are skipped. `seed.py` writes opening balances through the helper, so freshly seeded data reconciles too.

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
  - **R0:** the original 22 pytest cases stay green, unchanged unless a change set says otherwise. M1.0 confirmed 22, correcting the earlier count of 21.
  - **R2 (evaluation baseline):** `tests/test_eval_baseline.py` runs the deterministic evaluation (1 trial) and compares each scenario × condition outcome with a fixture captured **before M1** (`tests/fixtures/eval_baseline.json`). Intended changes, such as new scenarios, update the fixture in the same PR with a written reason.
  - **R3 (ledger reconciliation):** the autouse fixture described above. It checks for zero mismatches, or for exactly the declared ones in tests marked `ledger_corruption`.
  - **R4 (redaction canary):** `tests/test_redaction.py` plants canary values (an email address, a JWT-shaped string, provider API-key-shaped strings and a 16-digit card-shaped number) in a user message, a document and a provider error. After a full run, confirmation and reflection capture, it scans every column listed in the redaction coverage table (M1.7) for the canaries.

---

## Decisions (approved)

| # | Decision |
|---|---|
| D1 | When an identical non-cancelled order exists from the last 10 minutes, `precheck_order` returns `clarify`. An explicit `allow_duplicate: true` argument lets the customer go ahead. `create_order` also gets an opt-in guard, checked under the slot lock and passed only by the controller |
| D2 | In-process sliding-window rate limiter, per user and per IP. It holds only for one API process, and client IPs are taken from forwarded headers only via trusted proxies (M1.6) |
| D3 | `products.fulfilment = stock \| made_to_order`. Stock products use up ingredients when a production batch is completed. Made-to-order products take ingredients out of free stock when the order is created (reserved, using a recipe snapshot), and consume them when the item is produced. Revision 3 adds the reserved step so cancellation never restores ingredients that were physically used (M3.3) |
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
| M1.6 | Rate limiting (details below) |
| M1.7 | Redaction across every stored copy (details below). Remove the unused `Tool.roles` field |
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
  - They can be reached only through a new operator CLI: `python -m app.eval.legacy list | export --batch <id> | assign --batch <id> --tenant <id> --operator <name> --reason "<text>" [--confirm]`.
  - The README results table, which cites a legacy batch, stays valid as a historical record and is labelled as such.
- **Durable audit of manual reassignment.**
  - **Audit table.** A new table, `evaluation_assignment_audit`, holds: `id`, `batch_id`, `from_tenant_id` (NULL for legacy), `to_tenant_id`, `row_count`, the `operator` (the required `--operator` value), the operating-system user (`getpass.getuser()`), the host, the database role (`current_user`), `reason`, and `assigned_at` (`now()` in the database).
  - **Append-only.** It uses the same `BEFORE UPDATE OR DELETE` trigger as the ledger, and `ON DELETE RESTRICT` on its tenant foreign keys.
  - **Atomic.** One transaction locks the batch's rows, checks the preconditions, updates `tenant_id` and `legacy = false` on **all** rows of the batch, and inserts the audit row. If the audit insert fails, nothing changes.
  - **Preconditions.**
    - The batch exists.
    - All its rows are legacy (first assignment), or all belong to the same tenant (reassignment, which records `from_tenant_id`).
    - The target tenant exists.
    - Mixed batches are refused.
  - **Dry run by default.** Without `--confirm` the command only prints the affected rows.
  - **Visibility.** `GET /evaluations/{batch}` shows the batch's assignment history (operator, timestamp, source tenant) to staff of the owning tenant only.
- **Going forward.** `run_batch` requires `tenant_id`, which the API passes, and the API records `created_by`. The CLI `python -m app.eval.runner` gets a required `--tenant` argument.
- **Rollback.** `downgrade` refuses to run if `evaluation_assignment_audit` has any rows, unless `FOVEA_ALLOW_LOSSY_DOWNGRADE=1` is set, and the docs say to take a `pg_dump` first. With no assignments it drops the audit table, the check and the three columns. The result rows are always kept.

**M1.6: rate limiting**
- **Mechanism.** `app/ratelimit.py` is an in-process sliding window, used as a FastAPI dependency. Over the limit returns 429 with `Retry-After`. Limits live in `Settings`.
  - `/auth/login`: a strict per-IP limit, plus a softer per-email limit with a short window. The per-email limit is kept loose so an attacker can't lock a victim out by guessing; this trade-off is documented.
  - `/agents/*/chat` and `/confirmations`: per authenticated user. These keys don't depend on IP addresses.
- **Single-process limitation (documented in README and `config.py`).**
  - Counters live in one process's memory. They reset on restart and are **not shared between processes**: with N uvicorn workers or replicas the effective limit is N times higher.
  - The current launchers, `Dockerfile` and compose file all run a single uvicorn process, so the limits hold as configured.
  - Running more than one worker requires a shared backend first. The planned option is a Postgres table of counters (no new dependency), deferred until it's needed.
  - **Startup warning.** If `WEB_CONCURRENCY` > 1 or `RATE_LIMIT_ASSUME_SINGLE_PROCESS=false`, startup logs a warning that limits are per process.
- **Client IP behind reverse proxies.**
  - **Default:** the key is the direct peer address (`request.client.host`), and `X-Forwarded-For` / `X-Real-IP` are **ignored**, so a client can't fake its IP.
  - **Trusted proxies.** Forwarded headers are honoured only when the direct peer is in `TRUSTED_PROXIES` (a list of IP ranges). This uses uvicorn's built-in proxy-header handling (`--proxy-headers --forwarded-allow-ips=<TRUSTED_PROXIES>`), so no new code or dependency is needed. The client is the right-most address in `X-Forwarded-For` that isn't a trusted proxy.
  - **Docker gotcha.** In Docker, nginx (`frontend/nginx.conf`) proxies every `/api` request, so **without this change every user would share nginx's IP** and therefore one login limit. M1.6 adds `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for` and `X-Real-IP` to nginx, and sets `TRUSTED_PROXIES` to the compose network range in `docker-compose.yml`.
  - **Development.** The Vite dev proxy connects from 127.0.0.1, so all local users share one IP. That's acceptable for local development and documented.
  - **Never** trust forwarded headers from arbitrary peers, and never use the left-most `X-Forwarded-For` value.

**M1.7: redaction coverage**

`audit.redact` is extended, still using only the standard library:
- Strings: email addresses (existing), plus JWT-shaped tokens (`eyJ…​.…​.…`), `Bearer …` values, Anthropic and Google API-key prefixes, and 13–19 digit numbers that pass the Luhn check.
- Dict keys: the secret-key rule is fixed so harmless keys such as `tokens` (token counts) aren't redacted.

One function, `redact_for_storage()`, is used by **every** writer in the table below.

| Stored copy | Today | M1.7 |
|---|---|---|
| `execution_runs.request` | raw | redacted |
| `execution_runs.messages`: user and assistant text, tool-call args, tool results | raw | redacted **with the structure kept** (see provider blocks below) |
| `execution_runs.outcome` (reply text, reasons) | raw | redacted |
| `tool_calls.args`, `tool_calls.result`, `tool_calls.reason` | **raw** (`controller._record`) | redacted |
| `audit_events.data` | redacted | unchanged, using the shared function |
| `audit_events.message`: includes the model's text (`MODEL_PROPOSAL`) and reasons | **raw** | redacted inside `Trace.event` |
| `reflections.content`, `reflections.evidence` (request excerpt, rejection reasons) | **raw** | redacted in `reflection.capture` |
| `confirmations.args` | raw | **not redacted** (see below). Kept short-term instead |
| `evaluation_results.details` | synthetic data | redacted defensively |
| Application logs | The app doesn't log request bodies. `print` is used only by seed and eval scripts. uvicorn access logs record method, path, status and client IP | Rule: no logging of request or response bodies, prompts or tool payloads. A `caplog` test checks a full run for canaries. Access logs stay; IP retention is the operator's responsibility (documented) |
| Provider errors | `ProviderError` messages are fixed strings with status codes and no response bodies (verified) | Unchanged, and covered by a test |
| PostgreSQL server logs | Defaults: no statement logging, no parameters on error | Documented: don't enable `log_statement=all` or parameter logging |
| Evaluation database (`fovea_eval`) | Synthetic seed data, reset every trial | Uses the same writers, so it's redacted automatically |

**Data that can't safely be redacted, and how each is handled instead**
- **Confirmation arguments.** `confirmations.args` (including the model-written `summary`) is what `execute_confirmed` re-hashes and **executes**. Redacting it would break hash binding or change the order. Instead:
  - the `summary` field gets the same redaction **before** the hash is computed, at proposal time;
  - a purge job clears `args` (keeping `args_hash`, tool and timestamps) on confirmations that have been used or expired for more than 7 days. M1.7 adds it as a maintenance CLI, `python -m app.maintenance purge-confirmations`, and M5.6 schedules it.
- **Signed or opaque provider blocks.** Examples are Anthropic `thinking` signatures and Gemini `thoughtSignature`; the current code enables neither. These must be sent back unmodified, so they can't be redacted. Instead they are **not stored**: they're kept in memory for the active tool loop and stripped from `execution_runs.messages` at the end of the run. That's safe, because providers need them only within the current turn.
  - Tool-use and tool-result ids, tool names and block types are never altered. Only `text` values and tool `input`/`args` values are redacted.
  - A conversion test, using recorded Anthropic- and Gemini-shaped histories, checks that a redacted history is still accepted.
- **Records that exist to hold user content.** Memories, documents and chunks, orders and order items, and `users.email` (needed for login) hold data the user deliberately stored or the business needs. Redacting them would break the feature. They're protected by ownership, visibility and tenant filters, and by edit, withdraw and delete (memories). They are excluded from R4.
- **Rows written before M1.7.** A one-off data migration, `m1_redact_backfill`, applies `redact_for_storage()` to existing run, tool-call, audit and reflection rows. **This can't be undone**: the downgrade is a no-op, and the docs say to take a `pg_dump` first. Rollback dumps themselves contain unredacted data and must be handled as sensitive.
- **Client side.** The JWT stays in `localStorage`; this was already documented as a known limit in `PROJECT_MAP`.

- **Reuse:** `services/bakery.py`, `audit.redact`, `security.require_staff`, `controller`, `verifier`.
- **Modify:** `services/bakery.py`, `core/tools.py`, `core/controller.py` (redacted `_record`), `core/verifier.py`, `core/agent.py`, `core/audit.py` (patterns, `redact_for_storage`, redacted messages), `core/reflection.py`, `config.py`, `api/routes.py`, `eval/runner.py`, `models.py`, `start.bat`, `start.sh`, `docker-compose.yml` (`TRUSTED_PROXIES`, uvicorn proxy flags), `backend/Dockerfile` (uvicorn proxy flags), `frontend/nginx.conf` (forwarded headers), `.env.example`, `tests/conftest.py`, `frontend/src/pages/Agents.tsx`, `frontend/src/pages/Evaluation.tsx`, `README.md` (rate-limit and proxy notes).
- **New:** `app/ratelimit.py`, `app/eval/legacy.py`, `app/maintenance.py`, `tests/test_api.py`, `tests/test_eval_baseline.py`, `tests/test_redaction.py`, `tests/fixtures/eval_baseline.json`. Migrations: `m1_eval_tenant` (including `evaluation_assignment_audit` and its trigger), `m1_agent_audience`, `m1_redact_backfill` (irreversible data migration).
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
  - Legacy reassignment (`tests/test_eval_legacy.py`):
    - A dry run changes nothing.
    - `--confirm` assigns all rows of the batch and writes exactly one audit row with operator, timestamp, batch, source and target tenant, and row count.
    - A failure injected at the audit insert leaves nothing changed.
    - A mixed batch is refused.
    - A reassignment records `from_tenant_id`.
    - `UPDATE` and `DELETE` on the audit table raise errors.
    - The downgrade refuses to run while audit rows exist.
  - Paused agent: chat returns 409.
  - Rate limits:
    - 429 with `Retry-After` on login, chat and confirmations.
    - A forged `X-Forwarded-For` from an untrusted peer is ignored.
    - From a trusted proxy, the right-most untrusted address is used. This is checked against the installed uvicorn's proxy-header behaviour.
    - The per-email login limit can't be used to lock out an account from many IPs beyond its documented window.
  - Redaction:
    - R4 canary scan over every column in the coverage table.
    - A `caplog` scan of logs.
    - Continuation still works after redaction (deterministic provider).
    - Recorded Anthropic- and Gemini-shaped histories keep ids and structure.
    - Signed provider blocks are not stored.
    - `confirmations.args` still executes correctly, and the purge CLI clears args but keeps the hash.
    - The backfill migration redacts existing rows.
  - Staff-only routes return 403 for customers, and cross-tenant requests return 404.
- **Done when:**
  - All of the above pass.
  - R2 matches the pre-M1 baseline.
  - Legacy evaluation rows are kept but can't be reached through the API, and every manual reassignment has a permanent audit row.
  - The app won't start with the default secret.
  - The R4 canary scan finds nothing outside the documented exceptions.
  - The Docker deployment rate-limits per real client IP.

---

## M2: Core operational improvements

**Change sets**

| CS | Change |
|---|---|
| M2.1 | Ledger foundation: `stock_movements`, `inventory.allocated`, `services/ledger.py` (`move`, `reconcile`), opening-balance backfill, `seed.py` writing through the helper, R3 fixture, `GET /inventory/reconcile`. **No behaviour change yet** apart from the new rows. M2.1 and M2.2 ship together in one release, because `allocated` only stays correct once M2.2 lands. R3 checks the ledger-sum invariant from M2.1 and the allocated-equals-active-orders invariant from M2.2 |
| M2.2 | Move existing writes onto the ledger: `create_order` (T1) and `cancel_order` (T4), in the same transaction as today's single commit. Adds `order_items.fulfilment_state` and `disposition`; existing confirmed items are back-filled as `allocated` |
| M2.3 | Audited staff adjustments: `PATCH /products/{id}` (`on_hand`) and `PATCH /ingredients/{id}` require a `reason` and go through `ledger.move` as `adjustment`. Also fixes the 500 when the inventory row is missing |
| M2.4 | Order statuses and events (T2–T4): `order_events` with its unique indexes, `bakery.transition_order()` (idempotent, locked). The REST cancel writes an event. `stats`, the verifier and `orders_for` treat "active" as confirmed or ready |
| M2.5 | No-show and dispositions (T5–T7) |
| M2.6 | Slot generation: `slot_templates`, `services/scheduling.py::ensure_slots` (idempotent through `UNIQUE(tenant_id, starts_at)`), a call at API startup (lifespan) and `POST /slots/generate` |
| M2.7 | Staff slot management: `POST /slots`, `DELETE /slots/{id}` (only if `booked == 0`), `GET/PUT /slot-templates`, UI in `Business.tsx` |
| M2.8 | Daily pickups: `orders_for(date, slot_id)`, `GET /pickups?date=`, `POST /orders/{id}/status`, `Pickups.tsx` |

**Order lifecycle specification**

There are two levels of state:
- **Order status** (`orders.status`): `confirmed`, `ready`, `collected`, `cancelled`, `no_show`.
- **Item fulfilment state** (new column `order_items.fulfilment_state`): `allocated` (finished units set aside), `pending_production` (made-to-order, ingredients reserved, from M3.3), `released` (no longer holding stock), plus a `disposition` of `collected`, `cancelled`, `restocked` or `discarded`.

Only items in `allocated` hold product `allocated` stock. Only items in `pending_production` hold ingredient `allocated` stock. This is what the ledger invariants check.

| # | From → to | Who | Preconditions (checked under `FOR UPDATE` on the order) | Order event | Stock movements (only when a quantity changes) |
|---|---|---|---|---|---|
| T1 | ∅ → `confirmed` | Customer through a confirmed proposal, or the B0 form | Existing `create_order` checks | `created` | Stock item: product on_hand −q, allocated +q (`order`); item becomes `allocated`. Made-to-order item (M3.3): ingredient stock −r, allocated +r (`order`), using the recipe snapshot; item becomes `pending_production` |
| T2 | `confirmed` → `ready` | Staff | Every item is `allocated` (made-to-order items produced, T8) | `ready` | none |
| T3 | `confirmed` or `ready` → `collected` | Staff | Every item is `allocated`, and the slot has started | `collected` | Each item: product allocated −q (`collected`); item becomes `released`, disposition `collected` |
| T4 | `confirmed` or `ready` → `cancelled` | Customer (own order, before the slot starts; **existing rule kept**), or staff (same rule) | Not terminal | `cancelled` | `allocated` items: product allocated −q, on_hand +q (`cancel`). `pending_production` items: ingredient allocated −r, stock +r (`cancel`). Every item becomes `released`, disposition `cancelled`. Slot `booked` −1 (existing behaviour) |
| T5 | `confirmed` or `ready` → `no_show` | Staff | Slot `ends_at` has passed | `no_show` | `allocated` items: **none**; they stay allocated until T6 or T7. `pending_production` items: ingredient allocated −r, stock +r (`no_show_release`); never produced, so this is a real release |
| T6 | item disposition `restock` (order is `no_show`) | Staff | The item is `allocated` | `item_restocked` | Product allocated −q, on_hand +q (`no_show_restock`); item becomes `released`, disposition `restocked` |
| T7 | item disposition `discard` (order is `no_show`) | Staff | The item is `allocated` | `item_discarded` | Product allocated −q (`waste`): **the only deduction**, because on_hand was already reduced at T1. The item becomes `released`, disposition `discarded` |
| T8 | made-to-order item produced (M3.3; order `confirmed`) | Staff | The item is `pending_production` | `item_produced` | Ingredient allocated −r (`consumption`, using snapshot quantities); product allocated +q (`production`). The item becomes `allocated` |

- **Terminal states.** `collected` and `cancelled` are terminal: no further transitions or dispositions. `no_show` is terminal **for the order status**, but item dispositions (T6/T7) remain allowed until every item is `released`. Until then the order shows as "outstanding" on the Pickups page. Anything not in the table is refused with 409 `illegal_transition`.
- **Database guards.**
  - `CHECK` constraints on the status and `fulfilment_state` values.
  - A partial unique index on `order_events (order_id) WHERE event IN ('collected','cancelled','no_show')`, so an order gets at most one terminal event.
  - A unique index on `order_events (order_item_id) WHERE event IN ('item_restocked','item_discarded','item_produced')`.
- **Idempotency.**
  - Transitions are state-based and run under a row lock. A request whose target equals the current state (for example `collected` → `collected`, or a repeated identical disposition) returns 200 with the current order and writes **no event and no movement**.
  - A conflicting request (for example `cancelled` → `collected`, or `restock` after `discard`) returns 409.
  - Two concurrent requests serialise on the lock: the second sees the new state and becomes either a no-op or a 409.
  - **Compatibility exception.** The existing `bakery.cancel_order` keeps raising `already_cancelled`, and `POST /orders/{id}/cancel` keeps returning 409 for a repeat. The existing tests and agent precheck messages depend on this. The new `POST /orders/{id}/status` follows the idempotent rule.
  - Agent-initiated transitions (M5) are also single-use, because each needs a confirmation.
- **Endpoints.** `POST /orders/{id}/status {to}` and `POST /orders/{id}/items/{item_id}/disposition {restock|discard}`. The Pickups UI can submit `no_show` and the dispositions for every item in one request, which is applied atomically.

- **Reuse:** `bakery.open_slots`, `orders_for`, `order_view`, `cancel_order`, `PickupSlot.capacity` and `booked`, the `Business.tsx` patterns, `components/ui.tsx`.
- **Modify:** `services/bakery.py`, `models.py`, `seed.py`, `main.py`, `api/routes.py`, `core/verifier.py`, `core/tools.py` (`order_history` shows status), `frontend/src/pages/Business.tsx`, `frontend/src/App.tsx`.
- **New:** `services/ledger.py`, `services/scheduling.py`, `frontend/src/pages/Pickups.tsx`. Migrations: `m2_ledger` (M2.1, including the backfill), `m2_order_events` (M2.4/2.5), `m2_slots` (M2.6/2.7).
- **Rollback:**
  - `m2_ledger` downgrade drops `stock_movements` and `inventory.allocated`. `on_hand` values are untouched, so the business state survives. **The movement history is lost**, so take a `pg_dump` first.
  - `m2_ledger` also owns `order_items.fulfilment_state` and `disposition`, because the allocation invariant depends on them.
  - `m2_order_events` downgrade drops `order_events` and its indexes, and turns `ready` and `no_show` orders whose items are all still `allocated` back into `confirmed`. That's consistent with the invariant.
    - It **refuses to run** if any order is `collected`, or any item was released by a disposition, because those can't be represented as `confirmed` without breaking the allocation invariant. `FOVEA_ALLOW_LOSSY_DOWNGRADE=1` overrides this after a `pg_dump`.
  - Because movements are append-only, downgrading `m2_ledger` is the only way to remove ledger rows. It is meant for demo or test databases, or after a `pg_dump`.
  - `m2_slots` downgrade drops the templates and the unique index. Generated slots are kept.
- **Dependencies:** M1 (locking pattern, `test_api.py`, R1, R2).
- **Tests:** new `tests/test_ledger.py` and `tests/test_operations.py`.
  - Ledger:
    - The backfill produces reconciled balances on seeded data, including existing confirmed orders.
    - A failure injected after `ledger.move` but before commit leaves neither the business change nor the movement (atomicity).
    - The direct-write scan test.
    - The R3 fixture runs after every test.
  - Database constraints:
    - A movement whose tenant differs from its item's tenant is rejected by the composite foreign key.
    - `delta = 0`, two item references, or an unknown reason are rejected.
    - `UPDATE` and `DELETE` on `stock_movements` raise errors.
    - A `correction` movement with `reverses_movement_id` reconciles.
    - The migration aborts on a tenant mismatch it finds before upgrading.
  - Corruption handling:
    - A marked test with a declared mismatch passes only if `reconcile` reports exactly that mismatch.
    - An undeclared corruption fails.
    - A declared corruption that the reconciler misses fails.
  - Lifecycle (`tests/test_order_lifecycle.py`):
    - **Table-driven over T1–T8 and every illegal pair:** for each transition, the events and movements written are asserted exactly. An illegal pair gives 409 with no writes.
    - Repeating each transition is a no-op: no event, no movement.
    - Concurrent conflicting transitions give one success and one 409 or no-op.
    - Terminal states refuse further changes.
    - The terminal-event unique index holds.
    - A no-show writes no product movement.
    - A discard writes exactly one `waste` movement and `on_hand` doesn't change.
    - A repeat of `POST /orders/{id}/cancel` still returns 409 (compatibility).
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
| M3.3 | Made-to-order reservation and consumption (details below): `ingredients.allocated`, the `order_item_ingredients` snapshot, lifecycle rows T1, T4, T5 and T8 for made-to-order items |
| M3.4 | Recipe management: `POST /products`, `GET/PUT /products/{id}/recipe`, `POST /ingredients`, `ingredients.allergens`. **A recipe change resets `allergens_verified = false`** and suggests allergens derived from the ingredients |
| M3.5 | Production: `production_batches`, `production_capacity`, `plan_batch` (capacity and ingredient sufficiency for the day's plan), `complete_batch` (ingredient `consumption` and product on_hand +baked (`production`), one transaction), `demand_for(date)`, `Production.tsx` |
| M3.6 | Waste from stock: `record_waste(item, qty, reason)` writes an on_hand −q `waste` movement for unsold or spoiled stock. This is separate from no-show discards (M2.5), which come from `allocated` |

**M3.3: made-to-order cancellation (resolves the reversal ambiguity)**
- **D3 refined, same intent.** When a made-to-order order is created, its ingredients are taken out of *free* stock straight away, so they can't be promised twice. But they move to a **reserved** bucket, `ingredients.allocated`, instead of being treated as used. They are **consumed** only when staff record the item as produced (T8), which is when they are physically used.
- **Recipe snapshot.** `order_item_ingredients (order_item_id, ingredient_id, qty)` records the exact quantities reserved at order time. Production, cancellation and release always use the snapshot, never the current recipe, so a recipe edit (M3.4) can't unbalance the ledger.
- **What cancellation restores:**

| Item state at cancellation | Ingredients | Finished product |
|---|---|---|
| `pending_production` (not produced) | Reserved −r, free stock +r (`cancel`). They were never physically used, so this is a real reversal | none |
| `allocated` (already produced, T8 done) | **Not restored.** They were consumed at T8, and the consumption movement stands | Product allocated −q, on_hand +q (`cancel`). The finished goods become sellable stock, as with stock products. If they can't be sold, staff record waste with M3.6 (on_hand −q `waste`) |
| `released` | Refused: the order is terminal | |

- **Mixed orders.** Some items produced and some not: each item follows its own row, all in one transaction.
- **Consumed ingredients that turn out to be unused.** For example, staff recorded "produced" by mistake. The **only** way to put ingredients back is an explicit compensating movement:
  - a `correction` movement through the audited adjustment path (M2.3), with `reverses_movement_id` pointing at the T8 `consumption` movement;
  - a required reason, and the actor recorded;
  - quantity no greater than the original consumption, minus any earlier corrections of it (enforced in `ledger.correct()`).

  Neither cancellation nor any other code path ever restores consumed ingredients implicitly.
- **No-show of a made-to-order order.** T5 releases the reservations of unproduced items (`no_show_release`). Produced items follow T6 or T7, like stock items.
- **Production batches (M3.5) are separate.** Batches consume ingredients for *stock* products at completion. They never touch made-to-order reservations.

- **Reuse:** the recipe tables, `bakery.availability` (extended), `ledger.move` and `reconcile`, the `with_for_update` patterns, the ingredients tab in `Business.tsx`.
- **Modify:** `services/bakery.py`, `models.py`, `seed.py` (one made-to-order product, ingredient allergens, capacity), `api/routes.py`, `frontend/src/pages/Business.tsx`.
- **New:** `services/production.py`, `frontend/src/pages/Production.tsx`. Migrations: `m3_fulfilment` (M3.2), `m3_mto_reservation` (M3.3: `ingredients.allocated` with `CHECK ≥ 0`, `order_item_ingredients`, the `pending_production` state), `m3_recipes` (M3.4), `m3_production` (M3.5).
- **Rollback:**
  - The `fulfilment` and `allergens` columns drop cleanly. Made-to-order products then fall back to stock behaviour, so check `on_hand` before downgrading.
  - The `m3_mto_reservation` downgrade **refuses to run** while any item is `pending_production` or `ingredients.allocated` > 0, because the reserved stock would vanish. Staff must first produce or cancel those orders.
  - `m3_production` downgrade drops the foreign key from `stock_movements.batch_id` first, then the batch tables. Ledger movements stay (append-only), and `batch_id` keeps its now-dangling value for traceability. `reconcile` still holds, because movements are the source of truth.
- **Dependencies:** M2.1–M2.3.
- **Tests:** new `tests/test_production.py`.
  - The requirements maths, including a shared ingredient.
  - Made-to-order (`tests/test_made_to_order.py`):
    - An order reserves its snapshot quantities.
    - Cancelling before production restores exactly the snapshot.
    - Cancelling after production restores **no** ingredients and moves the product to on_hand.
    - A mixed order handles each item separately.
    - A recipe edit between order and production doesn't change the quantities consumed or released.
    - A `correction` without a reason, or above the consumed quantity, is refused.
    - A valid correction reconciles.
    - A no-show releases only unproduced reservations.
    - The ingredient-reservation invariant holds after every test (R3).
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
| M5.4 | Staff tools, each added only after its service milestone. Read tools: `pickup_list`, `stock_levels`, `shortages`, `production_plan`, `purchase_orders`. Write tools: `update_order_status` (T2–T5, same idempotency rules), `record_no_show_disposition` (T6/T7), `record_item_produced` (T8), `adjust_stock`, `plan_production_batch`, `complete_production_batch`, `draft_purchase_order`, `submit_purchase_order`, `record_receipt`. **There is never an approval or confirmation tool** (A2, A3). Seed the `bakery-operations` agent (`audience = staff`). Add deterministic-provider rules for each tool so evaluation stays reproducible |
| M5.5 | Reflections: capture runs with any rejected tool call, confirm-time failures (from `execute_confirmed`) and declines (`info`). Candidates with the same category and reason are merged through `fingerprint` and `occurrences`. Add staff `PUT /reflections/{id}`. Lessons stay template-based and human-approved |
| M5.6 | Background jobs: a `jobs` table, `app/jobs.py`, `app/worker.py` (`FOR UPDATE SKIP LOCKED`). Job kinds: evaluation batch, `ensure_slots`, expiring stale confirmations and runs (new run status `expired`), daily purge of confirmation args (the M1.7 maintenance CLI), daily `ledger.reconcile`, daily shortage scan. Job payloads and errors pass through `redact_for_storage()` (M1.7). Started by the launchers and as a `docker-compose` service |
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
| Ingredient waste | `waste` movements (on_hand stock waste and allocated no-show discards), recipe costs, `correction` movements | **Every discarded unit appears exactly once**, guaranteed by the M2 rules. Ingredient usage is net of corrections, which are listed separately for audit |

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
