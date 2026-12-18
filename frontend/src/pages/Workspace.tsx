import { createContext, useContext, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowUp, Loader2 } from "lucide-react";
import { api, inr, slotTime, slotWhen } from "../lib/api";
import { useResource } from "../lib/hooks";
import { Badge, Button, Card, CardHeader, ErrorNote, Spinner, StatusBadge, Textarea } from "../components/ui";
import { useUser } from "../App";
import { Monogram, ProductThumb } from "../components/art";
import { PHOTOS } from "../lib/photos";
import { Pipeline, type StepState } from "../components/pipeline";
import type { Actor } from "../components/actors";

// product id -> SKU, used only to pick the right photo for each line of an order slip
const SkuCtx = createContext<Record<number, string>>({});

type Proposal = { token: string; kind: string; args: any; quote?: { items: any[]; total_cents: number }; slot?: { starts_at: string; ends_at: string } };
type Turn = { role: "user" | "agent"; text: string; runId?: number; status?: string; proposal?: Proposal; result?: any; error?: string; failure?: Failure };
// A message the model never answered: shown with a notice, kept out of the conversation, retried only by hand.
type Failure = { message: string; text: string; retryable: boolean; retried?: boolean };

const EXAMPLES = [
  "I want two nut-free loaves and six rolls for Friday after 5 PM, within ₹300.",
  "Three nut-free rye rolls for Friday after 5 PM.",
  "Ten sourdough loaves for Friday after 5 PM.",
  "I'd like to order some bread.",
];

export default function Workspace() {
  const { id } = useParams();
  const agents = useResource<any[]>("/agents");
  const settings = useResource<any>("/settings");
  const products = useResource<any[]>("/products");
  const skus = Object.fromEntries((products.data ?? []).map((p) => [p.id, p.sku]));
  const provider: string = settings.data?.active_provider ?? "…";
  const agent = agents.data?.find((a) => String(a.id) === id);
  const initial = useUser().name.slice(0, 1);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [lastRun, setLastRun] = useState<number | null>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [turns]);

  // A ref, not state: it blocks a second send in the same instant, so one click sends exactly one request.
  const inFlight = useRef(false);
  const send = async (text: string, retryOf?: number) => {
    if (!text.trim() || inFlight.current) return;
    inFlight.current = true;
    if (retryOf === undefined) {
      setInput("");
      setTurns((t) => [...t, { role: "user", text }]);
    } else {
      setTurns((t) => t.map((x, k) => (k === retryOf && x.failure ? { ...x, failure: { ...x.failure, retried: true } } : x)));
    }
    setBusy(true);
    try {
      const r = await api(`/agents/${id}/chat`, { method: "POST", json: { message: text, continue_run_id: lastRun } });
      if (r.provider_error) {
        // The model never answered, so lastRun stays on the last good reply: the failed text is not replayed.
        setTurns((t) => [...t, { role: "agent", text: "", runId: r.run_id, failure: { message: r.reply, text, retryable: r.provider_error.retryable } }]);
      } else {
        setLastRun(r.run_id);
        setTurns((t) => [...t, { role: "agent", text: r.reply ?? (r.proposal ? "Here is the order I can place. Please check it before confirming." : ""), runId: r.run_id, status: r.status, proposal: r.proposal }]);
      }
    } catch (e) {
      setTurns((t) => [...t, { role: "agent", text: "", failure: { message: e instanceof Error ? e.message : "Request failed", text, retryable: true } }]);
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };

  const decide = async (i: number, accept: boolean) => {
    const turn = turns[i];
    if (!turn.proposal) return;
    try {
      const result = accept
        ? await api("/confirmations", { method: "POST", json: { token: turn.proposal.token, args: turn.proposal.args } })
        : await api(`/confirmations/${turn.proposal.token}/decline`, { method: "POST" });
      setTurns((t) => t.map((x, k) => (k === i ? { ...x, result, status: accept ? result.status : "declined" } : x)));
      setLastRun(null);
    } catch (e) {
      setTurns((t) => t.map((x, k) => (k === i ? { ...x, error: e instanceof Error ? e.message : "Confirmation failed" } : x)));
    }
  };

  if (agents.loading) return <Spinner />;
  if (!agent) return <ErrorNote error="Agent not found." />;
  return (
    <SkuCtx.Provider value={skus}>
    <div className="grid gap-6 lg:grid-cols-[1fr_290px]">
      <Card className="flex h-[calc(100dvh-7rem)] flex-col overflow-hidden">
        <div className="flex items-center gap-3 border-b border-zinc-200 px-5 py-4 dark:border-zinc-800">
          <Monogram className="size-11 text-sm" />
          <div className="min-w-0">
            <h1 className="font-display text-2xl font-medium leading-tight">Order Desk</h1>
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-sm text-zinc-500">
              <span>Your bakery's ordering desk</span>
              {/* Which model replies is shown in Settings and in each run's trace. The rule-based test provider is
                  still flagged here, because its replies must never pass for an AI model's. */}
              {provider.startsWith("Deterministic") && <span title={provider} className="label-caps rounded-sm border border-amber-300 bg-amber-50 px-1.5 py-px text-[10px] text-amber-800 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200">Test mode · not an LLM</span>}
            </div>
          </div>
          {lastRun && <Button variant="secondary" size="sm" className="ml-auto" onClick={() => { setLastRun(null); setTurns([]); }}>New conversation</Button>}
        </div>
        <div className="flex-1 space-y-5 overflow-y-auto bg-paper/60 px-5 py-6 dark:bg-zinc-950">
          {turns.length === 0 && (
            <div className="mx-auto max-w-xl pt-2">
              <div className="relative overflow-hidden rounded-xl">
                <img src={PHOTOS.christmas} alt="Gingerbread and hot chocolate on a festive table" className="h-40 w-full object-cover" />
                <div className="absolute inset-0 bg-gradient-to-t from-zinc-950/70 via-zinc-950/10 to-transparent" />
                <p className="absolute bottom-4 left-5 font-display text-3xl font-medium text-vanilla">What can we bake for you?</p>
              </div>
              <p className="mt-4 text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">Tell us in your own words. We check live stock, prices and pickup times, then write out an order slip. <span className="font-medium text-zinc-800 dark:text-zinc-200">Nothing is ordered until you confirm it.</span></p>
              <div className="label-caps mt-6 text-[10px] text-zinc-500">Try one of these</div>
              <div className="mt-2 grid gap-2 sm:grid-cols-2">
                {EXAMPLES.map((e) => <button key={e} onClick={() => send(e)} className="rounded-xl border border-crumb bg-vanilla px-3.5 py-3 text-left text-[13px] leading-snug text-zinc-700 transition-all hover:-translate-y-px hover:border-brand-300 hover:shadow-sm dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-brand-700">{e}</button>)}
              </div>
            </div>
          )}
          {turns.map((t, i) => <Message key={i} turn={t} busy={busy} onRetry={() => t.failure && send(t.failure.text, i)} initial={initial} onDecide={(ok) => decide(i, ok)} />)}
          {busy && <div className="flex items-center gap-2 pl-11 text-sm text-zinc-500"><Loader2 className="size-4 animate-spin text-crust-500" />Checking the shelves and pickup times…</div>}
          <div ref={end} />
        </div>
        <form className="flex items-end gap-2 border-t border-crumb bg-vanilla p-3 dark:border-zinc-800 dark:bg-zinc-900" onSubmit={(e) => { e.preventDefault(); send(input); }}>
          <Textarea rows={1} value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); } }} placeholder="Write your order… e.g. two loaves for Friday evening" className="min-h-10 resize-none rounded-xl" aria-label="Message" />
          <Button className="size-10 shrink-0 rounded-xl px-0" loading={busy} disabled={!input.trim()} aria-label="Send"><ArrowUp className="size-4" /></Button>
        </form>
      </Card>
      <aside className="space-y-4 lg:sticky lg:top-9 lg:self-start">
        <Card>
          <CardHeader title={turns.length ? "This order, step by step" : "How every order is checked"} description={turns.length ? "Live from this conversation" : "The model can only suggest. It never places an order itself."} />
          <div className="p-5"><Pipeline {...pipelineFor(turns, busy)} /></div>
          {(lastRun || turns.some((t) => t.runId)) && (
            <Link to={`/runs/${lastRun ?? [...turns].reverse().find((t) => t.runId)!.runId}`} className="flex items-center justify-between border-t border-crumb px-5 py-3 text-xs font-medium text-brand-700 transition-colors hover:bg-beige/60 dark:border-zinc-800 dark:text-brand-300 dark:hover:bg-zinc-800">
              Open the full execution trace<span aria-hidden>→</span>
            </Link>
          )}
        </Card>
        <p className="px-1 text-[11px] leading-relaxed text-zinc-500">Prices, stock and pickup slots always come from the bakery's live records, never from the model.</p>
      </aside>
    </div>
    </SkuCtx.Provider>
  );
}

function Message({ turn, busy, onRetry, initial, onDecide }: { turn: Turn; busy: boolean; onRetry: () => void; initial: string; onDecide: (ok: boolean) => void }) {
  if (turn.role === "user") return (
    <div className="flex justify-end gap-3">
      <div className="max-w-[78%] rounded-2xl rounded-tr-md bg-brand-700 px-4 py-2.5 text-sm leading-relaxed text-vanilla shadow-sm shadow-brand-900/15 dark:bg-brand-800">{turn.text}</div>
      <span className="grid size-8 shrink-0 place-items-center rounded-full bg-beige font-display text-sm font-semibold text-zinc-700 ring-1 ring-crumb dark:bg-zinc-800 dark:text-zinc-200 dark:ring-zinc-700">{initial}</span>
    </div>
  );
  const p = turn.proposal;
  return (
    <div className="flex gap-3">
      <Monogram className="size-8 text-[10px]" />
      <div className="min-w-0 max-w-[85%] flex-1 space-y-2">
        <div className="label-caps text-[10px] text-crust-500">Order Desk</div>
        {turn.failure && <FailureNote failure={turn.failure} runId={turn.runId} busy={busy} onRetry={onRetry} />}
        {turn.error ? <ErrorNote error={turn.error} /> : turn.text && <div className="whitespace-pre-line rounded-2xl rounded-tl-md border border-crumb bg-vanilla px-4 py-2.5 text-sm leading-relaxed shadow-sm shadow-crust-500/5 dark:border-zinc-700 dark:bg-zinc-900">{turn.text}</div>}
        {turn.status && !p && <div className="flex items-center gap-3 text-xs text-zinc-500"><StatusBadge status={turn.status} />{turn.runId && <Link to={`/runs/${turn.runId}`} className="underline-offset-4 hover:underline">trace #{turn.runId}</Link>}</div>}
        {p && (
          <div data-slip className="raised overflow-hidden rounded-xl border border-crumb bg-ivory dark:border-zinc-700 dark:bg-zinc-900">
            <div className="perforated h-2" />
            <div className="flex items-baseline justify-between gap-3 px-5 pb-2 pt-2">
              <span className="font-display text-xl font-medium">{p.kind === "cancel_order" ? "Cancellation slip" : "Order slip"}</span>
              <span className="inline-flex items-center gap-1 rounded-full bg-controller-soft px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-controller ring-1 ring-inset ring-controller/30 dark:bg-controller/20">7 checks passed</span>
            </div>
            {p.quote ? (
              <div className="px-5 pb-4 text-sm">
                <div className="border-t border-dashed border-zinc-300 pt-2 dark:border-zinc-700">{p.quote.items.map((it) => <QuoteLine key={it.product_id} item={it} />)}</div>
                <div className="mt-2 flex items-baseline justify-between border-t border-dashed border-zinc-300 pt-2 dark:border-zinc-700"><span className="label-caps text-zinc-500">Total</span><span className="font-display text-2xl num">{inr(p.quote.total_cents)}</span></div>
                <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs text-zinc-600">
                  <dt className="text-zinc-500">Pickup</dt><dd>{slotWhen(p.slot?.starts_at)}–{p.slot && slotTime(p.slot.ends_at)}</dd>
                  {p.args.budget_cents && <><dt className="text-zinc-500">Budget</dt><dd>{inr(p.args.budget_cents)}</dd></>}
                  {p.args.avoid_allergens?.length > 0 && <><dt className="text-zinc-500">Free of</dt><dd>{p.args.avoid_allergens.join(", ")} (verified products only)</dd></>}
                </dl>
              </div>
            ) : <div className="border-t border-dashed border-zinc-300 px-5 py-3 text-sm dark:border-zinc-700">Cancel order #{p.args.order_id}</div>}
            {!turn.result ? (
              <div className="flex gap-2 border-t border-zinc-200 px-5 py-3 dark:border-zinc-800">
                <Button size="sm" onClick={() => onDecide(true)}>Confirm</Button>
                <Button size="sm" variant="secondary" onClick={() => onDecide(false)}>Decline</Button>
              </div>
            ) : <Result result={turn.result} runId={turn.runId} />}
          </div>
        )}
      </div>
    </div>
  );
}

function QuoteLine({ item }: { item: { product_id: number; name: string; quantity: number; subtotal_cents: number } }) {
  const sku = useContext(SkuCtx)[item.product_id];
  return (
    <div className="flex items-center justify-between gap-3 py-1.5">
      <span className="flex items-center gap-3">{sku && <ProductThumb sku={sku} name={item.name} size="sm" />}<span><span className="font-display text-base num">{item.quantity}</span> × {item.name}</span></span>
      <span className="num">{inr(item.subtotal_cents)}</span>
    </div>
  );
}

function Result({ result, runId }: { result: any; runId?: number }) {
  if (result.status === "declined") return <div className="border-t border-zinc-200 px-5 py-3 text-xs text-zinc-500 dark:border-zinc-800">Declined. Nothing was written.</div>;
  const ok = result.status === "succeeded";
  return (
    <div className={`border-t px-5 py-3 text-sm ${ok ? "border-brand-200 bg-brand-50 dark:border-brand-800 dark:bg-brand-900/30" : "border-red-200 bg-red-50 dark:border-red-900 dark:bg-red-950/40"}`}>
      <div className={`font-display text-base font-medium ${ok ? "text-brand-800 dark:text-brand-200" : "text-red-700 dark:text-red-200"}`}>{ok ? `Order #${result.order.id} placed and independently verified` : result.reason ?? "Verification failed"}</div>
      {result.verification && <div className="mt-2 flex flex-wrap gap-1">{result.verification.checks.map((c: any) => <Badge key={c.check} tone={c.passed ? "green" : "red"}>{c.passed ? "✓" : "✗"} {c.check.replace(/_/g, " ")}</Badge>)}</div>}
      {runId && <Link to={`/runs/${runId}`} className="-mx-1 mb-[-6px] mt-0.5 inline-block px-1 py-1.5 text-xs text-brand-700 underline-offset-4 hover:underline">View the full trace</Link>}
    </div>
  );
}

function FailureNote({ failure, runId, busy, onRetry }: { failure: Failure; runId?: number; busy: boolean; onRetry: () => void }) {
  return (
    <div role="alert" data-failure className="rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-100">
      <div className="font-medium">{failure.message}</div>
      <div className="mt-1 text-xs">Nothing was ordered. This message was not added to the conversation, so your next message carries on from the last successful reply.</div>
      <div className="mt-2 flex items-center gap-3 text-xs">
        {failure.retryable && !failure.retried && <Button size="sm" variant="secondary" disabled={busy} onClick={onRetry}>Try again</Button>}
        {failure.retried && <span>Sent again once.</span>}
        {runId && <Link to={`/runs/${runId}`} className="underline-offset-4 hover:underline">trace #{runId}</Link>}
      </div>
    </div>
  );
}

/** Derives each actor's state from the latest turn, so the side panel narrates what actually happened. */
function pipelineFor(turns: Turn[], busy: boolean): { states: Record<Actor, StepState>; notes: Partial<Record<Actor, string>> } {
  const idle: Record<Actor, StepState> = { model: "idle", controller: "idle", service: "idle", verifier: "idle" };
  if (busy) return { states: { ...idle, model: "active" }, notes: { model: "Reading your request and choosing what to check…" } };
  const t = [...turns].reverse().find((x) => x.role === "agent");
  if (!t) return { states: idle, notes: {} };
  if (t.failure) return { states: { ...idle, model: "blocked" }, notes: { model: "The model did not answer, so nothing was proposed or ordered." } };
  const r = t.result;
  if (r?.status === "succeeded") {
    const checks = r.verification?.checks?.length;
    return { states: { model: "done", controller: "done", service: "done", verifier: "done" },
      notes: { model: "Proposed the order slip you saw.", controller: "All seven checks passed, then you confirmed.", service: `Order #${r.order?.id} written once, in one transaction.`, verifier: checks ? `${checks} independent checks passed on the saved order.` : "The saved order matches what you confirmed." } };
  }
  if (r?.status === "declined") return { states: { model: "done", controller: "done", service: "idle", verifier: "idle" }, notes: { model: "Proposed an order slip.", controller: "Checks passed.", service: "You declined, so nothing was written." } };
  if (r) return { states: { model: "done", controller: "done", service: "done", verifier: "blocked" }, notes: { verifier: r.reason ?? "Verification failed." } };
  if (t.proposal) return { states: { model: "done", controller: "done", service: "active", verifier: "idle" },
    notes: { model: "Proposed the order slip.", controller: "All seven checks passed. Nothing is written yet.", service: "Waiting for you to confirm the exact slip.", verifier: "Will re-read the order once it is saved." } };
  if (t.status === "refused" || t.status === "rejected") return { states: { model: "done", controller: "blocked", service: "idle", verifier: "idle" }, notes: { model: "Proposed a step.", controller: "Stopped the request before anything was written.", service: "Nothing to execute." } };
  if (t.status === "clarification") return { states: { model: "done", controller: "done", service: "idle", verifier: "idle" }, notes: { model: "Needs more details before proposing an order.", controller: "Asked you to clarify instead of guessing." } };
  return { states: { model: "done", controller: "done", service: "done", verifier: "idle" }, notes: { model: "Answered from live records.", controller: "Every lookup was allowed.", service: "Read stock, prices and slots.", verifier: "No order was written, so there is nothing to verify." } };
}
