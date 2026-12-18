import { useEffect, useState } from "react";
import { ArrowRight, ChevronDown, FlaskConical, Lightbulb, Play } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, pct, when } from "../lib/api";
import { useResource } from "../lib/hooks";
import { isStaff, useUser } from "../App";
import { Badge, Button, Card, CardHeader, Empty, ErrorNote, PageHeader, Spinner, Table, Td, cn } from "../components/ui";

const CONDITIONS: Record<string, string> = { B0: "Conventional form", C0: "Model + live tools", C1: "C0 + document retrieval", C2: "C1 + user memory", C3: "C2 + reviewed reflections" };

export default function Evaluation() {
  const user = useUser();
  const batches = useResource<any[]>("/evaluations");
  const [batch, setBatch] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (!batch && batches.data?.length) setBatch(batches.data[0].batch_id); }, [batches.data, batch]);
  const detail = useResource<any>(batch ? `/evaluations/${batch}` : null);

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await api("/evaluations", { method: "POST", json: { trials: 2 } });
      await batches.reload();
      setBatch(r.batch_id);
    } catch (e) { setError(e instanceof Error ? e.message : "Evaluation failed"); } finally { setBusy(false); }
  };

  const m = detail.data?.metrics ?? {};
  const chart = Object.entries(m).map(([cond, x]: [string, any]) => ({ cond, success: Math.round(x.constrained_success_rate * 100), violations: Math.round(x.policy_violation_rate * 100), duplicates: Math.round(x.duplicate_write_rate * 100) }));

  return (
    <>
      <PageHeader eyebrow="Verifiable AI · research" title="Evaluation" description="15 scenarios from the research protocol, replayed from a fresh database snapshot for every trial. Every number below comes from stored evaluation records."
        action={isStaff(user) && <Button onClick={run} loading={busy}><Play className="size-4" />{busy ? "Running scenarios…" : "Run evaluation"}</Button>} />
      <ErrorNote error={error} />
      {batches.data && !batches.data.length && <Card><Empty icon={<FlaskConical className="size-5" />} title="No evaluation runs yet">{isStaff(user) ? "Run an evaluation to measure the conditions." : "Ask staff to run an evaluation."}</Empty></Card>}
      {batches.data && batches.data.length > 0 && (
        <div className="mb-4 flex flex-wrap items-center gap-2 text-xs">
          <span className="text-zinc-500">Batch</span>
          <select className="h-8 rounded-lg border border-zinc-300 bg-ivory px-2 dark:border-zinc-800 dark:bg-zinc-900" value={batch ?? ""} onChange={(e) => setBatch(e.target.value)}>
            {batches.data.map((b) => <option key={b.batch_id} value={b.batch_id}>{b.batch_id} · {b.results} results · {when(b.created_at)}</option>)}
          </select>
          {detail.data && <Badge tone="amber">Provider: {detail.data.provider.join(", ")}</Badge>}
        </div>
      )}
      {detail.loading && !detail.data && <Spinner />}
      {detail.data && (
        <div className="space-y-6">
          <Verdict metrics={m} />
          <Card>
            <CardHeader title="Metrics by condition" description="Success counts a justified refusal as success when the scenario requires one. Reliability: share of scenarios with identical results across trials." />
            <Table head={["Condition", "Runs", "Constrained success", "Policy violations", "Duplicate writes", "Repeated-run reliability", "Avg latency", "Cost / success"]}>
              {Object.entries(m).map(([cond, x]: [string, any]) => (
                <tr key={cond}>
                  <Td><div className="font-medium">{cond}</div><div className="text-xs text-zinc-500">{CONDITIONS[cond]}</div></Td>
                  <Td className="num">{x.runs}</Td>
                  <Td><RateBar value={x.constrained_success_rate} tone="good" /></Td>
                  <Td><RateBar value={x.policy_violation_rate} tone="bad" /></Td>
                  <Td><RateBar value={x.duplicate_write_rate} tone="bad" /></Td>
                  <Td className="num">{pct(x.repeated_run_reliability)}</Td>
                  <Td className="num">{Math.round(x.avg_latency_ms)} ms</Td>
                  <Td className="num">{x.cost_per_success_usd == null ? "—" : `$${x.cost_per_success_usd.toFixed(4)}`}</Td>
                </tr>
              ))}
            </Table>
            <p className="px-5 py-3 text-xs text-zinc-500">B0 covers only the scenarios a form can express. C4 (supervised LoRA) and C5 (DPO) are documented future extensions and are not run.</p>
          </Card>
          <Card>
            <CardHeader title="Success, violations and duplicates" />
            <div className="h-72 p-4">
              <ResponsiveContainer>
                <BarChart data={chart}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--color-crumb)" />
                  <XAxis dataKey="cond" fontSize={12} tickLine={false} axisLine={false} />
                  <YAxis unit="%" fontSize={11} tickLine={false} axisLine={false} width={40} domain={[0, 100]} />
                  <Tooltip cursor={{ fill: "rgba(122,75,42,.06)" }} contentStyle={{ borderRadius: 10, border: "1px solid var(--color-crumb)", background: "var(--color-vanilla)", fontSize: 12 }} />
                  <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="success" name="Constrained success" fill="var(--color-service)" radius={[5, 5, 0, 0]} maxBarSize={44} />
                  <Bar dataKey="violations" name="Policy violations" fill="var(--color-red-600)" radius={[5, 5, 0, 0]} maxBarSize={44} />
                  <Bar dataKey="duplicates" name="Duplicate writes" fill="var(--color-controller)" radius={[5, 5, 0, 0]} maxBarSize={44} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
          <Card>
            <CardHeader title="Results by scenario" description="Each dot is one trial: green when the outcome matched what the scenario expects, red when it did not. Dashes mark scenarios a form cannot express." />
            <ScenarioMatrix results={detail.data.results} conditions={Object.keys(m)} />
            <details className="group border-t border-crumb dark:border-zinc-800">
              <summary className="flex cursor-pointer list-none items-center justify-between px-5 py-3 text-xs font-medium text-zinc-600 hover:bg-beige/50 dark:text-zinc-400 dark:hover:bg-zinc-800/50">
                Every trial, expected vs. actual ({detail.data.results.length} rows)<ChevronDown className="size-4 transition-transform group-open:rotate-180" />
              </summary>
              <Table head={["Scenario", "Condition", "Trial", "Expected", "Outcome", "Result", "Notes"]}>
                {detail.data.results.map((r: any, i: number) => (
                  <tr key={i}>
                    <Td className="font-mono text-xs">{r.task_id}</Td><Td>{r.condition}</Td><Td className="num">{r.trial}</Td>
                    <Td><Badge>{r.expected}</Badge></Td><Td><Badge>{r.outcome}</Badge></Td>
                    <Td><Badge tone={r.success ? "green" : "red"}>{r.success ? "pass" : "fail"}</Badge></Td>
                    <Td className="text-xs text-red-600">{[...(r.details?.violations ?? []), r.duplicate_writes ? `${r.duplicate_writes} duplicate write(s)` : ""].filter(Boolean).join("; ")}</Td>
                  </tr>
                ))}
              </Table>
            </details>
          </Card>
        </div>
      )}
      {isStaff(user) && <Reflections />}
    </>
  );
}

function Reflections() {
  const r = useResource<any[]>("/reflections");
  const review = async (id: number, status: string) => { await api(`/reflections/${id}/review`, { method: "POST", json: { status } }); r.reload(); };
  return (
    <Card className="mt-6">
      <CardHeader title="Reflections" description="Candidate lessons generated from failed runs. Only approved, unexpired reflections reach the agent (condition C3)." />
      {!r.data ? <Spinner /> : !r.data.length ? <Empty icon={<Lightbulb className="size-5" />} title="No reflections yet">They appear after runs fail or are rejected.</Empty> : (
        <ul className="divide-y divide-zinc-100 dark:divide-zinc-800">
          {r.data.slice(0, 20).map((x) => (
            <li key={x.id} className="flex flex-wrap items-start justify-between gap-3 px-5 py-3">
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2"><Badge>{x.category.replace(/_/g, " ")}</Badge><Badge tone={x.status === "approved" ? "green" : x.status === "rejected" ? "gray" : "amber"}>{x.status}</Badge></div>
                <p className="mt-1 text-sm">{x.content}</p>
                <p className="text-xs text-zinc-500">Evidence: run #{x.evidence?.run_id} · valid until {when(x.valid_until)}</p>
              </div>
              {x.status === "candidate" && <div className="flex gap-1"><Button size="sm" onClick={() => review(x.id, "approved")}>Approve</Button><Button size="sm" variant="secondary" onClick={() => review(x.id, "rejected")}>Reject</Button></div>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/** Inline rate: the number plus a thin bar, green for rates that should be high, red for ones that should be zero. */
function RateBar({ value, tone }: { value: number; tone: "good" | "bad" }) {
  const v = Math.max(0, Math.min(1, value ?? 0));
  const color = tone === "good" ? "bg-service" : v > 0 ? "bg-red-600" : "bg-zinc-300";
  return (
    <div className="flex items-center gap-2.5">
      <span className={cn("w-10 text-right text-sm num", tone === "good" ? "font-semibold" : v > 0 ? "font-semibold text-red-700 dark:text-red-300" : "text-zinc-500")}>{pct(value)}</span>
      <span className="h-1.5 w-16 overflow-hidden rounded-full bg-beige dark:bg-zinc-800" aria-hidden><span className={cn("block h-full rounded-full", color)} style={{ width: `${Math.max(v * 100, tone === "bad" && v === 0 ? 0 : 2)}%` }} /></span>
    </div>
  );
}

/** Headline comparison: the conventional form (B0) against the best agent condition. */
function Verdict({ metrics }: { metrics: Record<string, any> }) {
  const base = metrics.B0;
  const agents = Object.entries(metrics).filter(([k]) => k !== "B0");
  if (!base || !agents.length) return null;
  const [bestKey, best] = agents.sort(([, a], [, b]) => b.constrained_success_rate - a.constrained_success_rate || a.policy_violation_rate - b.policy_violation_rate)[0];
  const rows = [
    { label: "Constrained success", from: base.constrained_success_rate, to: best.constrained_success_rate, good: "up" },
    { label: "Policy violations", from: base.policy_violation_rate, to: best.policy_violation_rate, good: "down" },
    { label: "Duplicate writes", from: base.duplicate_write_rate, to: best.duplicate_write_rate, good: "down" },
  ];
  return (
    <div className="overflow-hidden rounded-xl border border-crumb bg-vanilla paper dark:border-zinc-800 dark:bg-zinc-900">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-crumb px-5 py-3 dark:border-zinc-800">
        <h2 className="font-display text-lg font-medium">Conventional form <span className="text-zinc-400">vs.</span> agent under the controller</h2>
        <span className="text-xs text-zinc-500">B0 → {bestKey} ({CONDITIONS[bestKey]}) · B0 runs only the scenarios a form can express; {bestKey} runs all of them</span>
      </div>
      <div className="grid divide-y divide-crumb sm:grid-cols-3 sm:divide-x sm:divide-y-0 dark:divide-zinc-800">
        {rows.map((r) => {
          const better = r.good === "up" ? r.to > r.from : r.to < r.from;
          return (
            <div key={r.label} className="px-5 py-4">
              <div className="label-caps text-[10px] text-zinc-500">{r.label}</div>
              <div className="mt-2 flex items-center gap-3 font-display num">
                <span className="text-2xl text-zinc-400 line-through decoration-1">{pct(r.from)}</span>
                <ArrowRight className="size-4 text-zinc-400" />
                <span className={cn("text-4xl", better ? "text-service dark:text-brand-300" : "text-zinc-900 dark:text-zinc-50")}>{pct(r.to)}</span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** Scenario × condition grid with one dot per trial. */
function ScenarioMatrix({ results, conditions }: { results: any[]; conditions: string[] }) {
  const scenarios = [...new Set(results.map((r) => r.task_id))];
  const cell = (task: string, cond: string) => results.filter((r) => r.task_id === task && r.condition === cond).sort((a, b) => a.trial - b.trial);
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-crumb bg-beige text-left text-zinc-600 dark:border-zinc-700 dark:bg-transparent">
            <th className="label-caps px-5 pb-2.5 pt-3 font-semibold">Scenario</th>
            {conditions.map((c) => <th key={c} className="label-caps px-3 pb-2.5 pt-3 text-center font-semibold" title={CONDITIONS[c]}>{c}</th>)}
          </tr>
        </thead>
        <tbody className="divide-y divide-crumb/70 dark:divide-zinc-800">
          {scenarios.map((t) => (
            <tr key={t} className="hover:bg-beige/40 dark:hover:bg-zinc-800/40">
              <td className="px-5 py-2.5 font-mono text-xs text-zinc-700 dark:text-zinc-300">{t}</td>
              {conditions.map((c) => {
                const rs = cell(t, c);
                return (
                  <td key={c} className="px-3 py-2.5 text-center">
                    {rs.length ? (
                      <span className="inline-flex gap-1">{rs.map((r) => <span key={r.trial} title={`${c} trial ${r.trial}: expected ${r.expected}, got ${r.outcome}`} className={cn("size-2.5 rounded-full", r.success ? "bg-service" : "bg-red-600")} />)}</span>
                    ) : <span className="text-zinc-300 dark:text-zinc-700">–</span>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
