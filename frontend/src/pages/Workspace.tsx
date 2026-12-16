import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowUp, Bot, CheckCircle2, ShieldCheck, Sparkles, User as UserIcon, XCircle } from "lucide-react";
import { api, eur, when } from "../lib/api";
import { useResource } from "../lib/hooks";
import { Badge, Button, Card, CardHeader, ErrorNote, Spinner, StatusBadge, Textarea } from "../components/ui";

type Proposal = { token: string; kind: string; args: any; quote?: { items: any[]; total_cents: number }; slot?: { starts_at: string; ends_at: string } };
type Turn = { role: "user" | "agent"; text: string; runId?: number; status?: string; proposal?: Proposal; result?: any; error?: string; failure?: Failure };
// A message the model never answered: shown with a notice, kept out of the conversation, retried only by hand.
type Failure = { message: string; text: string; retryable: boolean; retried?: boolean };

const EXAMPLES = [
  "I want two nut-free loaves and six rolls for Friday after 5 PM, within €20.",
  "Three nut-free rye rolls for Friday after 5 PM.",
  "Ten sourdough loaves for Friday after 5 PM.",
  "I'd like to order some bread.",
];

export default function Workspace() {
  const { id } = useParams();
  const agents = useResource<any[]>("/agents");
  const settings = useResource<any>("/settings");
  const agent = agents.data?.find((a) => String(a.id) === id);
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
    <div className="grid gap-6 lg:grid-cols-[1fr_300px]">
      <Card className="flex h-[calc(100dvh-7rem)] flex-col">
        <div className="flex items-center gap-3 border-b border-zinc-100 px-5 py-3 dark:border-zinc-800">
          <div className="grid size-9 place-items-center rounded-lg bg-brand-50 text-brand-700 dark:bg-brand-700/20"><Bot className="size-4" /></div>
          <div className="min-w-0"><div className="text-sm font-semibold">{agent.name}</div><div className="truncate text-xs text-zinc-500">Config v{agent.version} · {settings.data?.active_provider ?? "…"}</div></div>
          {lastRun && <Button variant="ghost" size="sm" className="ml-auto" onClick={() => { setLastRun(null); setTurns([]); }}>New conversation</Button>}
        </div>
        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-5">
          {turns.length === 0 && (
            <div className="mx-auto max-w-md pt-8 text-center">
              <Sparkles className="mx-auto size-6 text-brand-600" />
              <p className="mt-3 text-sm font-medium">Order in plain language</p>
              <p className="mt-1 text-sm text-zinc-500">The agent checks live stock, prices and pickup capacity, then shows you an exact proposal. Nothing is ordered until you confirm.</p>
              <div className="mt-5 grid gap-2">{EXAMPLES.map((e) => <button key={e} onClick={() => send(e)} className="rounded-lg border border-zinc-200 px-3 py-2 text-left text-sm hover:border-brand-500 dark:border-zinc-800">{e}</button>)}</div>
            </div>
          )}
          {turns.map((t, i) => <Message key={i} turn={t} busy={busy} onRetry={() => t.failure && send(t.failure.text, i)} onDecide={(ok) => decide(i, ok)} />)}
          {busy && <div className="flex items-center gap-2 text-sm text-zinc-500"><span className="size-2 animate-pulse rounded-full bg-brand-500" />Agent is checking live data…</div>}
          <div ref={end} />
        </div>
        <form className="flex gap-2 border-t border-zinc-100 p-3 dark:border-zinc-800" onSubmit={(e) => { e.preventDefault(); send(input); }}>
          <Textarea rows={1} value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); } }} placeholder="Describe your order…" className="min-h-10 resize-none" aria-label="Message" />
          <Button className="size-10 shrink-0 px-0" loading={busy} aria-label="Send"><ArrowUp className="size-4" /></Button>
        </form>
      </Card>
      <aside className="space-y-4">
        <Card>
          <CardHeader title="How a request is handled" />
          <ol className="space-y-2 p-5 text-xs text-zinc-600 dark:text-zinc-400">
            {["The model proposes tool calls", "The controller checks every call (7 checks, deny by default)", "Business services return live data", "You confirm the exact proposal", "The order is written in one transaction", "The verifier re-reads the saved order"].map((s, i) => <li key={s} className="flex gap-2"><span className="grid size-5 shrink-0 place-items-center rounded-full bg-zinc-100 text-[10px] font-semibold dark:bg-zinc-800">{i + 1}</span>{s}</li>)}
          </ol>
        </Card>
        {lastRun && <Link to={`/runs/${lastRun}`} className="block text-center text-xs text-brand-700 hover:underline">Open the execution trace for this run →</Link>}
      </aside>
    </div>
  );
}

function Message({ turn, busy, onRetry, onDecide }: { turn: Turn; busy: boolean; onRetry: () => void; onDecide: (ok: boolean) => void }) {
  if (turn.role === "user") return (
    <div className="flex justify-end gap-2"><div className="max-w-[80%] rounded-2xl rounded-tr-sm bg-brand-700 px-4 py-2.5 text-sm text-white">{turn.text}</div><UserIcon className="mt-2 size-4 text-zinc-400" /></div>
  );
  const p = turn.proposal;
  return (
    <div className="flex gap-2">
      <Bot className="mt-2 size-4 shrink-0 text-brand-600" />
      <div className="max-w-[85%] space-y-2">
        {turn.failure && <FailureNote failure={turn.failure} runId={turn.runId} busy={busy} onRetry={onRetry} />}
        {turn.error ? <ErrorNote error={turn.error} /> : turn.text && <div className="rounded-2xl rounded-tl-sm bg-zinc-100 px-4 py-2.5 text-sm dark:bg-zinc-800">{turn.text}</div>}
        {turn.status && !p && <div className="flex items-center gap-2 text-xs text-zinc-500"><StatusBadge status={turn.status} />{turn.runId && <Link to={`/runs/${turn.runId}`} className="hover:underline">trace #{turn.runId}</Link>}</div>}
        {p && (
          <Card className="overflow-hidden">
            <div className="flex items-center justify-between border-b border-zinc-100 px-4 py-2.5 dark:border-zinc-800">
              <span className="flex items-center gap-1.5 text-xs font-semibold"><ShieldCheck className="size-3.5 text-brand-600" />{p.kind === "cancel_order" ? "Cancellation proposal" : "Order proposal"}</span>
              <Badge tone="blue">validated by controller</Badge>
            </div>
            {p.quote ? (
              <div className="px-4 py-3 text-sm">
                {p.quote.items.map((it) => <div key={it.product_id} className="flex justify-between py-0.5"><span>{it.quantity} × {it.name}</span><span className="num">{eur(it.subtotal_cents)}</span></div>)}
                <div className="mt-2 flex justify-between border-t border-zinc-100 pt-2 font-semibold dark:border-zinc-800"><span>Total</span><span className="num">{eur(p.quote.total_cents)}</span></div>
                <div className="mt-2 space-y-0.5 text-xs text-zinc-500">
                  <div>Pickup: {when(p.slot?.starts_at)}–{p.slot && new Date(p.slot.ends_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</div>
                  {p.args.budget_cents && <div>Budget: {eur(p.args.budget_cents)}</div>}
                  {p.args.avoid_allergens?.length > 0 && <div>Must be free of: {p.args.avoid_allergens.join(", ")} (verified products only)</div>}
                </div>
              </div>
            ) : <div className="px-4 py-3 text-sm">Cancel order #{p.args.order_id}</div>}
            {!turn.result ? (
              <div className="flex gap-2 border-t border-zinc-100 bg-zinc-50 px-4 py-3 dark:border-zinc-800 dark:bg-zinc-900">
                <Button size="sm" onClick={() => onDecide(true)}><CheckCircle2 className="size-3.5" />Confirm</Button>
                <Button size="sm" variant="secondary" onClick={() => onDecide(false)}><XCircle className="size-3.5" />Decline</Button>
              </div>
            ) : <Result result={turn.result} runId={turn.runId} />}
          </Card>
        )}
      </div>
    </div>
  );
}

function Result({ result, runId }: { result: any; runId?: number }) {
  if (result.status === "declined") return <div className="border-t border-zinc-100 px-4 py-3 text-xs text-zinc-500 dark:border-zinc-800">Declined. Nothing was written.</div>;
  const ok = result.status === "succeeded";
  return (
    <div className={`border-t px-4 py-3 text-sm ${ok ? "border-emerald-200 bg-emerald-50 dark:border-emerald-900 dark:bg-emerald-950/40" : "border-red-200 bg-red-50 dark:border-red-900 dark:bg-red-950/40"}`}>
      <div className="flex items-center gap-2 font-semibold">{ok ? <CheckCircle2 className="size-4 text-emerald-600" /> : <XCircle className="size-4 text-red-600" />}{ok ? `Order #${result.order.id} placed and independently verified` : result.reason ?? "Verification failed"}</div>
      {result.verification && <div className="mt-2 flex flex-wrap gap-1">{result.verification.checks.map((c: any) => <Badge key={c.check} tone={c.passed ? "green" : "red"}>{c.check.replace(/_/g, " ")}</Badge>)}</div>}
      {runId && <Link to={`/runs/${runId}`} className="mt-2 inline-block text-xs text-brand-700 hover:underline">View full trace →</Link>}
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
