# Krew.sh frontend

The web interface for Krew.sh: a single-page app built with React 19, TypeScript, Vite 8 and Tailwind CSS 4. It holds no business logic of its own. Every number and every action goes through the FastAPI backend, which runs the controller, the services and the verifier. The frontend shows what the backend decided.

For setup, architecture and limitations, see the [main README](../README.md). For a guided tour of the product, see the [demonstration guide](../DEMO.md), and for planned work, the [product roadmap](../docs/IMPLEMENTATION_ROADMAP.md).

## Running it

The usual way is `start.bat` (Windows) or `bash start.sh` (macOS or Linux) in the project root, which starts the database, the API and this frontend together. To run the frontend on its own, the API must already be running on port 8000. From the project root, in PowerShell or any other terminal:

```bash
cd frontend
npm install        # first time only
npm run dev        # http://localhost:5173
```

| Command | What it does |
|---|---|
| `npm run dev` | Vite development server on port 5173, with hot reload |
| `npm run build` | Type-checks with `tsc -b`, then builds static files into `dist/` |
| `npm run preview` | Serves the built `dist/` locally |
| `npm run lint` | Runs `oxlint` (rules in `.oxlintrc.json`) |

The project was developed with Node.js 26.15 and npm 11.21. The Docker image builds with Node 22 (`Dockerfile`).

**How requests reach the API.** All requests go to paths starting with `/api`. During development, Vite forwards them to `http://localhost:8000` (`vite.config.ts`, for both `dev` and `preview`). In Docker, the built files are served by nginx, which forwards `/api/` to the `backend` container with a 300-second read timeout and sends every other path to `index.html` so client-side routes work (`nginx.conf`).

## Structure

```
src/
  main.tsx            entry point; applies the saved theme before the first render
  App.tsx             sign-in gate, sidebar with staff and customer menus, routes, theme toggle
  index.css           Tailwind, the bakery colour palette, light and dark theme overrides
  lib/api.ts          fetch wrapper, login token, ₹ formatting, bakery-clock date formatting
  lib/hooks.ts        useResource: loads one API path with loading, error and reload state
  lib/photos.ts       maps products to the photos in public/photos
  components/ui.tsx   shared building blocks (Button, Card, Table, Tabs, Badge, Stat, NumberField,
                      confirmation dialog)
  components/art.tsx  product thumbnails and small decorative graphics
  pages/              one file per screen (below)
public/
  photos/             product photos; licence and sources in photos/CREDITS.md
```

## Pages

The sidebar label is what users see; the file name is older and was kept to avoid churn.

| Route | File | Shown as | Who sees it | What it does | API it uses |
|---|---|---|---|---|---|
| `/` | `Overview.tsx` | Dashboard | everyone; staff and customers get different views | **Staff** (`StaffDashboard`): orders placed today, orders to prepare, low-stock ingredients, planned production; *Today's board* (pickups, bake list, pantry); *Order Desk activity* (conversation statistics, runs per day, recent conversations). **Customers** (`CustomerDashboard`): *Your pickups* (their own orders) and the products on offer | Staff: `/orders`, `/ingredients`, `/production`, `/stats`, `/runs`. Customers: `/orders`, `/products`. Both: `/agents` (for the Order Desk link) |
| `/agents` | `Agents.tsx` | Order Desk | everyone | Lists the ordering agent; staff can open **Configure**, which saves a new configuration version | `/agents`, `/agents/{id}/versions`, `/agents/{id}/config` |
| `/agents/:id` | `Workspace.tsx` | Order Desk conversation | everyone | Chat with the agent, the order slip with **Confirm** / **Decline**, the verification result, and a link to the trace. Shows a *Test mode · not an LLM* badge when the deterministic provider is active, and a "Nothing was ordered" notice with one **Try again** when the model call fails | `/agents/{id}/chat`, `/confirmations`, `/confirmations/{token}/decline`, `/products`, `/settings` |
| `/business` | `Business.tsx` | Bakery operations (staff) / My bakery (customers) | everyone; staff see more tabs | Tabs. Staff: Orders, Production, Ingredients, Products, Pickup slots, Documents. Customers: Orders (their own), Products, Pickup slots, Documents | `/orders`, `/production`, `/ingredients`, `/products`, `/slots`, `/documents` |
| `/runs`, `/runs/:id` | `Monitor.tsx` | Execution monitor | staff in the menu; customers reach their own runs through trace links | Run list, and for one run: the execution timeline, run details (provider, model, tokens, cost) and every tool call with the controller's decision | `/runs`, `/runs/{id}` |
| `/memory` | `Memory.tsx` | Memory / My memory | everyone (users see only their own) | Add, edit, withdraw and delete stored preferences | `/memories` |
| `/evaluation` | `Evaluation.tsx` | Evaluation | staff | Runs the evaluation (deterministic test provider), shows metrics by condition and per scenario, and lets staff approve or reject reflections | `/evaluations`, `/reflections` |
| `/settings` | `Settings.tsx` | Settings | everyone | Active model provider and the `LLM_PROVIDER` setting, confirmation expiry, the signed-in user, light/dark toggle | `/settings` |
| any path when signed out | `Login.tsx` | Sign in | everyone | Email and password sign-in | `/auth/login` |

Hiding a page or a button is only for convenience. The backend enforces permissions itself: staff-only routes return 403 for customers, whatever the UI shows.

## How the frontend works

- **Signing in.** `Login.tsx` posts the email and password to `/api/auth/login` and stores the returned JWT in `localStorage` under `fovea.token`. `lib/api.ts` adds it as a bearer token to every request. When the API answers 401, the token is cleared and the browser returns to `/login`. (Keeping the token in `localStorage` is one of the known limitations listed in the main README.)
- **Loading data.** Pages call `useResource(path)`, which returns `data`, `loading`, `error` and `reload`. After an action (for example **Mark ready**), the page calls `reload` so the screen shows what the database now holds.
- **Staff and customer views.** `App.tsx` chooses the menu from the user's role (`isStaff`: every role except `customer`). `Business.tsx` chooses its tabs the same way.
- **Confirmation dialogs.** Actions that cannot be undone, such as cancelling an order, marking a no-show, and completing or cancelling a production task, ask for confirmation through `useConfirm()` from `components/ui.tsx`. This browser dialog is separate from the agent's bound confirmation token: an order proposed by the agent is confirmed with **Confirm** on the order slip, which calls `/api/confirmations`.
- **Money and time.** Amounts arrive in paise and are shown in rupees with Indian digit grouping (`inr` in `lib/api.ts`). Pickup slots are stored as UTC instants and always shown on the "bakery clock" (`BAKERY_CLOCK` in `lib/api.ts`), the bakery timezone that `main.tsx` reads from `/api/health` before the first render (default `Asia/Kolkata`), so a 5 PM slot reads 05:00 PM on any laptop. Other timestamps use the viewer's local time.
- **Themes and layout.** The light bakery theme is the default. The sidebar toggle switches to dark mode and saves the choice under `fovea.theme`. Below the `md` breakpoint the sidebar becomes a scrollable top bar, and the Orders and Production tables become cards so their action buttons stay visible on a 390 px phone.

## Testing

There are no frontend unit tests. Quality checks are TypeScript type-checking (`npm run build`) and `npm run lint`, which reports 15 non-blocking warnings and no errors. The UI flows were checked by hand and with scripted headless-browser walkthroughs during milestones A4 and A5; those scripts are not part of the repository. Backend behaviour, including the API the frontend calls, is covered by the pytest suite in `backend/tests`.
