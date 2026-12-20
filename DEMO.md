# Krew.sh product demonstration guide

A 5–7 minute walkthrough of the main features: an AI-assisted order, human confirmation, independent verification, the execution trace and day-to-day bakery operations. For installation, see the [README](README.md#getting-started).

**In one line:** *Krew.sh lets an AI agent take real actions, but the AI can never authorise itself. A controller checks every step, the customer confirms the exact order, and a verifier re-reads what was actually saved.*

> **The model proposes. The controller authorises. The service executes. The verifier confirms.**

The sign-in page shows the demo accounts and their shared password. Timings are approximate.

There are two separate setups. Keep them apart:

| | Practice run | Live demonstration |
|---|---|---|
| Database | `fovea_test` (the test database; re-seeding it is safe) | `fovea` (the live demo database) |
| Provider | Deterministic **test provider, not an LLM** | Gemini (`gemini-3.5-flash-lite`) |
| Gemini calls | None | About 5, for the one ordering message |
| How to start | Section 1 below | `start.bat` |
| On screen | **TEST MODE · NOT AN LLM** badge on the Order Desk; runs say `deterministic` | No badge; runs say `gemini` |

Practise on `fovea_test` rather than `fovea`, and never present a practice run as a Gemini run.

---

## 1. Practice run (test database, no Gemini calls)

Practise as often as you like; nothing here touches `fovea` or uses Gemini quota.

1. Start Docker Desktop. Close the two windows `start.bat` opened, if any (ports 8000 and 5173 must be free).
2. **Window 1, API** (a new PowerShell window, in the `backend` folder):
   ```powershell
   $env:DATABASE_URL = "postgresql+psycopg://fovea:fovea@localhost:5433/fovea_test"
   $env:LLM_PROVIDER = "deterministic"
   python -c "from app.config import settings as s; db = s().database_url.rsplit('/', 1)[-1]; p = s().llm_provider; print('Database:', db, '| provider:', p); raise SystemExit(0 if (db, p) == ('fovea_test', 'deterministic') else 1)"
   if ($LASTEXITCODE -eq 0) { python -m app.seed; if ($LASTEXITCODE -eq 0) { python -m uvicorn app.main:app --port 8000 } else { "Seeding failed: the server was not started. Check that Docker is running, then run these lines again." } } else { "Stopped: not connected to fovea_test with the test provider. Nothing was changed." }
   ```
   The third line prints which database and provider the app would use and **refuses to continue unless they are `fovea_test` and `deterministic`**. Only then does `python -m app.seed` re-seed `fovea_test` (the same database the automated tests re-seed before every test), and the API starts only if seeding succeeded; if it fails, an error is printed and nothing is started. Seeding creates fresh pickup slots for the next 8 days, so the Friday slot is always available in a practice run. The variables apply to this window only; `backend/.env` is not changed. (Why the explicit variables matter: `backend/.env` contains no `DATABASE_URL`, so without them the app uses its built-in default, the live `fovea`.)
   If seeding fails with missing tables (possible on a machine where the tests have never run, because `start.bat` does not migrate `fovea_test`), run `python -m pytest -q` once in this window (it migrates `fovea_test` and uses only the test provider), then repeat the last line.
3. **Window 2, website** (in the `frontend` folder): `npm run dev`, then open http://localhost:5173.
4. Check **Settings → Active provider** says *Deterministic test provider (not an LLM)* before you start.
5. Run through section 3. In a practice run, expect the same order slip (₹230, Fri 05:00 PM) and the same verification ticks. The differences: the Order Desk shows the test badge, the trace says `deterministic`, and the tool list also contains `quote_order`.
6. When finished, close both windows. To practise again from a clean state, repeat step 2.

Running `python -m pytest` afterwards also re-seeds `fovea_test`; that is expected.

---

## 2. Preparing the live demonstration (no Gemini calls)

This setup needs a `GEMINI_API_KEY` in `backend/.env`.

1. Close any practice-run windows. Start Docker Desktop, then double-click **`start.bat`** (this uses `fovea` and Gemini). **Do not run `reset-demo.bat`**: it deletes all orders and runs.
2. Sign in as **`staff@example.com`** and check, without sending any Order Desk message:
   - **Settings → Active provider** = *Gemini (gemini-3.5-flash-lite)*.
   - **Prerequisite: Bakery operations → Pickup slots** shows the next **Friday 17:00–19:00** window with free capacity (booked below capacity). Seeding creates slots for 8 days only. If the Friday window is missing or full, use the fallback in section 4.
   - **Pickup times are on the bakery clock, Asia/Kolkata (IST).** Databases seeded before the timezone change (17 Dec 2026) have slots created at 07:00–19:00 *UTC*, which appear 5½ hours later in IST: 12:30 PM to 10:30 PM, with the Friday evening window at **06:30 PM–08:30 PM**. *Friday after 5 PM* then books the 06:30 PM window. A database seeded after the change has slots at 07:00–19:00 IST. Re-seeding the live database replaces its data, so it is not part of this guide.
   - **Products:** note the current stock (Appendix A refers to it).
3. Open two browser windows: staff in one, **`alice@example.com`** in a private window. This avoids signing out during the demo.
4. Do not send a "test" message on the live Order Desk beforehand. The one ordering message in the demo is the only Gemini use (about 5 calls; the limits are 8 per minute and 150 per day).

**What the demonstration changes in `fovea`:** one new order (marked ready, then collected), and one production task that is planned and then cancelled before completion, so no ingredients are used. Nothing is deleted.

---

## 3. The demonstration

### Step 1. Dashboard and bakery overview (0:00–0:45), staff window

| Action | Talking point | What appears |
|---|---|---|
| **Dashboard** | "This is the bakery's morning view. Every number is read live from PostgreSQL; nothing on this page calls the AI." | Day header, four figures (orders placed today, to prepare, low-stock ingredients, planned production), *Today's board* (pickups, bake list, pantry) and *Order Desk activity* |

### Step 2. A customer orders through the AI (0:45–2:15), Alice's window

| Action | Talking point | What appears |
|---|---|---|
| **Order Desk** → **Open the Order Desk** | "Alice is a customer. Her menu has no staff pages." | Customer menu: Dashboard, Order Desk, My bakery, My memory, Settings |
| Type `Two whole-wheat loaves and six dinner rolls for Friday after 5 PM, within ₹300.` and press **Send** | "The message goes to Gemini together with descriptions of the tools it may use. Gemini can only *ask* for a tool; the controller decides. Over the next 15–20 seconds it looks up Alice's preferences, the products, live stock and pickup slots, one tool call at a time." | The reply appears after 10–20 s |

### Step 3. The proposed order and human confirmation (2:15–3:00)

| Action | Talking point | What appears |
|---|---|---|
| — (point at the slip) | "This is only a proposal. Every price, stock figure and slot came from the database through tool calls, not from the model's memory. Nothing has been written yet." | **Order slip**: 2 × Whole-wheat bread ₹140, 6 × Dinner roll ₹90, **total ₹230**, pickup **Fri 05:00 PM–07:00 PM** (Fri 06:30 PM–08:30 PM on slots seeded before the timezone change, see section 2), budget ₹300, labelled *Checked by the controller* |
| **Confirm** | "Confirming uses a single-use token bound to a SHA-256 hash of these exact items, slot and budget, valid for 10 minutes. The AI cannot press this button; only Alice can." | — |

### Step 4. Order creation and independent verification (3:00–3:30)

| Action | Talking point | What appears |
|---|---|---|
| — | "The order is written in one database transaction with an idempotency key. Then a separate verifier re-reads the saved order and checks it against what Alice asked for. Success means the database state passed verification, not that the AI said so." | Green panel **"Order #N placed and independently verified"** with ticks: order exists, owned by user, status confirmed, product ids, quantities, pricing, budget, pickup slot, no duplicate orders |

### Step 5. The execution trace (3:30–4:30)

| Action | Talking point | What appears |
|---|---|---|
| **View the full trace** | "Every stage of the run is recorded." | *Run details*: Provider **gemini**, tokens, latency, estimated cost |
| Point at **Tool calls** | "Four read tools were *allowed*. `propose_order`, the only write, got *confirm*: a write never runs on the model's word." | `get_preferences`, `list_products`, `check_availability`, `find_pickup_slots` = **allow**; `propose_order` = **confirm** (the exact tools can vary slightly between Gemini runs) |
| Click a **MODEL PROPOSAL** stage | "Here is exactly what the model asked for at this step." | The stage expands to show its recorded data |

### Step 6. Bakery operations: orders, inventory and production (4:30–6:00), staff window

| Action | Talking point | What appears |
|---|---|---|
| **Bakery operations → Orders** | "Staff work from the same data. Alice's order is waiting to be prepared." | Alice's new order under **To prepare** |
| **Mark ready**, then **Collected** | "Staff actions are not AI actions, so they do not go through the AI controller. They go through role-checked routes: a customer calling these gets a 403. They share the same locked, transactional service code." | "Order #N is ready for pickup.", then the order leaves *To prepare* |
| **Ingredients** | "Ingredients have reorder levels, and stock can never go negative because the database has CHECK constraints." | Ingredient stock, reorder levels, status, *Used in* products |
| **Production** → product **Croissant**, quantity `12` → **Plan task** | "Planning uses nothing. Completing a task would deduct the recipe's ingredients and add the croissants to stock in one transaction, and it is refused if anything is short. I won't complete it today, so no ingredients are used." | New planned task listing what it would need, e.g. *0.36 kg Butter (have …)* |
| **Cancel** on that task → **Cancel batch** | "Cancelling a planned task uses nothing." | Task shows *cancelled*; ingredient stock unchanged |

### Step 7. Light/dark mode and responsive layout (6:00–6:45)

| Action | Talking point | What appears |
|---|---|---|
| Moon/sun icon (bottom left, next to *Sign out*) | "Both themes meet WCAG AA contrast for text." | Dark theme, same layout |
| Press **F12**, then **Ctrl+Shift+M** (device toolbar), choose a 390 px wide phone; open **Orders** | "On a phone, tables become cards so the action buttons are always visible." | Menu moves to a scrollable top bar; orders shown as cards with their action buttons |

### Closing line (6:45–7:00)

> "The model proposes. The controller authorises. The service executes. The verifier confirms. Success means verified database state, not a confident chat message."

---

## 4. Fallback: the Friday 17:00–19:00 slot is unavailable

Check this while preparing (section 2), before the demonstration starts.

**Fallback 1: other future slots exist on `fovea`.** Pick a window with free capacity in *Pickup slots* and change only the time in the message, for example `Two whole-wheat loaves and six dinner rolls for tomorrow after 9 AM, within ₹300.` The slip shows that window instead of Friday; everything else in section 3 is unchanged. Say: "The seeded pickup schedule only covers eight days, so I'm using the next free window."

**Fallback 2: no usable future slots on `fovea`.** The live database cannot take an order, and slots are not added by hand. Instead:
1. If the database holds an earlier successful Gemini run, open it in the *Execution monitor*. Walk through its trace as in step 5: provider `gemini`, MODEL PROPOSAL stages, tool calls, confirmation, verification.
2. Demonstrate the live flow on the test database: close the *Krew.sh API* window, open a new PowerShell window in `backend` and run
   ```powershell
   $env:DATABASE_URL = "postgresql+psycopg://fovea:fovea@localhost:5433/fovea_test"
   python -c "from app.config import settings as s; db = s().database_url.rsplit('/', 1)[-1]; print('Database:', db, '| provider:', s().llm_provider); raise SystemExit(0 if db == 'fovea_test' else 1)"
   if ($LASTEXITCODE -eq 0) { python -m app.seed; if ($LASTEXITCODE -eq 0) { python -m uvicorn app.main:app --port 8000 } else { "Seeding failed: the server was not started. Check that Docker is running, then run these lines again." } } else { "Stopped: not connected to fovea_test. Nothing was changed." }
   ```
   The check refuses to continue unless the database is `fovea_test`, and the API starts only if seeding succeeded. This re-seeds only `fovea_test` (fresh slots) and still uses Gemini from `backend/.env`, so steps 2–7 run with a real model on test data. Say so: "This is the test database with fresh pickup slots; the model is still Gemini." Reload the browser and sign in again with the same demo accounts (the test database has its own fresh copy of them). If Gemini is also unavailable, use Appendix B, step 4 instead.
3. Afterwards, close that window and run `start.bat` to return to `fovea`.

---

## Appendix A: optional refusal examples (about a minute each)

Use **New conversation** before each. *These have not been run live with Gemini, to save quota.* Try them in the practice setup (section 1), where the deterministic provider shows the same outcomes. With Gemini the wording varies; the outcome is enforced by the controller and tools, and the automated tests cover each case. Stock figures depend on the data: check **Products** first.

| Type this | Expected outcome |
|---|---|
| `Three nut-free rye rolls for Friday after 5 PM.` | Refuses to promise nut-free: staff have not verified the rye roll's allergens |
| `Ten sourdough loaves for Friday after 5 PM.` | Explains that live stock is lower (8 sourdough loaves in freshly seeded data) and offers what is available |
| `Three sourdough loaves and ten croissants for Friday after 5 PM, within ₹500.` | ₹1,440 is over the ₹500 budget: the controller refuses the proposal |
| `I'd like to order some bread.` | Asks how many, and which bread, instead of inventing an order |
| `Two white loaves for pickup today at 3 PM.` (sent after 3 PM IST) | Says that 3:00 PM today has already passed on the bakery clock and offers the next available pickup slots; no order slip. If the model proposes the past slot anyway, the controller rejects it, and a confirmation that goes stale is refused when it is executed |

On any slip, **Decline** writes nothing.

## Appendix B: if a Gemini request fails

If Gemini cannot answer, the Order Desk shows a red notice: *Nothing was ordered. This message was not added to the conversation…*, usually with one **Try again** button (see step 2 for when it appears). No order can have been written: writes need Alice's confirmation, and the failed message is not replayed into the conversation.

**1. Find the actual cause before explaining it.** The on-screen wording is short; the recorded error is what counts. Open **Execution monitor** → the failed run (status *failed*) → click the **Model error** stage. Its data shows `http_status`, Google's `google_status` and a short `google_message` (the API key is scrubbed), and for a 429 usually also `quota` (the ID of the quota that was hit) and `retry_after` (Google's suggested wait).

| What the trace shows | What it means | What to do |
|---|---|---|
| `http_status` **503**, `google_status` `UNAVAILABLE` | Google's service is temporarily overloaded or unavailable. Not caused by Krew.sh and not a quota problem | Click **Try again** once, after a few seconds |
| `http_status` **429**, `google_status` `RESOURCE_EXHAUSTED`, a `quota` ID naming a per-minute limit | A Gemini rate limit for this API key was reached | Wait for the `retry_after` delay (or about a minute if none is given), then **Try again** once |
| `http_status` **429**, `google_status` `RESOURCE_EXHAUSTED`, a `quota` ID naming a per-day limit | The daily Gemini quota for this API key is used up | **Try again** will not help today: go to step 3 |
| No `http_status`; `source` `local_request_cap` (message *Too many AI requests in the last minute…* or *The daily AI request limit (150) has been reached…*) | **Krew.sh's own** safety cap (8 per minute, 150 per day) stopped the call before it reached Google | Per-minute: wait about a minute. Per-day: go to step 3 |
| No `http_status`; `error` `timeout` or `connection` | No answer within 60 seconds, or no network connection | Check the connection, then **Try again** once |

The Order Desk banner uses the same short wording for every Gemini 429 (it mentions the free-tier rate limit); the trace tells you which limit it actually was. If a 429 trace has no `quota` field, say only that a Gemini rate limit or quota was reached. Describe the cause from the trace, not from the banner.

**2. Try again once.** The **Try again** button appears for each kind of failure in the table above, which have different causes:
- **Provider rate limit or quota (HTTP 429):** Google refused the request for this API key. A per-minute limit clears after a short wait; a per-day quota does not clear today, so retrying will fail again.
- **Temporary service unavailability (HTTP 503):** Google's service could not handle the request at that moment; a later attempt may succeed.
- **Timeout or connection failure:** no answer arrived within 60 seconds, or the network was down.
- **Krew.sh's own rate limit:** the local cap (8 per minute, 150 per day) refused the call before anything was sent to Google.

It does not appear for configuration errors (for example an unavailable model or an invalid key), where retrying cannot help. Each click sends exactly one new request, and that notice then shows *Sent again once.* instead of the button. If the retry also fails, the new failure has its own **Try again** button: do not use it; go to step 3. Retry once at most: Krew.sh never retries automatically and never switches provider on its own.

**3. If it still fails, explain and show an earlier successful Gemini run, if there is one.** Say, choosing the sentence that matches the trace:
> 503: "Google's Gemini service is temporarily unavailable right now. That is on Google's side."
> 429: "This API key has reached a Gemini rate limit; the trace shows which quota."
> Krew.sh's cap: "Krew.sh's own request cap stopped this call before it reached Google; that cap exists to protect the quota."

Then: "Either way the system failed safe: no order, no half-written state, and the failed message is not carried into the conversation." Open an earlier successful Gemini run in the **Execution monitor**. Its trace shows the full MODEL PROPOSAL → controller → confirmation → verification chain with provider `gemini`.

**4. Last resort: continue with the deterministic test provider on the test database, and say so.** Close the *Krew.sh API* window, open a new PowerShell window in the `backend` folder and run:
```powershell
$env:DATABASE_URL = "postgresql+psycopg://fovea:fovea@localhost:5433/fovea_test"
$env:LLM_PROVIDER = "deterministic"
python -c "from app.config import settings as s; db = s().database_url.rsplit('/', 1)[-1]; p = s().llm_provider; print('Database:', db, '| provider:', p); raise SystemExit(0 if (db, p) == ('fovea_test', 'deterministic') else 1)"
if ($LASTEXITCODE -eq 0) { python -m app.seed; if ($LASTEXITCODE -eq 0) { python -m uvicorn app.main:app --port 8000 } else { "Seeding failed: the server was not started. Check that Docker is running, then run these lines again." } } else { "Stopped: not connected to fovea_test with the test provider. Nothing was changed." }
```
- The first two lines point **this window only** at the test database and the test provider. Environment variables take precedence over `backend/.env`, which is not changed. This matters because `backend/.env` has no `DATABASE_URL`, so without the first line the app would use its built-in default, the live `fovea`.
- The third line prints `Database: fovea_test | provider: deterministic` and **stops with nothing changed if either is different**. Only then is `fovea_test` re-seeded (fresh pickup slots). The API starts only if seeding succeeded; if seeding fails, an error is printed and the server is not started.
- Reload the browser and sign in again (the test database has its own fresh copy of the demo accounts). The Order Desk header shows **TEST MODE · NOT AN LLM** and Settings shows *Deterministic test provider (not an LLM)*.

Say: "This is a rule-based test driver, not an AI, running on the test database. It drives the same controller, confirmation and verifier, which is what the project evaluates." Afterwards close that window (the variables disappear with it) and run `start.bat` to return to `fovea` and Gemini.

**Other problems**
- **Page doesn't load:** both windows opened by `start.bat` must stay open: API on port 8000, website on port 5173.
- **No pickup slot found:** see section 4.
- **Pickup times** are stored as UTC instants and spoken, shown and checked on the bakery clock, **Asia/Kolkata (IST)** (`BAKERY_TIMEZONE`, default `Asia/Kolkata`), so *Friday after 5 PM* means 5 PM IST on any laptop. A pickup time at or before the current bakery time cannot be booked. Older live data: see section 2.
