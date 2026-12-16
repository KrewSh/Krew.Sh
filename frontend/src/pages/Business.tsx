import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { CheckCircle2 } from "lucide-react";
import { api, inr, slotTime, slotWhen, when } from "../lib/api";
import { useResource } from "../lib/hooks";
import { isStaff, useUser } from "../App";
import { Badge, Button, Card, CardHeader, Empty, ErrorNote, Input, Meter, NumberField, PageHeader, Select, Spinner, StatusBadge, Table, Tabs, Td, Textarea, cn, useConfirm } from "../components/ui";
import { ProductThumb } from "../components/art";

// Daily operations first. Ingredients and Production are staff-only (the API enforces this too).
const STAFF_TABS = ["Orders", "Production", "Ingredients", "Products", "Pickup slots", "Documents"] as const;
const CUSTOMER_TABS = ["Orders", "Products", "Pickup slots", "Documents"] as const;
type Tab = (typeof STAFF_TABS)[number];

export default function Business() {
  const user = useUser();
  const staff = isStaff(user);
  const tabs: readonly Tab[] = staff ? STAFF_TABS : CUSTOMER_TABS;
  const [params, setParams] = useSearchParams();
  const requested = params.get("tab") as Tab | null;
  const tab: Tab = requested && tabs.includes(requested) ? requested : "Orders";
  return (
    <>
      <PageHeader eyebrow={staff ? "Bakery operations" : "Sunrise Bakery"} title={staff ? "Bakery operations" : "My bakery"}
        description={staff ? "Orders, production, ingredients, products and pickup capacity for Sunrise Bakery." : "Your orders, our products and pickup times."}
        art={<img src="/photos/croissant.jpg" alt="Freshly baked croissants" className="h-20 w-28 rounded-md object-cover" />} />
      <Tabs tabs={tabs} value={tab} onChange={(t) => setParams({ tab: t }, { replace: true })} />
      {tab === "Orders" && <Orders staff={staff} />}
      {tab === "Production" && <Production />}
      {tab === "Ingredients" && <Ingredients />}
      {tab === "Products" && <Products staff={staff} />}
      {tab === "Pickup slots" && <Slots staff={staff} />}
      {tab === "Documents" && <Documents staff={staff} />}
    </>
  );
}

/** Runs a write, reloads the data, and shows either the error or a short success message. */
function useAction(reload: () => Promise<void>) {
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  useEffect(() => { if (!notice) return; const t = setTimeout(() => setNotice(null), 5000); return () => clearTimeout(t); }, [notice]);
  const run = async (fn: () => Promise<unknown>, success?: string) => {
    try { setError(null); setNotice(null); await fn(); await reload(); if (success) setNotice(success); return true; }
    catch (e) { setError(e instanceof Error ? e.message : "Failed"); return false; }
  };
  return { error, notice, run };
}

function Feedback({ a, error }: { a: { error: string | null; notice: string | null }; error?: string | null }) {
  return (
    <>
      <ErrorNote error={a.error ?? error ?? null} />
      {a.notice && <div role="status" className="m-3 flex items-center gap-2 rounded-md border-l-2 border-brand-600 bg-brand-50 px-3.5 py-2.5 text-sm text-brand-800 dark:bg-brand-900/40 dark:text-brand-200"><CheckCircle2 className="size-4 shrink-0" />{a.notice}</div>}
    </>
  );
}

function Products({ staff }: { staff: boolean }) {
  const r = useResource<any[]>("/products");
  const a = useAction(r.reload);
  if (!r.data) return <Spinner />;
  const patch = (p: any, json: object, msg: string) => a.run(() => api(`/products/${p.id}`, { method: "PATCH", json }), msg);
  return (
    <Card>
      <CardHeader title="Products" description={staff ? "Change a price or stock count and press Save. Live prices and stock always come from here, never from documents." : "Live prices and stock."} />
      <Feedback a={a} error={r.error} />
      <Table head={["Product", "Price", "In stock", "Ingredients for", "Allergens", ...(staff ? [""] : [])]}>
        {r.data.map((p) => (
          <tr key={p.id} className="hover:bg-zinc-100/50">
            <Td><div className="flex items-center gap-3"><ProductThumb sku={p.sku} category={p.category} name={p.name} /><div><div className="font-medium">{p.name}</div><div className="text-xs text-zinc-500">{p.sku} · {p.category}</div></div></div></Td>
            <Td className="num">{staff ? <NumberField label={`Price of ${p.name} in rupees`} value={p.price_cents / 100} step={1} prefix="₹" width="w-24" onSave={(v) => patch(p, { price_cents: Math.round(v * 100) }, `${p.name} now costs ${inr(Math.round(v * 100))}.`)} /> : <span className="font-medium">{inr(p.price_cents)}</span>}</Td>
            <Td className="num">{staff ? <NumberField label={`Stock of ${p.name}`} value={p.on_hand} width="w-20" onSave={(v) => patch(p, { on_hand: v }, `${p.name} stock set to ${v}.`)} /> : p.on_hand}</Td>
            <Td className="num text-zinc-600">{p.ingredient_limit}{p.short_ingredients?.length ? <div className="text-xs text-red-600">short: {p.short_ingredients.join(", ")}</div> : null}</Td>
            <Td><div className="flex flex-wrap gap-1">{p.allergens.map((x: string) => <Badge key={x}>{x}</Badge>)}<Badge tone={p.allergens_verified ? "green" : "amber"}>{p.allergens_verified ? "verified" : "unverified"}</Badge></div></Td>
            {staff && <Td className="text-right"><Button size="sm" variant="secondary" onClick={() => patch(p, { allergens_verified: !p.allergens_verified }, p.allergens_verified ? `${p.name}: allergens marked unverified.` : `${p.name}: allergens verified.`)}>{p.allergens_verified ? "Unverify" : "Verify allergens"}</Button></Td>}
          </tr>
        ))}
      </Table>
    </Card>
  );
}

function Ingredients() {
  const r = useResource<any[]>("/ingredients");
  const a = useAction(r.reload);
  const [amount, setAmount] = useState<Record<number, string>>({});
  if (!r.data) return <Spinner />;
  const adjust = async (i: any, sign: 1 | -1) => {
    const n = Number(amount[i.id]);
    if (!n || n <= 0) return;
    const ok = await a.run(() => api(`/ingredients/${i.id}/adjust`, { method: "POST", json: { delta: sign * n } }), sign > 0 ? `Added ${n} ${i.unit} of ${i.name}.` : `Removed ${n} ${i.unit} of ${i.name}.`);
    if (ok) setAmount((m) => ({ ...m, [i.id]: "" }));
  };
  const low = r.data.filter((i) => i.status !== "ok");
  return (
    <Card>
      <CardHeader title="Ingredient stock" description={low.length ? `${low.length} ingredient${low.length > 1 ? "s are" : " is"} at or below the reorder level: ${low.map((i) => i.name).join(", ")}.` : "All ingredients are above their reorder level."} />
      <Feedback a={a} error={r.error} />
      <Table head={["Ingredient", "Used in", "In stock", "Reorder level", "Status", "Delivery / usage"]}>
        {r.data.map((i) => (
          <tr key={i.id} className={cn("hover:bg-zinc-100/50", i.status !== "ok" && "bg-red-50/30")}>
            <Td className="font-medium">{i.name}</Td>
            <Td className="text-xs text-zinc-500">{i.used_by.join(", ") || "—"}</Td>
            <Td><div className="num whitespace-nowrap font-medium">{i.stock} {i.unit}</div><div className="mt-1"><Meter value={i.stock} level={i.reorder_level} /></div></Td>
            <Td className="num whitespace-nowrap text-zinc-500">{i.reorder_level} {i.unit}</Td>
            <Td><StatusBadge status={i.status === "ok" ? "in_stock" : i.status === "low" ? "low_stock" : "out_of_stock"} /></Td>
            <Td>
              <div className="flex items-center gap-1.5">
                <Input type="number" min="0" step="0.1" placeholder={i.unit} aria-label={`Amount of ${i.name}`} className="h-8 w-24" value={amount[i.id] ?? ""} onChange={(e) => setAmount((m) => ({ ...m, [i.id]: e.target.value }))} />
                <Button size="sm" disabled={!(Number(amount[i.id]) > 0)} onClick={() => adjust(i, 1)}>Add</Button>
                <Button size="sm" variant="secondary" disabled={!(Number(amount[i.id]) > 0)} onClick={() => adjust(i, -1)}>Remove</Button>
              </div>
            </Td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

function Production() {
  const r = useResource<any[]>("/production");
  const products = useResource<any[]>("/products");
  const a = useAction(async () => { await r.reload(); await products.reload(); });
  const ask = useConfirm();
  const [form, setForm] = useState({ product_id: "", quantity: "12" });
  const plan = (e: React.FormEvent) => {
    e.preventDefault();
    const name = products.data?.find((p) => String(p.id) === form.product_id)?.name ?? "product";
    a.run(() => api("/production", { method: "POST", json: { product_id: Number(form.product_id), quantity: Number(form.quantity) } }), `Planned ${form.quantity} × ${name}.`);
  };
  const complete = async (x: any) => {
    const ok = await ask({ title: `Complete ${x.quantity} × ${x.product}?`, confirmLabel: "Complete batch",
      body: <>This uses {x.requirements.map((q: any) => `${q.needed} ${q.unit} ${q.name}`).join(", ")} and adds {x.quantity} to stock, all in one transaction.</> });
    if (ok) a.run(() => api(`/production/${x.id}/complete`, { method: "POST" }), `Batch #${x.id} completed: ${x.quantity} × ${x.product} added to stock.`);
  };
  const cancel = async (x: any) => {
    const ok = await ask({ title: `Cancel batch #${x.id}?`, body: <>The production task for {x.quantity} × {x.product} is cancelled. No ingredients have been used yet.</>, confirmLabel: "Cancel batch", tone: "danger" });
    if (ok) a.run(() => api(`/production/${x.id}/cancel`, { method: "POST" }), `Batch #${x.id} cancelled.`);
  };
  // Shared by the table (wide screens) and the cards (phones), so both run exactly the same actions.
  const actions = (x: any) => x.status === "planned" && (
    <>
      <Button size="sm" disabled={!x.can_complete} title={x.can_complete ? undefined : "Not enough ingredients"} onClick={() => complete(x)}>Complete</Button>
      <Button size="sm" variant="secondary" onClick={() => cancel(x)}>Cancel</Button>
    </>
  );
  const needs = (x: any) => x.status !== "planned" ? <span className="text-zinc-500">—</span> : x.requirements.map((q: any) => (
    <div key={q.ingredient_id} className={cn(!q.enough && "font-medium text-red-600")}>{q.needed} {q.unit} {q.name} <span className="text-zinc-500">(have {q.in_stock})</span></div>
  ));
  const status = (x: any) => <StatusBadge status={x.status === "planned" && !x.can_complete ? "short_of_ingredients" : x.status} />;
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Plan a production task" description="Planning uses nothing. Completing the task uses the recipe's ingredients and adds the baked items to stock, all at once." />
        <form className="flex flex-wrap items-end gap-3 p-5" onSubmit={plan}>
          <label className="flex flex-col gap-1 text-xs font-medium">Product
            <Select required aria-label="Product" className="w-80 max-w-full" value={form.product_id} onChange={(e) => setForm({ ...form, product_id: e.target.value })}>
              <option value="">Choose a product</option>
              {(products.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name} · {p.on_hand} in stock · ingredients for {p.ingredient_limit}</option>)}
            </Select>
          </label>
          <label className="flex flex-col gap-1 text-xs font-medium">Quantity<Input type="number" min="1" max="500" required className="w-28" value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} /></label>
          <Button disabled={!form.product_id || !(Number(form.quantity) >= 1)}>Plan task</Button>
        </form>
      </Card>
      <Card>
        <CardHeader title="Production tasks" description="Planned batches first" />
        <Feedback a={a} error={r.error} />
        {!r.data ? <Spinner /> : !r.data.length ? <Empty title="No production tasks">Plan a task above.</Empty> : (<>
          <ul className="divide-y divide-zinc-200 md:hidden dark:divide-zinc-800">
            {r.data.map((x) => (
              <li key={x.id} data-card={`task-${x.id}`} className="space-y-2 px-5 py-4">
                <div className="flex items-start justify-between gap-3">
                  <div><span className="font-medium num">{x.quantity} ×</span> {x.product}<div className="text-xs text-zinc-500">#{x.id} · {when(x.completed_at ?? x.created_at)}</div></div>
                  {status(x)}
                </div>
                {x.status === "planned" && <div className="text-xs">{needs(x)}</div>}
                {x.status === "planned" && <div className="flex flex-wrap gap-2 pt-1">{actions(x)}</div>}
              </li>
            ))}
          </ul>
          <div className="hidden md:block">
            <Table head={["Task", "Product", "Ingredients needed", "Status", ""]}>
              {r.data.map((x) => (
                <tr key={x.id} className="hover:bg-zinc-100/50">
                  <Td className="font-medium">#{x.id}<div className="whitespace-nowrap text-xs font-normal text-zinc-500">{when(x.completed_at ?? x.created_at)}</div></Td>
                  <Td className="whitespace-nowrap"><span className="font-medium num">{x.quantity} ×</span> {x.product}</Td>
                  <Td className="text-xs">{needs(x)}</Td>
                  <Td>{status(x)}</Td>
                  <Td><div className="flex justify-end gap-1.5">{actions(x)}</div></Td>
                </tr>
              ))}
            </Table>
          </div>
        </>)}
      </Card>
    </div>
  );
}

function Slots({ staff }: { staff: boolean }) {
  const r = useResource<any[]>("/slots");
  const a = useAction(r.reload);
  if (!r.data) return <Spinner />;
  return (
    <Card>
      <CardHeader title="Pickup slots" description={staff ? "Change a slot's capacity and press Save. Capacity can't go below the orders already booked." : "Two-hour pickup windows and how full they are."} />
      <Feedback a={a} />
      <Table head={["Pickup window", "Booked", "Capacity", "Load"]}>
        {r.data.slice(0, 48).map((s) => (
          <tr key={s.id} className="hover:bg-zinc-100/50">
            <Td className="whitespace-nowrap">{slotWhen(s.starts_at)}–{slotTime(s.ends_at)}</Td>
            <Td className="num">{s.booked}</Td>
            <Td>{staff ? <NumberField label={`Capacity of slot ${s.id}`} value={s.capacity} width="w-20" onSave={(v) => a.run(() => api(`/slots/${s.id}`, { method: "PATCH", json: { capacity: v } }), `Capacity for ${when(s.starts_at)} set to ${v}.`)} /> : s.capacity}</Td>
            <Td><div className="h-1.5 w-32 overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800"><div className={cn("h-full rounded-full", s.booked >= s.capacity ? "bg-red-500" : s.booked / Math.max(1, s.capacity) >= 0.75 ? "bg-amber-400" : "bg-brand-500")} style={{ width: `${Math.min(100, (s.booked / Math.max(1, s.capacity)) * 100)}%` }} /></div></Td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

const ACTIVE = ["confirmed", "ready"];
// Staff fulfilment steps per status (see bakery.TRANSITIONS); cancelling is separate because it restores stock.
const NEXT: Record<string, { status: string; label: string; done: string; confirm?: string }[]> = {
  confirmed: [{ status: "ready", label: "Mark ready", done: "is ready for pickup" }],
  ready: [{ status: "collected", label: "Collected", done: "was collected" },
          { status: "no_show", label: "No-show", done: "was marked as a no-show", confirm: "The set-aside goods are not returned to stock." }],
};

function Orders({ staff }: { staff: boolean }) {
  const r = useResource<any[]>("/orders");
  const a = useAction(r.reload);
  const ask = useConfirm();
  const [filter, setFilter] = useState<"active" | "all">(staff ? "active" : "all");
  if (!r.data) return <Spinner />;
  if (!r.data.length) return <Card><Empty title="No orders yet">Orders placed through the AI assistant appear here.</Empty></Card>;
  const all = r.data;
  const active = all.filter((o) => ACTIVE.includes(o.status));
  const rows = filter === "active" ? active : all;
  const step = async (o: any, n: (typeof NEXT)[string][number]) => {
    if (n.confirm && !(await ask({ title: `Mark order #${o.id} as a no-show?`, body: n.confirm, confirmLabel: "Mark no-show", tone: "danger" }))) return;
    a.run(() => api(`/orders/${o.id}/status`, { method: "POST", json: { status: n.status } }), `Order #${o.id} ${n.done}.`);
  };
  const cancel = async (o: any) => {
    const ok = await ask({ title: `Cancel order #${o.id}?`, body: <>{o.items.map((i: any) => `${i.quantity} × ${i.name}`).join(", ")} go back into stock and the pickup slot is freed.</>, confirmLabel: "Cancel order", tone: "danger" });
    if (ok) a.run(() => api(`/orders/${o.id}/cancel`, { method: "POST" }), `Order #${o.id} cancelled. Its items are back in stock.`);
  };
  // Shared by the table (wide screens) and the cards (phones), so both run exactly the same actions.
  const actions = (o: any) => (
    <>
      {staff && (NEXT[o.status] ?? []).map((n) => (
        <Button key={n.status} size="sm" variant={n.status === "no_show" ? "secondary" : "primary"} onClick={() => step(o, n)}>{n.label}</Button>
      ))}
      {o.status === "confirmed" && <Button size="sm" variant="secondary" onClick={() => cancel(o)}>Cancel</Button>}
    </>
  );
  const hasActions = (o: any) => (staff && !!NEXT[o.status]) || o.status === "confirmed";
  const items = (o: any) => o.items.map((i: any) => `${i.quantity} × ${i.name}`).join(", ");
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-200 px-5 pb-3 pt-4 dark:border-zinc-800">
        <h2 className="font-display text-lg font-medium">{staff ? "Customer orders" : "My orders"}</h2>
        {staff && (
          <div className="flex gap-1 rounded-md bg-zinc-100 p-0.5 text-sm dark:bg-zinc-800">
            {(["active", "all"] as const).map((f) => (
              <button key={f} onClick={() => setFilter(f)} className={cn("rounded-lg px-3 py-1", filter === f ? "bg-vanilla font-medium text-zinc-900 shadow-sm dark:bg-zinc-900 dark:text-zinc-50" : "text-zinc-600 hover:text-zinc-900")}>
                {f === "active" ? `To prepare (${active.length})` : `All orders (${all.length})`}
              </button>
            ))}
          </div>
        )}
      </div>
      <Feedback a={a} />
      {!rows.length ? <Empty title="Nothing to prepare">All active orders have been collected or cancelled.</Empty> : (<>
        <ul className="divide-y divide-zinc-200 md:hidden dark:divide-zinc-800">
          {rows.map((o) => (
            <li key={o.id} data-card={`order-${o.id}`} className="space-y-2 px-5 py-4">
              <div className="flex items-start justify-between gap-3">
                <div><span className="font-medium">#{o.id}</span>{staff && <span> · {o.customer}</span>}<div className="text-xs text-zinc-500">Placed {when(o.created_at)}</div></div>
                <StatusBadge status={o.status} />
              </div>
              <div className="text-sm">{items(o)}</div>
              <div className="flex items-baseline justify-between gap-3 text-xs"><span className="text-zinc-500">Pickup {slotWhen(o.slot?.starts_at)}</span><span className="num text-sm font-medium">{inr(o.total_cents)}</span></div>
              {hasActions(o) && <div className="flex flex-wrap gap-2 pt-1">{actions(o)}</div>}
            </li>
          ))}
        </ul>
        <div className="hidden md:block">
          <Table head={["Order", ...(staff ? ["Customer"] : []), "Items", "Pickup", "Total", "Status", ""]}>
            {rows.map((o) => (
              <tr key={o.id} className="hover:bg-zinc-100/50">
                <Td className="font-medium">#{o.id}<div className="whitespace-nowrap text-xs font-normal text-zinc-500">{when(o.created_at)}</div></Td>
                {staff && <Td className="whitespace-nowrap text-sm">{o.customer}</Td>}
                <Td className="text-xs">{items(o)}</Td>
                <Td className="whitespace-nowrap text-xs">{slotWhen(o.slot?.starts_at)}</Td>
                <Td className="num font-medium">{inr(o.total_cents)}</Td>
                <Td><StatusBadge status={o.status} /></Td>
                <Td><div className="flex justify-end gap-1.5">{actions(o)}</div></Td>
              </tr>
            ))}
          </Table>
        </div>
      </>)}
    </Card>
  );
}

function Documents({ staff }: { staff: boolean }) {
  const r = useResource<any[]>("/documents");
  const a = useAction(r.reload);
  const [d, setD] = useState({ title: "", body: "", visibility: staff ? "public" : "private" });
  const ingest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (await a.run(() => api("/documents", { method: "POST", json: d }), `"${d.title}" was added and indexed.`)) setD({ ...d, title: "", body: "" });
  };
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_1fr]">
      <Card>
        <CardHeader title="Documents" description="Retrieval only returns chunks you are allowed to see. Prices and stock never come from documents." />
        {!r.data ? <Spinner /> : !r.data.length ? <Empty title="No documents" /> : (
          <ul className="divide-y divide-zinc-200 dark:divide-zinc-800">{r.data.map((x) => <li key={x.id} className="flex items-center justify-between px-5 py-3 text-sm"><span>{x.title}</span><span className="flex gap-2"><Badge tone={x.visibility === "public" ? "green" : x.visibility === "staff" ? "blue" : "gray"}>{x.visibility}</Badge><span className="text-xs text-zinc-500">{x.chunks} chunks</span></span></li>)}</ul>
        )}
      </Card>
      <Card>
        <CardHeader title="Add a document" description="Text is split into chunks and embedded into pgvector." />
        <form className="space-y-3 p-5" onSubmit={ingest}>
          <Input placeholder="Title" value={d.title} onChange={(e) => setD({ ...d, title: e.target.value })} />
          <Textarea rows={6} placeholder="Document text" value={d.body} onChange={(e) => setD({ ...d, body: e.target.value })} />
          <Select aria-label="Visibility" value={d.visibility} onChange={(e) => setD({ ...d, visibility: e.target.value })}>
            {(staff ? ["public", "staff", "private"] : ["private"]).map((v) => <option key={v}>{v}</option>)}
          </Select>
          <Feedback a={a} />
          <Button disabled={d.title.length < 2 || d.body.length < 10}>Add document</Button>
        </form>
      </Card>
    </div>
  );
}
