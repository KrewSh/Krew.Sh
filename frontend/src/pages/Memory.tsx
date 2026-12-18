import { useState } from "react";
import { Brain, Pencil, Plus, Trash2, Undo2 } from "lucide-react";
import { api, when } from "../lib/api";
import { useResource } from "../lib/hooks";
import { Button, Card, CardHeader, Empty, ErrorNote, Input, PageHeader, Spinner, StatusBadge, cn } from "../components/ui";

type Mem = { id: number; content: string; data: Record<string, unknown>; source: string; scope: string; importance: number; status: string; created_at: string; last_validated_at: string; expires_at: string | null };

export default function Memory() {
  const mems = useResource<Mem[]>("/memories");
  const [draft, setDraft] = useState({ content: "", importance: 3, expires_at: "" });
  const [editing, setEditing] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const call = async (fn: () => Promise<unknown>) => { try { setError(null); await fn(); await mems.reload(); } catch (e) { setError(e instanceof Error ? e.message : "Failed"); } };
  const body = (d: typeof draft, extra?: Partial<Mem>) => ({ content: d.content, importance: d.importance, expires_at: d.expires_at ? new Date(d.expires_at).toISOString() : null, scope: "global", data: extra?.data ?? {} });

  return (
    <>
      <PageHeader eyebrow="Verifiable AI · research" title="Memory" description="What the agent remembers about you. Only you can see these. Your current request always overrides them, and permissions override both." />
      <ErrorNote error={error ?? mems.error} />
      <Card className="mb-6 p-4">
        <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); call(() => api("/memories", { method: "POST", json: body(draft) })).then(() => setDraft({ content: "", importance: 3, expires_at: "" })); }}>
          <label className="min-w-64 flex-1 text-xs font-medium">New preference<Input className="mt-1" placeholder="e.g. I prefer pickup on Saturday mornings" value={draft.content} onChange={(e) => setDraft({ ...draft, content: e.target.value })} /></label>
          <label className="text-xs font-medium">Importance<Input type="number" min={1} max={5} className="mt-1 w-20" value={draft.importance} onChange={(e) => setDraft({ ...draft, importance: Number(e.target.value) })} /></label>
          <label className="text-xs font-medium">Expires (optional)<Input type="date" className="mt-1" value={draft.expires_at} onChange={(e) => setDraft({ ...draft, expires_at: e.target.value })} /></label>
          <Button disabled={draft.content.trim().length < 3}><Plus className="size-4" />Add</Button>
        </form>
      </Card>
      <Card>
        <CardHeader title="Stored memories" description="Expired and withdrawn memories are kept for inspection but never reach the agent." />
        {mems.loading && !mems.data ? <Spinner /> : !mems.data?.length ? <Empty icon={<Brain className="size-5" />} title="No memories yet">Add a preference above.</Empty> : (
          <ul className="divide-y divide-crumb/70 dark:divide-zinc-800">
            {mems.data.map((m) => (
              <li key={m.id} className="flex flex-wrap items-start justify-between gap-3 px-5 py-4">
                {editing === m.id ? (
                  <EditRow m={m} onSave={(c) => call(() => api(`/memories/${m.id}`, { method: "PUT", json: { ...body({ content: c, importance: m.importance, expires_at: "" }, m), expires_at: m.expires_at } })).then(() => setEditing(null))} onCancel={() => setEditing(null)} />
                ) : (
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className={cn("text-[15px]", m.status !== "active" && "text-zinc-500 line-through")}>{m.content}</span>
                      <StatusBadge status={m.status} />
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-zinc-500">
                      <span className="inline-flex items-center gap-1.5" title={`Importance ${m.importance} of 5`}>
                        <span className="inline-flex gap-0.5" aria-hidden>{[1, 2, 3, 4, 5].map((i) => <span key={i} className={cn("size-1.5 rounded-full", i <= m.importance ? "bg-crust-500" : "bg-crumb dark:bg-zinc-700")} />)}</span>importance
                      </span>
                      <span>from {m.source}</span>
                      <span>added {when(m.created_at)}</span>
                      {m.expires_at && <span>expires {when(m.expires_at)}</span>}
                    </div>
                    {Object.keys(m.data).length > 0 && <code className="mt-2 inline-block rounded-md bg-beige px-2 py-1 text-[11px] text-zinc-600 dark:bg-zinc-800 dark:text-zinc-400">{JSON.stringify(m.data)}</code>}
                  </div>
                )}
                {editing !== m.id && (
                  <div className="flex gap-1">
                    <Button size="sm" variant="ghost" onClick={() => setEditing(m.id)} aria-label="Edit"><Pencil className="size-3.5" /></Button>
                    {m.status === "active" && <Button size="sm" variant="ghost" onClick={() => call(() => api(`/memories/${m.id}/withdraw`, { method: "POST" }))}><Undo2 className="size-3.5" />Withdraw</Button>}
                    <Button size="sm" variant="ghost" onClick={() => call(() => api(`/memories/${m.id}`, { method: "DELETE" }))} aria-label="Delete"><Trash2 className="size-3.5 text-red-500" /></Button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}

function EditRow({ m, onSave, onCancel }: { m: Mem; onSave: (c: string) => void; onCancel: () => void }) {
  const [c, setC] = useState(m.content);
  return (
    <form className="flex flex-1 gap-2" onSubmit={(e) => { e.preventDefault(); onSave(c); }}>
      <Input value={c} onChange={(e) => setC(e.target.value)} autoFocus />
      <Button size="sm">Save</Button><Button size="sm" variant="ghost" type="button" onClick={onCancel}>Cancel</Button>
    </form>
  );
}
