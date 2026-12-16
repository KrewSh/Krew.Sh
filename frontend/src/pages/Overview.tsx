import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { inr, pct, slotDay as day, slotTime as time, when } from "../lib/api";
import { useResource } from "../lib/hooks";
import { isStaff, useUser } from "../App";
import { Button, Card, CardHeader, Empty, ErrorNote, Meter, Spinner, Stat, StatusBadge, Table, Td } from "../components/ui";
import { ProductThumb, Sprig } from "../components/art";
import { PHOTOS } from "../lib/photos";

type Stats = { total_runs: number; successful_runs: number; failed_runs: number; policy_rejections: number; success_rate: number | null; avg_latency_ms: number | null; est_cost_usd: number; orders: number; by_day: { day: string; succeeded: number; other: number }[] };
type Order = { id: number; status: string; total_cents: number; created_at: string; slot: { starts_at: string; ends_at: string } | null; items: { name: string; quantity: number }[]; customer?: string };
type Ingredient = { id: number; name: string; stock: number; unit: string; reorder_level: number; status: "ok" | "low" | "out"; used_by: string[] };
type Batch = { id: number; product: string; product_id: number; quantity: number; status: string; can_complete: boolean; requirements: { name: string; enough: boolean }[] };
type Product = { id: number; sku: string; name: string; category: string; price_cents: number; allergens: string[]; description: string; on_hand: number; active: boolean };

// Runs per day are grouped by the viewer's own calendar day, like the date in the header.
const UTC_OFFSET_MINUTES = -new Date().getTimezoneOffset();
const isToday = (iso: string) => new Date(iso).toDateString() === new Date().toDateString();
const greeting = () => { const h = new Date().getHours(); return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; };
const items = (o: Order) => o.items.map((i) => `${i.quantity} × ${i.name}`).join(", ");
const More = ({ to, children }: { to: string; children: React.ReactNode }) => <Link to={to} className="-mx-1 -my-1.5 inline-flex px-1 py-1.5 text-xs font-medium text-brand-700 underline-offset-4 hover:underline">{children}</Link>;

export default function Overview() {
  const user = useUser();
  return isStaff(user) ? <StaffDashboard /> : <CustomerDashboard />;
}

/** Slim day header and a short photo band: the page's only decoration. */
function DayHeader({ title, summary, actions }: { title: string; summary: React.ReactNode; actions: React.ReactNode }) {
  const [today] = useState(() => new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" }));
  return (
    <>
      <header className="mb-5 flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="label-caps text-crust-500">{today}</div>
          <h1 className="mt-1 font-display text-4xl font-medium tracking-tight">{title}</h1>
          <p className="mt-1.5 max-w-2xl text-sm text-zinc-600">{summary}</p>
        </div>
        <div className="flex flex-wrap gap-2">{actions}</div>
      </header>
      <div className="relative mb-6 h-36 overflow-hidden rounded-lg md:h-40">
        <img src={PHOTOS.loaves} alt="Artisan loaves cooling on a rack" className="size-full object-cover object-[center_45%]" />
        <div className="absolute inset-0 bg-gradient-to-r from-zinc-950/55 via-zinc-950/10 to-transparent" />
        <div className="absolute bottom-4 left-5 flex items-center gap-2 text-vanilla">
          <Sprig className="h-5 w-12" /><span className="label-caps text-[10px] text-vanilla/90">Sunrise Bakery · Christmas season</span>
        </div>
      </div>
    </>
  );
}

function useOrderDeskLink() {
  const agents = useResource<{ id: number }[]>("/agents");
  return agents.data?.[0] ? `/agents/${agents.data[0].id}` : "/agents";
}

function StaffDashboard() {
  const user = useUser();
  const nav = useNavigate();
  const desk = useOrderDeskLink();
  const orders = useResource<Order[]>("/orders");
  const ingredients = useResource<Ingredient[]>("/ingredients");
  const production = useResource<Batch[]>("/production");
  const stats = useResource<Stats>(`/stats?tz_offset_minutes=${UTC_OFFSET_MINUTES}`);
  const runs = useResource<any[]>("/runs");
  if (orders.loading && !orders.data) return <Spinner />;

  const o = orders.data ?? [];
  const toPrepare = o.filter((x) => x.status === "confirmed");
  const ready = o.filter((x) => x.status === "ready");
  const placedToday = o.filter((x) => isToday(x.created_at) && x.status !== "cancelled");
  const low = (ingredients.data ?? []).filter((i) => i.status !== "ok");
  const planned = (production.data ?? []).filter((b) => b.status === "planned");
  const upcoming = [...toPrepare, ...ready].filter((x) => x.slot).sort((a, b) => a.slot!.starts_at.localeCompare(b.slot!.starts_at)).slice(0, 6);
  const d = stats.data;

  return (
    <>
      <DayHeader title={`${greeting()}, ${user.name.split(" ")[0]}`}
        summary={<>{toPrepare.length ? `${toPrepare.length} order${toPrepare.length === 1 ? "" : "s"} to prepare` : "Every confirmed order is prepared"}
          {" · "}{low.length ? `${low.length} ingredient${low.length === 1 ? "" : "s"} to reorder` : "pantry stocked"}
          {" · "}{planned.length ? `${planned.length} batch${planned.length === 1 ? "" : "es"} planned` : "nothing planned to bake"}.</>}
        actions={<>
          <Button variant="gold" onClick={() => nav("/business?tab=Orders")}>Orders to prepare</Button>
          <Button variant="secondary" onClick={() => nav(desk)}>Open Order Desk</Button>
        </>} />

      <Card className="mb-8 grid grid-cols-2 gap-px overflow-hidden bg-zinc-200 lg:grid-cols-4 dark:bg-zinc-800">
        <Stat label="Orders placed today" value={placedToday.length} hint={`${o.filter((x) => x.status !== "cancelled").length} active and past orders`} onClick={() => nav("/business?tab=Orders")} />
        <Stat label="To prepare" value={toPrepare.length} hint={`${ready.length} ready for pickup`} onClick={() => nav("/business?tab=Orders")} />
        <Stat label="Low-stock ingredients" value={low.length} hint={low.length ? low.map((i) => i.name).join(", ") : "all above reorder level"} onClick={() => nav("/business?tab=Ingredients")} />
        <Stat label="Planned production" value={planned.length} hint={planned.length ? `${planned.reduce((n, b) => n + b.quantity, 0)} items to bake` : "no batches planned"} onClick={() => nav("/business?tab=Production")} />
      </Card>

      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 className="font-display text-2xl font-medium">Today's board</h2>
        <span className="text-xs text-zinc-500">Live from orders, production and stock</span>
      </div>
      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr_1fr]">
        <Card>
          <CardHeader title="Pickups" description="Confirmed and ready, earliest first" action={<More to="/business?tab=Orders">All orders</More>} />
          {upcoming.length ? (
            <ul className="divide-y divide-zinc-200 dark:divide-zinc-800">
              {upcoming.map((x) => (
                <li key={x.id} className="flex gap-4 px-5 py-3">
                  <div className="w-20 shrink-0 whitespace-nowrap"><div className="font-display text-lg leading-tight num">{time(x.slot!.starts_at)}</div><div className="text-[11px] text-zinc-500">{day(x.slot!.starts_at)}</div></div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-baseline justify-between gap-2"><span className="truncate text-sm font-medium">{x.customer ?? "—"}</span><StatusBadge status={x.status} /></div>
                    <div className="mt-0.5 text-xs text-zinc-600">{items(x)}</div>
                    <div className="mt-0.5 text-[11px] text-zinc-500">Order #{x.id} · {inr(x.total_cents)}</div>
                  </div>
                </li>
              ))}
            </ul>
          ) : <Empty title="No pickups waiting">New orders from the Order Desk appear here.</Empty>}
        </Card>

        <Card>
          <CardHeader title="Bake list" description="Planned batches" action={<More to="/business?tab=Production">Plan</More>} />
          {planned.length ? (
            <ul className="divide-y divide-zinc-200 dark:divide-zinc-800">
              {planned.slice(0, 6).map((b) => (
                <li key={b.id} className="px-5 py-3">
                  <div className="text-sm"><span className="font-display text-lg num">{b.quantity}</span> × {b.product}</div>
                  {b.can_complete ? <div className="mt-0.5 text-xs text-brand-700">Ingredients ready</div>
                    : <div className="mt-0.5 text-xs text-red-700 dark:text-red-300">Short of {b.requirements.filter((r) => !r.enough).map((r) => r.name).join(", ")}</div>}
                </li>
              ))}
            </ul>
          ) : <Empty title="Nothing planned">Plan a batch from Production.</Empty>}
        </Card>

        <Card>
          <CardHeader title="Pantry" description="At or below reorder level" action={<More to="/business?tab=Ingredients">Manage</More>} />
          <ErrorNote error={ingredients.error} />
          {low.length ? (
            <ul className="divide-y divide-zinc-200 dark:divide-zinc-800">
              {low.map((i) => (
                <li key={i.id} className="px-5 py-3">
                  <div className="flex items-baseline justify-between gap-2"><span className="text-sm font-medium">{i.name}</span><StatusBadge status={i.status === "out" ? "out_of_stock" : "low_stock"} /></div>
                  <div className="mt-1.5 flex items-center justify-between gap-3"><Meter value={i.stock} level={i.reorder_level} /><span className="text-xs text-zinc-500 num">{i.stock} / {i.reorder_level} {i.unit}</span></div>
                </li>
              ))}
            </ul>
          ) : <Empty title="All stocked up">Every ingredient is above its reorder level.</Empty>}
        </Card>
      </div>

      <section className="mt-12">
        <div className="mb-3 flex items-baseline justify-between">
          <h2 className="font-display text-xl font-medium text-zinc-700 dark:text-zinc-300">Order Desk activity</h2>
          <More to="/runs">Execution monitor</More>
        </div>
        <ErrorNote error={stats.error} />
        {d && (
          <Card className="mb-5 grid grid-cols-2 gap-px overflow-hidden bg-zinc-200 lg:grid-cols-4 dark:bg-zinc-800">
            <Stat label="Conversations" value={d.total_runs} hint={`${d.successful_runs} successful · ${d.failed_runs} failed`} />
            <Stat label="Success rate" value={pct(d.success_rate)} hint="includes correct refusals" />
            <Stat label="Blocked by controller" value={d.policy_rejections} hint="policy rejections" />
            <Stat label="Avg latency" value={d.avg_latency_ms == null ? "—" : `${(d.avg_latency_ms / 1000).toFixed(1)} s`} hint={`$${d.est_cost_usd.toFixed(4)} est. model cost`} />
          </Card>
        )}
        <div className="grid gap-5 lg:grid-cols-[1fr_1.3fr]">
          <Card>
            <CardHeader title="Runs per day" description="Succeeded vs. everything else" />
            <div className="h-52 p-4 text-zinc-500">
              {d && d.by_day.length ? (
                <ResponsiveContainer>
                  <BarChart data={d.by_day}>
                    <XAxis dataKey="day" fontSize={11} tickLine={false} axisLine={false} stroke="currentColor" />
                    <YAxis allowDecimals={false} fontSize={11} tickLine={false} axisLine={false} width={28} stroke="currentColor" />
                    <Tooltip cursor={{ fill: "rgba(122,75,42,.06)" }} contentStyle={{ borderRadius: 6, border: "1px solid #e6d9c3", background: "#fdfaf4" }} />
                    <Bar dataKey="succeeded" name="succeeded" stackId="a" fill="#2f4a36" />
                    <Bar dataKey="other" name="other" stackId="a" fill="#c8954a" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              ) : <Empty title="No runs yet">Open the Order Desk and place an order.</Empty>}
            </div>
          </Card>
          <Card>
            <CardHeader title="Recent conversations" action={<More to="/runs">All runs</More>} />
            {runs.data && runs.data.length ? (
              <Table head={["Request", "Status", "When"]}>
                {runs.data.slice(0, 5).map((r) => (
                  <tr key={r.id} className="hover:bg-zinc-100/60 dark:hover:bg-zinc-800/50">
                    <Td><Link to={`/runs/${r.id}`} className="-my-1 line-clamp-1 py-1 hover:underline">{r.request}</Link></Td>
                    <Td><StatusBadge status={r.status} /></Td>
                    <Td className="whitespace-nowrap text-xs text-zinc-500">{when(r.created_at)}</Td>
                  </tr>
                ))}
              </Table>
            ) : <Empty title="Nothing to show yet" />}
          </Card>
        </div>
      </section>
    </>
  );
}

function CustomerDashboard() {
  const user = useUser();
  const nav = useNavigate();
  const desk = useOrderDeskLink();
  const orders = useResource<Order[]>("/orders");
  const products = useResource<Product[]>("/products");
  if (orders.loading && !orders.data) return <Spinner />;
  const active = (orders.data ?? []).filter((x) => x.status === "confirmed" || x.status === "ready");
  return (
    <>
      <DayHeader title={`${greeting()}, ${user.name.split(" ")[0]}`}
        summary="Tell the Order Desk what you'd like. It checks live stock, prices and pickup times, and nothing is ordered until you confirm."
        actions={<>
          <Button variant="gold" onClick={() => nav(desk)}>Order at the Order Desk</Button>
          <Button variant="secondary" onClick={() => nav("/business?tab=Orders")}>My orders</Button>
        </>} />
      <div className="grid gap-5 lg:grid-cols-[1fr_1.4fr]">
        <Card>
          <CardHeader title="Your pickups" action={<More to="/business?tab=Orders">All orders</More>} />
          <ErrorNote error={orders.error} />
          {active.length ? (
            <ul className="divide-y divide-zinc-200 dark:divide-zinc-800">
              {active.map((x) => (
                <li key={x.id} className="flex gap-4 px-5 py-3.5">
                  <div className="w-20 shrink-0 whitespace-nowrap">{x.slot ? <><div className="font-display text-lg leading-tight num">{time(x.slot.starts_at)}</div><div className="text-[11px] text-zinc-500">{day(x.slot.starts_at)}</div></> : "—"}</div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-baseline justify-between gap-2"><span className="text-sm font-medium">Order #{x.id} · {inr(x.total_cents)}</span><StatusBadge status={x.status} /></div>
                    <div className="mt-0.5 text-xs text-zinc-600">{items(x)}</div>
                  </div>
                </li>
              ))}
            </ul>
          ) : <Empty title="No pickups yet">Ask the Order Desk to put an order together for you.</Empty>}
        </Card>
        <Card>
          <CardHeader title="Our breads and pastries" description="Live prices from the bakery" />
          <ErrorNote error={products.error} />
          <ul className="grid divide-y divide-zinc-200 sm:grid-cols-2 sm:divide-y-0 dark:divide-zinc-800">
            {(products.data ?? []).filter((p) => p.active).map((p) => (
              <li key={p.id} className="flex items-center gap-3 border-zinc-200 px-5 py-3 sm:border-b dark:border-zinc-800">
                <ProductThumb sku={p.sku} category={p.category} name={p.name} />
                <div className="min-w-0 flex-1">
                  <div className="flex items-baseline justify-between gap-2"><span className="truncate text-sm font-medium">{p.name}</span><span className="font-display text-base num">{inr(p.price_cents)}</span></div>
                  <div className="truncate text-xs text-zinc-500">{p.allergens.length ? `Contains ${p.allergens.join(", ")}` : "No listed allergens"}</div>
                </div>
              </li>
            ))}
          </ul>
          <div className="flex justify-end px-5 py-3"><Button size="sm" variant="secondary" onClick={() => nav(desk)}>Start an order</Button></div>
        </Card>
      </div>
    </>
  );
}
