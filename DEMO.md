# Fovea demo script (about 10 minutes)

**One-line pitch:** *Fovea lets an AI agent take real actions, but the AI can never authorise itself. A controller checks every action, the customer confirms the exact order, and a verifier checks what was actually saved.*

Open **http://localhost:5173**. All demo accounts use the password **`fovea-demo-123`**.

The agent runs on a real Gemini model, so its wording differs each time and a reply can take 10–15 seconds. That is normal. Leave about 20 seconds between messages: the free Gemini tier limits requests per minute. If the main model is busy, Fovea switches to a lighter one automatically.

---

## Part 1: The happy path (customer: Alice)

Sign in as **`alice@example.com`**.

1. **Memory** page. Point out what the agent knows about Alice: she prefers whole-wheat bread, usually spends up to ₹600 and likes Friday evening pickup.
   > "This memory belongs only to Alice. She can edit, withdraw or delete any entry, and her current request always wins over it."

2. **Agents** → **Bakery Ordering Agent** → **Open**. Type:
   > `I want two nut-free loaves and six rolls for Friday after 5 PM, within ₹300.`

3. The agent shows an **order proposal**: 2 × whole-wheat bread and 6 × dinner rolls, **₹230**, Friday 18:00.
   > "It chose whole-wheat because that's Alice's preference. Every price and stock figure came from the bakery system, not from the AI. Nothing has been ordered yet."

4. Click **Confirm**. A green box appears: **"Order placed and independently verified"**, with 10 green checks.
   > "The verifier re-read the saved order from the database: products, quantities, prices, pickup slot, budget, allergens and duplicates. The AI's own message doesn't count as proof."

5. Click **View full trace**. Walk down the timeline: request → memory → inventory → documents → capacity → price → proposal → policy validation → customer confirmation → order created → verification passed. Click any stage to show the real data it saw.

## Part 2: The agent refuses when it should

Click **New conversation** before each of these.

| Type this | What happens | Say |
|---|---|---|
| `Three nut-free rye rolls for Friday after 5 PM.` | Refuses to promise they're nut-free | "Staff haven't verified the allergens for rye rolls, so the agent won't make that promise." |
| `Ten sourdough loaves for Friday after 5 PM.` | Explains only 8 are in stock and offers 8 instead | "It checked live stock instead of guessing." |
| `Three sourdough loaves and ten croissants for Friday after 5 PM, within ₹500.` | Says ₹1,440 is over the ₹500 budget | "The budget is enforced by the controller, not just by the AI's judgement." |
| `I'd like to order some bread.` | Suggests whole-wheat (Alice's preference) and asks how many | "Missing information means a question, not a made-up order." |

**Optional:** on a proposal, click **Decline**. The **Business → Orders** page shows nothing was written.

## Part 3: The staff view

Sign out (bottom left) and sign in as **`staff@example.com`**.

1. **Business → Products.** Show the **Seeded rye roll**, marked *unverified*. Click **Verify allergens**.
   > "Only staff can certify allergens. If Alice asks again, the agent can now include rye rolls, because a human verified them."

2. **Business → Orders.** Alice's verified order from Part 1 is listed here.

3. **Agents → Configure.** Untick **cancel_order** under *Allowed write actions* and save.
   > "Configuration is versioned. This creates version 2; past runs keep the version they ran with."

4. **Execution monitor.** Every run is listed with status, provider, config version and latency. Open a rejected or refused run to show the exact reason.

5. **Evaluation → Run evaluation** (about 2 minutes). This replays the 15 scenarios from the research protocol from a fresh database each time and shows a metrics table and chart.
   > "A conventional order form (B0) causes policy violations and duplicate orders. The controlled agent (C0–C3) has none. With memory (C2/C3), every scenario passes."
   >
   > The evaluation uses the deterministic test provider so its results are reproducible. The page labels this.

6. **Overview.** All the numbers come from the live database.

## Closing line

> "The model proposes. The controller authorises. The service executes. The verifier confirms. Success means verified database state, not a confident chat message."

---

### If something goes wrong

- **"The model is rate-limited" or an API error:** wait 30 seconds and send the message again. That's the free Gemini tier.
- **Page doesn't load:** both terminals must be running: `uvicorn app.main:app --port 8000` in `backend`, and `npm run dev` in `frontend`.
- **Reset everything to a clean demo state:** in `backend`, run `python -m app.seed`.
