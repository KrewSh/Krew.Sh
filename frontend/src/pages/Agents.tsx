import { useState } from "react";
import { Link } from "react-router-dom";
import { History, Settings2 } from "lucide-react";
import { api, inr, when } from "../lib/api";
import { useResource } from "../lib/hooks";
import { isStaff, useUser } from "../App";
import { Monogram } from "../components/art";
import { Badge, Button, Card, CardHeader, ErrorNote, Input, PageHeader, Spinner, StatusBadge, Textarea } from "../components/ui";
import { ActorTag } from "../components/pipeline";

// Tools that change data: they only run after the controller returns a confirmation and the customer accepts it.
const WRITE_TOOLS = ["propose_order", "cancel_order"];
const TOOLS = ["list_products", "check_availability", "find_pickup_slots", "quote_order", "get_preferences", "search_documents", "order_history", "propose_order", "cancel_order"];

export default function Agents() {
  const user = useUser();
  const agents = useResource<any[]>("/agents");
  const [editing, setEditing] = useState<any | null>(null);
  if (agents.loading && !agents.data) return <Spinner />;
  return (
    <>
      <PageHeader eyebrow="Sunrise Bakery" title="Order Desk" description="The assistants that take orders at the Order Desk. Configuration changes create a new version; past runs keep the version they used." />
      <ErrorNote error={agents.error} />
      <div className="grid gap-4">
        {agents.data?.map((a) => (
          <Card key={a.id} className="overflow-hidden">
            <div className="flex flex-wrap items-start justify-between gap-4 p-5">
              <div className="flex min-w-0 gap-4">
                <Monogram className="size-14 text-lg" />
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2"><h2 className="font-display text-2xl font-medium">{a.name}</h2><StatusBadge status={a.status} /><Badge>v{a.version}</Badge></div>
                  <p className="mt-1 max-w-2xl text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">{a.description}</p>
                </div>
              </div>
              <div className="flex gap-2">
                {isStaff(user) && <Button variant="secondary" onClick={() => setEditing(a)}><Settings2 className="size-4" />Configure</Button>}
                <Link to={`/agents/${a.id}`}><Button>Open the Order Desk</Button></Link>
              </div>
            </div>
            <div className="grid gap-px border-t border-crumb bg-crumb md:grid-cols-[1fr_1fr_auto] dark:border-zinc-800 dark:bg-zinc-800">
              <div className="bg-vanilla px-5 py-4 dark:bg-zinc-900">
                <div className="mb-2 flex items-center gap-2"><ActorTag actor="service" /><span className="text-xs text-zinc-500">reads live records</span></div>
                <div className="flex flex-wrap gap-1.5">{a.config.enabled_tools.filter((t: string) => !WRITE_TOOLS.includes(t)).map((t: string) => <code key={t} className="rounded-md bg-service-soft px-1.5 py-0.5 text-[11px] text-service dark:bg-service/25 dark:text-brand-200">{t}</code>)}</div>
              </div>
              <div className="bg-vanilla px-5 py-4 dark:bg-zinc-900">
                <div className="mb-2 flex items-center gap-2"><ActorTag actor="controller" /><span className="text-xs text-zinc-500">writes, only after your confirmation</span></div>
                <div className="flex flex-wrap gap-1.5">{a.config.enabled_tools.filter((t: string) => WRITE_TOOLS.includes(t)).map((t: string) => <code key={t} className="rounded-md bg-controller-soft px-1.5 py-0.5 text-[11px] text-controller dark:bg-controller/20">{t}</code>)}{!a.config.allowed_actions.length && <span className="text-xs text-zinc-500">No write actions allowed</span>}</div>
              </div>
              <dl className="grid grid-cols-3 gap-4 bg-vanilla px-5 py-4 text-center md:min-w-72 dark:bg-zinc-900">
                {[["Tool calls", a.config.limits.max_tool_calls], ["Per order", inr(a.config.limits.max_order_total_cents)], ["Runs", a.runs]].map(([k, v]) => (
                  <div key={k as string}><dt className="label-caps text-[10px] text-zinc-500">{k}</dt><dd className="mt-1 font-display text-xl num">{v}</dd></div>
                ))}
              </dl>
            </div>
          </Card>
        ))}
      </div>
      {editing && <ConfigEditor agent={editing} onClose={() => { setEditing(null); agents.reload(); }} />}
    </>
  );
}

function ConfigEditor({ agent, onClose }: { agent: any; onClose: () => void }) {
  const c = agent.config;
  const [instructions, setInstructions] = useState(c.instructions);
  const [tools, setTools] = useState<string[]>(c.enabled_tools);
  const [actions, setActions] = useState<string[]>(c.allowed_actions);
  const [limits, setLimits] = useState(c.limits);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const versions = useResource<any[]>(`/agents/${agent.id}/versions`);
  const toggle = (list: string[], set: (x: string[]) => void, v: string) => set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const save = async () => {
    setBusy(true);
    try {
      await api(`/agents/${agent.id}/config`, { method: "POST", json: { instructions, enabled_tools: tools, allowed_actions: actions, limits, model: c.model } });
      onClose();
    } catch (e) { setError(e instanceof Error ? e.message : "Save failed"); } finally { setBusy(false); }
  };
  return (
    <Card className="mt-6">
      <CardHeader title={`Configure ${agent.name}`} description={`Editing creates version ${agent.version + 1}.`} action={<Button variant="ghost" size="sm" onClick={onClose}>Close</Button>} />
      <div className="grid gap-6 p-5 lg:grid-cols-[1.4fr_1fr]">
        <div className="space-y-4">
          <label className="block text-xs font-medium">Instructions<Textarea rows={7} className="mt-1 font-mono text-xs" value={instructions} onChange={(e) => setInstructions(e.target.value)} /></label>
          <div>
            <p className="mb-2 text-xs font-medium">Enabled tools</p>
            <div className="flex flex-wrap gap-2">{TOOLS.map((t) => <button key={t} onClick={() => toggle(tools, setTools, t)} className={`rounded-md border px-2 py-1 font-mono text-xs ${tools.includes(t) ? "border-brand-600 bg-brand-50 text-brand-700 dark:bg-brand-700/20" : "border-zinc-200 text-zinc-500 dark:border-zinc-800"}`}>{t}</button>)}</div>
          </div>
          <div>
            <p className="mb-2 text-xs font-medium">Allowed write actions</p>
            <div className="flex gap-2">{["create_order", "cancel_order"].map((t) => <button key={t} onClick={() => toggle(actions, setActions, t)} className={`rounded-md border px-2 py-1 font-mono text-xs ${actions.includes(t) ? "border-brand-600 bg-brand-50 text-brand-700 dark:bg-brand-700/20" : "border-zinc-200 text-zinc-500 dark:border-zinc-800"}`}>{t}</button>)}</div>
          </div>
          <div className="grid grid-cols-3 gap-3">
            {[["max_tool_calls", "Max tool calls", 1], ["max_order_total_cents", "Max order (₹)", 100], ["max_items", "Max items", 1]].map(([k, l, scale]) => (
              // The order limit is stored in paise; staff edit it in rupees (scale 100).
              <label key={k} className="text-xs font-medium">{l}<Input type="number" className="mt-1" value={limits[k] / Number(scale)} onChange={(e) => setLimits({ ...limits, [k]: Math.round(Number(e.target.value) * Number(scale)) })} /></label>
            ))}
          </div>
          <ErrorNote error={error} />
          <Button onClick={save} loading={busy}>Save as version {agent.version + 1}</Button>
        </div>
        <div>
          <p className="mb-2 flex items-center gap-1.5 text-xs font-medium"><History className="size-3.5" />Version history</p>
          <ol className="space-y-2">{versions.data?.map((v) => <li key={v.version} className="rounded-lg border border-zinc-200 p-3 text-xs dark:border-zinc-800"><div className="font-medium">Version {v.version}</div><div className="text-zinc-500">{when(v.created_at)} · {v.enabled_tools.length} tools · {v.allowed_actions.join(", ") || "no writes"}</div></li>)}</ol>
        </div>
      </div>
    </Card>
  );
}
