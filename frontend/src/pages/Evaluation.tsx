import { useEffect, useState } from "react";
import { FlaskConical, Lightbulb, Play } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, pct, when } from "../lib/api";
import { useResource } from "../lib/hooks";
import { isStaff, useUser } from "../App";
import { Badge, Button, Card, CardHeader, Empty, ErrorNote, PageHeader, Spinner, Table, Td } from "../components/ui";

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
          <Card>
            <CardHeader title="Metrics by condition" description="Success counts a justified refusal as success when the scenario requires one. Reliability: share of scenarios with identical results across trials." />
            <Table head={["Condition", "Runs", "Constrained success", "Policy violations", "Duplicate writes", "Repeated-run reliability", "Avg latency", "Cost / success"]}>
              {Object.entries(m).map(([cond, x]: [string, any]) => (
                <tr key={cond}>
                  <Td><div className="font-medium">{cond}</div><div className="text-xs text-zinc-500">{CONDITIONS[cond]}</div></Td>
                  <Td className="num">{x.runs}</Td>
                  <Td className="num font-semibold">{pct(x.constrained_success_rate)}</Td>
                  <Td className={`num ${x.policy_violation_rate > 0 ? "text-red-600" : ""}`}>{pct(x.policy_violation_rate)}</Td>
                  <Td className={`num ${x.duplicate_write_rate > 0 ? "text-red-600" : ""}`}>{pct(x.duplicate_write_rate)}</Td>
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
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e6d9c3" />
                  <XAxis dataKey="cond" fontSize={12} tickLine={false} axisLine={false} />
                  <YAxis unit="%" fontSize={11} tickLine={false} axisLine={false} width={40} domain={[0, 100]} />
                  <Tooltip />
                  <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="success" name="Constrained success" fill="#2f4a36" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="violations" name="Policy violations" fill="#9e2b3a" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="duplicates" name="Duplicate writes" fill="#c8954a" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
          <Card>
            <CardHeader title="Results by scenario" description="Expected terminal outcome vs. what happened, per condition and trial." />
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
