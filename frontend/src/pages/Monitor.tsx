import { Link, useParams } from "react-router-dom";
import { Activity, ChevronDown, ChevronLeft, User as UserIcon } from "lucide-react";
import { ActorTag } from "../components/pipeline";
import { ACTORS, ACTOR_ORDER, type Actor } from "../components/actors";
import { when } from "../lib/api";
import { useResource } from "../lib/hooks";
import { Badge, Card, CardHeader, Empty, ErrorNote, PageHeader, Spinner, StatusBadge, Table, Td, cn } from "../components/ui";

export default function Monitor() {
  const { id } = useParams();
  return id ? <RunDetail id={id} /> : <RunList />;
}

function RunList() {
  const runs = useResource<any[]>("/runs");
  return (
    <>
      <PageHeader eyebrow="Verifiable AI · research" title="Execution monitor" description="Every agent run with its outcome, provider, configuration version and latency." />
      <Card>
        <ErrorNote error={runs.error} />
        {!runs.data ? <Spinner /> : !runs.data.length ? <Empty icon={<Activity className="size-5" />} title="No runs yet" /> : (
          <Table head={["Run", "Request", "Status", "Provider", "Config", "Latency", "When"]}>
            {runs.data.map((r) => (
              <tr key={r.id} className="hover:bg-zinc-100/60 dark:hover:bg-zinc-800/50">
                <Td><Link to={`/runs/${r.id}`} className="-mx-2 -my-1.5 inline-flex px-2 py-1.5 font-medium text-brand-700 hover:underline">#{r.id}</Link></Td>
                <Td className="max-w-md"><div className="line-clamp-1">{r.request}</div>{r.failure_category && <div className="text-xs text-red-600">{r.failure_category.replace(/_/g, " ")}</div>}</Td>
                <Td><StatusBadge status={r.status} /></Td>
                <Td className="text-xs text-zinc-500">{r.provider} · {r.condition}</Td>
                <Td className="text-xs">v{r.config_version}</Td>
                <Td className="num text-xs">{r.latency_ms} ms</Td>
                <Td className="whitespace-nowrap text-xs text-zinc-500">{when(r.created_at)}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </>
  );
}

const STAGE_LABEL: Record<string, string> = {
  REQUEST_RECEIVED: "Request received", MODEL_PROPOSAL: "Model proposal", MEMORY_RETRIEVED: "Memory retrieved", INVENTORY_CHECKED: "Inventory checked",
  CAPACITY_CHECKED: "Pickup capacity checked", PRICE_CHECKED: "Price checked", DOCUMENTS_RETRIEVED: "Documents retrieved", ACTION_PROPOSED: "Action proposed",
  POLICY_VALIDATION_PASSED: "Policy validation passed", POLICY_REJECTED: "Policy rejected", AWAITING_CONFIRMATION: "Awaiting confirmation",
  CUSTOMER_CONFIRMED: "Customer confirmation", CUSTOMER_DECLINED: "Customer declined", ORDER_CREATED: "Order created", ORDER_EXISTING: "Existing order returned",
  VERIFICATION_PASSED: "Independent verification passed", VERIFICATION_FAILED: "Independent verification failed", TIMEOUT: "Timeout", RECONCILED: "Reconciled",
  RETRY: "Retry", ORDER_FAILED: "Order failed", EXECUTION_STOPPED: "Execution stopped", RUN_FINISHED: "Run finished", MODEL_ERROR: "Model error",
  CONFIRMATION_REJECTED: "Confirmation rejected", TOOL_ALLOWED: "Tool allowed", CLARIFICATION: "Clarification", ORDER_CANCELLED: "Order cancelled",
};

// Who is responsible for each stage: the four actors of the principle, or the person ("you").
const STAGE_ACTOR: Record<string, Actor | "person"> = {
  REQUEST_RECEIVED: "person", CUSTOMER_CONFIRMED: "person", CUSTOMER_DECLINED: "person",
  MODEL_PROPOSAL: "model", MODEL_ERROR: "model", CLARIFICATION: "model",
  ACTION_PROPOSED: "controller", POLICY_VALIDATION_PASSED: "controller", POLICY_REJECTED: "controller", AWAITING_CONFIRMATION: "controller",
  CONFIRMATION_REJECTED: "controller", TOOL_ALLOWED: "controller", EXECUTION_STOPPED: "controller", RUN_FINISHED: "controller",
  MEMORY_RETRIEVED: "service", INVENTORY_CHECKED: "service", CAPACITY_CHECKED: "service", PRICE_CHECKED: "service", DOCUMENTS_RETRIEVED: "service",
  ORDER_CREATED: "service", ORDER_EXISTING: "service", ORDER_FAILED: "service", ORDER_CANCELLED: "service", TIMEOUT: "service", RECONCILED: "service", RETRY: "service",
  VERIFICATION_PASSED: "verifier", VERIFICATION_FAILED: "verifier",
};

function StageNode({ who, status }: { who: Actor | "person"; status: string }) {
  if (who === "person") return <span className="relative z-10 grid size-7 shrink-0 place-items-center rounded-full bg-beige text-zinc-600 ring-1 ring-inset ring-crumb dark:bg-zinc-800 dark:text-zinc-300 dark:ring-zinc-700"><UserIcon className="size-3.5" /></span>;
  const a = ACTORS[who];
  return <span className={cn("relative z-10 grid size-7 shrink-0 place-items-center rounded-full ring-1 ring-inset", status === "fail" ? "bg-red-50 text-red-600 ring-red-200 dark:bg-red-950/50" : cn(a.bg, a.text, a.ring))}><a.icon className="size-3.5" /></span>;
}

function RunDetail({ id }: { id: string }) {
  const r = useResource<any>(`/runs/${id}`);
  if (r.loading && !r.data) return <Spinner />;
  if (!r.data) return <ErrorNote error={r.error} />;
  const d = r.data;
  const events = d.events.filter((e: any) => e.stage !== "TOOL_ALLOWED");
  return (
    <>
      <Link to="/runs" className="-mx-1 -mt-1.5 mb-1.5 inline-flex items-center gap-1 px-1 py-1.5 text-xs text-zinc-500 hover:text-zinc-900"><ChevronLeft className="size-3.5" />All runs</Link>
      <PageHeader eyebrow="Execution trace" title={`Run #${d.id}`} description={d.request} action={<StatusBadge status={d.status} />} />
      <div className="grid gap-6 lg:grid-cols-[1.5fr_1fr]">
        <Card className="min-w-0">
          <CardHeader title="Execution timeline" description="Every stage, attributed to the actor responsible. Open a stage to see the exact data it saw." />
          <div className="flex flex-wrap gap-2 border-b border-crumb px-5 py-3 dark:border-zinc-800">
            {ACTOR_ORDER.map((a) => {
              const n = events.filter((e: any) => STAGE_ACTOR[e.stage] === a).length;
              return <span key={a} className={cn("inline-flex items-center gap-1.5 text-xs", n ? "text-zinc-700 dark:text-zinc-300" : "text-zinc-400")}><span className={cn("size-2 rounded-full", ACTORS[a].dot, !n && "opacity-30")} />{ACTORS[a].label}<span className="num font-semibold">{n}</span></span>;
            })}
          </div>
          <ol className="relative px-5 py-4">
            <span aria-hidden className="absolute bottom-6 left-[33px] top-6 w-px bg-crumb dark:bg-zinc-700" />
            {events.map((e: any) => {
              const who = STAGE_ACTOR[e.stage] ?? "controller";
              return (
                <li key={e.seq} className="relative flex gap-3 py-1.5">
                  <StageNode who={who} status={e.status} />
                  <details className={cn("group min-w-0 flex-1 rounded-lg border px-3 py-2 transition-colors open:bg-ivory", e.status === "fail" ? "border-red-200 bg-red-50/60 dark:border-red-900 dark:bg-red-950/30" : "border-transparent hover:border-crumb hover:bg-ivory dark:hover:border-zinc-800 dark:hover:bg-zinc-900")}>
                    <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-3 gap-y-1">
                      <span className={cn("text-sm font-medium", e.status === "fail" ? "text-red-700 dark:text-red-300" : "text-zinc-900 dark:text-zinc-100")}>{STAGE_LABEL[e.stage] ?? e.stage}</span>
                      {who !== "person" ? <ActorTag actor={who} /> : <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">You</span>}
                      <span className="ml-auto flex min-w-0 items-center gap-2 text-xs text-zinc-500"><span className="truncate">{e.message}</span><ChevronDown className="size-3.5 shrink-0 transition-transform group-open:rotate-180" /></span>
                    </summary>
                    <pre className="mt-2 max-h-64 overflow-auto rounded-md bg-zinc-950 p-3 font-mono text-[11px] leading-relaxed text-zinc-200">{JSON.stringify(e.data, null, 2)}</pre>
                  </details>
                </li>
              );
            })}
          </ol>
        </Card>
        <div className="min-w-0 space-y-6">
          <Card>
            <CardHeader title="Run details" />
            <dl className="grid grid-cols-2 gap-3 p-5 text-sm">
              {[["Outcome", d.outcome ?? "—"], ["Provider", d.provider], ["Condition", d.condition], ["Config version", `v${d.config_version}`], ["Latency", `${d.latency_ms} ms`],
                ["Tokens in/out", `${d.tokens[0]} / ${d.tokens[1]}`], ["Est. cost", `$${d.est_cost_usd.toFixed(5)}`], ["Failure category", d.failure_category ?? "—"], ["Started", when(d.created_at)]].map(([k, v]) => (
                <div key={k} className={k === "Outcome" ? "col-span-2" : ""}><dt className="text-xs text-zinc-500">{k}</dt><dd className="mt-0.5">{v}</dd></div>
              ))}
            </dl>
          </Card>
          <Card>
            <CardHeader title="Tool calls" description="Every call the model proposed, with the controller's decision." action={<ActorTag actor="controller" />} />
            <ul className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {d.tool_calls.map((c: any) => (
                <li key={c.seq} className="px-5 py-3 text-xs">
                  <div className="flex items-center justify-between"><span className="font-mono font-medium">{c.tool}</span><Badge tone={c.decision === "allow" ? "green" : c.decision === "confirm" ? "amber" : "red"}>{c.decision}</Badge></div>
                  {c.reason && <div className="mt-1 text-zinc-500">{c.reason}</div>}
                  <code className="mt-1 block truncate text-zinc-500">{JSON.stringify(c.args)}</code>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>
    </>
  );
}
