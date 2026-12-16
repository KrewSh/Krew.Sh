import { Link, useParams } from "react-router-dom";
import { Activity, ArrowDown, ChevronLeft } from "lucide-react";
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

function RunDetail({ id }: { id: string }) {
  const r = useResource<any>(`/runs/${id}`);
  if (r.loading && !r.data) return <Spinner />;
  if (!r.data) return <ErrorNote error={r.error} />;
  const d = r.data;
  return (
    <>
      <Link to="/runs" className="-mx-1 -mt-1.5 mb-1.5 inline-flex items-center gap-1 px-1 py-1.5 text-xs text-zinc-500 hover:text-zinc-900"><ChevronLeft className="size-3.5" />All runs</Link>
      <PageHeader eyebrow="Execution trace" title={`Run #${d.id}`} description={d.request} action={<StatusBadge status={d.status} />} />
      <div className="grid gap-6 lg:grid-cols-[1.5fr_1fr]">
        <Card className="min-w-0">
          <CardHeader title="Execution timeline" description="Each stage shows the data it actually saw. Rejections show the exact reason." />
          <ol className="p-5">
            {d.events.filter((e: any) => e.stage !== "TOOL_ALLOWED").map((e: any, i: number, all: any[]) => (
              <li key={e.seq}>
                <details className={cn("group rounded-lg border px-3 py-2", e.status === "fail" ? "border-red-200 bg-red-50/60 dark:border-red-900 dark:bg-red-950/30" : e.status === "ok" ? "border-emerald-200 bg-emerald-50/40 dark:border-emerald-900 dark:bg-emerald-950/20" : "border-zinc-200 dark:border-zinc-800")}>
                  <summary className="flex cursor-pointer list-none items-center justify-between gap-3">
                    <span className="text-xs font-semibold uppercase tracking-wide">{STAGE_LABEL[e.stage] ?? e.stage}</span>
                    <span className="truncate text-xs text-zinc-500">{e.message}</span>
                  </summary>
                  <pre className="mt-2 max-h-64 overflow-auto rounded-md bg-zinc-950 p-3 font-mono text-[11px] leading-relaxed text-zinc-200">{JSON.stringify(e.data, null, 2)}</pre>
                </details>
                {i < all.length - 1 && <ArrowDown className="mx-auto my-1 size-3.5 text-zinc-300" />}
              </li>
            ))}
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
            <CardHeader title="Tool calls" description="Every call passed through the controller." />
            <ul className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {d.tool_calls.map((c: any) => (
                <li key={c.seq} className="px-5 py-3 text-xs">
                  <div className="flex items-center justify-between"><span className="font-mono font-medium">{c.tool}</span><Badge tone={c.decision === "allow" ? "green" : c.decision === "confirm" ? "blue" : "red"}>{c.decision}</Badge></div>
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
