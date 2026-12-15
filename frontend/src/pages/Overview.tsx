import { Link } from "react-router-dom";
import { Activity, CheckCircle2, Clock, Euro, ShieldAlert, XCircle } from "lucide-react";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { pct, when } from "../lib/api";
import { useResource } from "../lib/hooks";
import { Card, CardHeader, Empty, ErrorNote, PageHeader, Spinner, Stat, StatusBadge, Table, Td } from "../components/ui";

type Stats = { total_runs: number; successful_runs: number; failed_runs: number; policy_rejections: number; success_rate: number | null; avg_latency_ms: number | null; est_cost_usd: number; orders: number; by_day: { day: string; succeeded: number; other: number }[] };

export default function Overview() {
  const s = useResource<Stats>("/stats");
  const runs = useResource<any[]>("/runs");
  if (s.loading && !s.data) return <Spinner />;
  const d = s.data;
  return (
    <>
      <PageHeader title="Overview" description="Live figures from the execution log. Nothing here is hardcoded." />
      <ErrorNote error={s.error} />
      {d && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
          <Stat label="Execution runs" value={d.total_runs} icon={<Activity className="size-4" />} />
          <Stat label="Successful" value={d.successful_runs} icon={<CheckCircle2 className="size-4 text-emerald-500" />} hint="includes correct refusals" />
          <Stat label="Failed" value={d.failed_runs} icon={<XCircle className="size-4 text-red-500" />} />
          <Stat label="Policy rejections" value={d.policy_rejections} icon={<ShieldAlert className="size-4 text-amber-500" />} hint="blocked by the controller" />
          <Stat label="Success rate" value={pct(d.success_rate)} />
          <Stat label="Avg latency · cost" value={d.avg_latency_ms == null ? "—" : `${Math.round(d.avg_latency_ms)} ms`} icon={<Clock className="size-4" />} hint={<span className="flex items-center gap-1"><Euro className="size-3" />${d.est_cost_usd.toFixed(4)} est. model cost</span>} />
        </div>
      )}
      <div className="mt-6 grid gap-6 lg:grid-cols-[1fr_1.3fr]">
        <Card>
          <CardHeader title="Runs per day" description="Succeeded vs. everything else" />
          <div className="h-64 p-4">
            {d && d.by_day.length ? (
              <ResponsiveContainer>
                <BarChart data={d.by_day}>
                  <XAxis dataKey="day" fontSize={11} tickLine={false} axisLine={false} />
                  <YAxis allowDecimals={false} fontSize={11} tickLine={false} axisLine={false} width={28} />
                  <Tooltip cursor={{ fill: "rgba(0,0,0,.04)" }} />
                  <Bar dataKey="succeeded" stackId="a" fill="#0d9488" radius={[0, 0, 0, 0]} />
                  <Bar dataKey="other" stackId="a" fill="#a1a1aa" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : <Empty icon={<Activity className="size-5" />} title="No runs yet">Open the Bakery Ordering Agent and place an order.</Empty>}
          </div>
        </Card>
        <Card>
          <CardHeader title="Recent runs" action={<Link to="/runs" className="text-xs text-brand-700 hover:underline">All runs →</Link>} />
          {runs.data && runs.data.length ? (
            <Table head={["Request", "Status", "When"]}>
              {runs.data.slice(0, 6).map((r) => (
                <tr key={r.id} className="hover:bg-zinc-50 dark:hover:bg-zinc-800/50">
                  <Td><Link to={`/runs/${r.id}`} className="line-clamp-1 hover:underline">{r.request}</Link></Td>
                  <Td><StatusBadge status={r.status} /></Td>
                  <Td className="whitespace-nowrap text-xs text-zinc-500">{when(r.created_at)}</Td>
                </tr>
              ))}
            </Table>
          ) : <Empty icon={<Activity className="size-5" />} title="Nothing to show yet" />}
        </Card>
      </div>
    </>
  );
}
