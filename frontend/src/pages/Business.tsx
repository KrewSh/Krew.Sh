import { useState } from "react";
import { FileText, Package } from "lucide-react";
import { api, eur, when } from "../lib/api";
import { useResource } from "../lib/hooks";
import { isStaff, useUser } from "../App";
import { Badge, Button, Card, CardHeader, Empty, ErrorNote, Input, PageHeader, Spinner, StatusBadge, Table, Td, Textarea, cn } from "../components/ui";

const TABS = ["Products", "Ingredients", "Pickup slots", "Orders", "Documents"] as const;

export default function Business() {
  const user = useUser();
  const tabs = TABS.filter((t) => isStaff(user) || t !== "Ingredients");
  const [tab, setTab] = useState<(typeof TABS)[number]>("Products");
  return (
    <>
      <PageHeader title="Business" description={isStaff(user) ? "Products, stock, pickup capacity, orders and documents for Sunrise Bakery." : "Products, pickup slots, your orders and documents."} />
      <div className="mb-4 flex gap-1 border-b border-zinc-200 dark:border-zinc-800" role="tablist">
        {tabs.map((t) => <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)} className={cn("-mb-px border-b-2 px-3 py-2 text-sm", tab === t ? "border-brand-600 font-medium" : "border-transparent text-zinc-500 hover:text-zinc-800")}>{t}</button>)}
      </div>
      {tab === "Products" && <Products staff={isStaff(user)} />}
      {tab === "Ingredients" && <Ingredients />}
      {tab === "Pickup slots" && <Slots staff={isStaff(user)} />}
      {tab === "Orders" && <Orders staff={isStaff(user)} />}
      {tab === "Documents" && <Documents staff={isStaff(user)} />}
    </>
  );
}

function useAction(reload: () => Promise<void>) {
  const [error, setError] = useState<string | null>(null);
  return { error, run: async (fn: () => Promise<unknown>) => { try { setError(null); await fn(); await reload(); } catch (e) { setError(e instanceof Error ? e.message : "Failed"); } } };
}

function Products({ staff }: { staff: boolean }) {
  const r = useResource<any[]>("/products");
  const a = useAction(r.reload);
  if (!r.data) return <Spinner />;
  return (
    <Card>
      <ErrorNote error={a.error ?? r.error} />
      <Table head={["Product", "Price", "In stock", "Ingredient capacity", "Allergens", ...(staff ? ["Actions"] : [])]}>
        {r.data.map((p) => (
          <tr key={p.id}>
            <Td><div className="font-medium">{p.name}</div><div className="text-xs text-zinc-500">{p.sku} · {p.category}</div></Td>
            <Td className="num">{staff ? <Input type="number" className="h-8 w-24" defaultValue={p.price_cents} onBlur={(e) => Number(e.target.value) !== p.price_cents && a.run(() => api(`/products/${p.id}`, { method: "PATCH", json: { price_cents: Number(e.target.value) } }))} /> : eur(p.price_cents)}</Td>
            <Td className="num">{staff ? <Input type="number" className="h-8 w-20" defaultValue={p.on_hand} onBlur={(e) => Number(e.target.value) !== p.on_hand && a.run(() => api(`/products/${p.id}`, { method: "PATCH", json: { on_hand: Number(e.target.value) } }))} /> : p.on_hand}</Td>
            <Td className="num text-zinc-500">{p.ingredient_limit}{p.short_ingredients?.length ? <span className="ml-1 text-amber-600">short: {p.short_ingredients.join(", ")}</span> : null}</Td>
            <Td><div className="flex flex-wrap gap-1">{p.allergens.map((x: string) => <Badge key={x}>{x}</Badge>)}<Badge tone={p.allergens_verified ? "green" : "amber"}>{p.allergens_verified ? "verified" : "unverified"}</Badge></div></Td>
            {staff && <Td><Button size="sm" variant="secondary" onClick={() => a.run(() => api(`/products/${p.id}`, { method: "PATCH", json: { allergens_verified: !p.allergens_verified } }))}>{p.allergens_verified ? "Unverify" : "Verify allergens"}</Button></Td>}
          </tr>
        ))}
      </Table>
    </Card>
  );
}

function Ingredients() {
  const r = useResource<any[]>("/ingredients");
  const a = useAction(r.reload);
  if (!r.data) return <Spinner />;
  return (
    <Card>
      <ErrorNote error={a.error} />
      <Table head={["Ingredient", "Stock", "Unit"]}>
        {r.data.map((i) => (
          <tr key={i.id}><Td className="font-medium">{i.name}</Td>
            <Td><Input type="number" step="0.1" className="h-8 w-28" defaultValue={i.stock} onBlur={(e) => Number(e.target.value) !== i.stock && a.run(() => api(`/ingredients/${i.id}`, { method: "PATCH", json: { stock: Number(e.target.value) } }))} /></Td>
            <Td className="text-zinc-500">{i.unit}</Td></tr>
        ))}
      </Table>
    </Card>
  );
}

function Slots({ staff }: { staff: boolean }) {
  const r = useResource<any[]>("/slots");
  const a = useAction(r.reload);
  if (!r.data) return <Spinner />;
  return (
    <Card>
      <ErrorNote error={a.error} />
      <Table head={["Pickup window", "Booked", "Capacity", "Load"]}>
        {r.data.slice(0, 48).map((s) => (
          <tr key={s.id}>
            <Td>{when(s.starts_at)}–{new Date(s.ends_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</Td>
            <Td className="num">{s.booked}</Td>
            <Td>{staff ? <Input type="number" className="h-8 w-20" defaultValue={s.capacity} onBlur={(e) => Number(e.target.value) !== s.capacity && a.run(() => api(`/slots/${s.id}`, { method: "PATCH", json: { capacity: Number(e.target.value) } }))} /> : s.capacity}</Td>
            <Td><div className="h-1.5 w-32 overflow-hidden rounded-full bg-zinc-100 dark:bg-zinc-800"><div className={cn("h-full", s.booked >= s.capacity ? "bg-red-500" : "bg-brand-500")} style={{ width: `${Math.min(100, (s.booked / Math.max(1, s.capacity)) * 100)}%` }} /></div></Td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

const ACTIVE = ["confirmed", "ready"];
// Staff fulfilment steps per status (see bakery.TRANSITIONS); cancelling is separate because it restores stock.
const NEXT: Record<string, { status: string; label: string; confirm?: string }[]> = {
  confirmed: [{ status: "ready", label: "Mark ready" }],
  ready: [{ status: "collected", label: "Collected" }, { status: "no_show", label: "No-show", confirm: "Mark this order as a no-show? The set-aside goods are not returned to stock." }],
};

function Orders({ staff }: { staff: boolean }) {
  const r = useResource<any[]>("/orders");
  const a = useAction(r.reload);
  const [filter, setFilter] = useState<"active" | "all">(staff ? "active" : "all");
  if (!r.data) return <Spinner />;
  if (!r.data.length) return <Card><Empty icon={<Package className="size-5" />} title="No orders yet">Orders placed through the agent appear here.</Empty></Card>;
  const all = r.data;
  const active = all.filter((o) => ACTIVE.includes(o.status));
  const rows = filter === "active" ? active : all;
  const setStatus = (id: number, status: string) => a.run(() => api(`/orders/${id}/status`, { method: "POST", json: { status } }));
  const cancel = (id: number) => confirm(`Cancel order #${id}? Its items go back into stock.`) && a.run(() => api(`/orders/${id}/cancel`, { method: "POST" }));
  return (
    <Card>
      {staff && (
        <div className="flex items-center gap-1 border-b border-zinc-100 px-5 py-2 text-sm dark:border-zinc-800">
          {(["active", "all"] as const).map((f) => (
            <button key={f} onClick={() => setFilter(f)} className={cn("rounded-md px-2.5 py-1", filter === f ? "bg-zinc-100 font-medium dark:bg-zinc-800" : "text-zinc-500 hover:text-zinc-800")}>
              {f === "active" ? `To prepare (${active.length})` : `All orders (${all.length})`}
            </button>
          ))}
        </div>
      )}
      <ErrorNote error={a.error} />
      {!rows.length ? <Empty icon={<Package className="size-5" />} title="Nothing to prepare">All active orders have been collected or cancelled.</Empty> : (
        <Table head={["Order", ...(staff ? ["Customer"] : []), "Items", "Pickup", "Total", "Status", ""]}>
          {rows.map((o) => (
            <tr key={o.id}>
              <Td className="font-medium">#{o.id}<div className="text-xs font-normal text-zinc-500">{when(o.created_at)}</div></Td>
              {staff && <Td className="text-xs">{o.customer}</Td>}
              <Td className="text-xs">{o.items.map((i: any) => `${i.quantity} × ${i.name}`).join(", ")}</Td>
              <Td className="text-xs">{when(o.slot?.starts_at)}</Td>
              <Td className="num">{eur(o.total_cents)}</Td>
              <Td><StatusBadge status={o.status} /></Td>
              <Td>
                <div className="flex justify-end gap-1">
                  {staff && (NEXT[o.status] ?? []).map((n) => (
                    <Button key={n.status} size="sm" variant={n.status === "no_show" ? "secondary" : "primary"} onClick={() => (!n.confirm || confirm(n.confirm)) && setStatus(o.id, n.status)}>{n.label}</Button>
                  ))}
                  {o.status === "confirmed" && <Button size="sm" variant="secondary" onClick={() => cancel(o.id)}>Cancel</Button>}
                </div>
              </Td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}

function Documents({ staff }: { staff: boolean }) {
  const r = useResource<any[]>("/documents");
  const a = useAction(r.reload);
  const [d, setD] = useState({ title: "", body: "", visibility: staff ? "public" : "private" });
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_1fr]">
      <Card>
        <CardHeader title="Documents" description="Retrieval only returns chunks you are allowed to see. Prices and stock never come from documents." />
        {!r.data ? <Spinner /> : !r.data.length ? <Empty icon={<FileText className="size-5" />} title="No documents" /> : (
          <ul className="divide-y divide-zinc-100 dark:divide-zinc-800">{r.data.map((x) => <li key={x.id} className="flex items-center justify-between px-5 py-3 text-sm"><span>{x.title}</span><span className="flex gap-2"><Badge tone={x.visibility === "public" ? "green" : x.visibility === "staff" ? "blue" : "gray"}>{x.visibility}</Badge><span className="text-xs text-zinc-500">{x.chunks} chunks</span></span></li>)}</ul>
        )}
      </Card>
      <Card>
        <CardHeader title="Add a document" description="Text is chunked and embedded into pgvector." />
        <form className="space-y-3 p-5" onSubmit={(e) => { e.preventDefault(); a.run(() => api("/documents", { method: "POST", json: d })).then(() => setD({ ...d, title: "", body: "" })); }}>
          <Input placeholder="Title" value={d.title} onChange={(e) => setD({ ...d, title: e.target.value })} />
          <Textarea rows={6} placeholder="Document text" value={d.body} onChange={(e) => setD({ ...d, body: e.target.value })} />
          <select className="h-10 rounded-lg border border-zinc-200 bg-white px-3 text-sm dark:border-zinc-800 dark:bg-zinc-950" value={d.visibility} onChange={(e) => setD({ ...d, visibility: e.target.value })}>
            {(staff ? ["public", "staff", "private"] : ["private"]).map((v) => <option key={v}>{v}</option>)}
          </select>
          <ErrorNote error={a.error} />
          <Button disabled={d.title.length < 2 || d.body.length < 10}>Ingest</Button>
        </form>
      </Card>
    </div>
  );
}
