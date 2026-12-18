import { clsx } from "clsx";
import { Loader2, TriangleAlert } from "lucide-react";
import { twMerge } from "tailwind-merge";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import type { ComponentProps, HTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";

export const cn = (...a: Parameters<typeof clsx>) => twMerge(clsx(...a));

type Variant = "primary" | "secondary" | "ghost" | "danger" | "gold";
const variants: Record<Variant, string> = {
  primary: "bg-brand-700 text-vanilla shadow-sm shadow-brand-900/20 hover:bg-brand-800",
  secondary: "border border-zinc-300 bg-vanilla text-zinc-800 hover:border-crust-400 hover:bg-crust-50 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-800",
  ghost: "text-zinc-700 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800",
  danger: "bg-red-600 text-vanilla shadow-sm hover:bg-red-700",
  // kept for existing call sites: the main call to action now uses the single brand accent
  gold: "bg-brand-700 text-vanilla shadow-sm shadow-brand-900/20 hover:bg-brand-800",
};

export function Button({ variant = "primary", size = "md", loading, className, children, disabled, ...p }: ComponentProps<"button"> & { variant?: Variant; size?: "sm" | "md"; loading?: boolean }) {
  return (
    <button
      className={cn("inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg font-medium transition-[color,background-color,border-color,transform] duration-150 active:translate-y-px disabled:pointer-events-none disabled:opacity-45",
        size === "sm" ? "h-8 px-3 text-xs" : "h-10 px-4 text-sm", variants[variant], className)}
      data-variant={variant} disabled={disabled || loading} {...p}>
      {loading && <Loader2 className="size-4 animate-spin" />}
      {children}
    </button>
  );
}

export function Card({ className, ...p }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("paper min-w-0 rounded-xl border border-crumb bg-vanilla dark:border-zinc-800 dark:bg-zinc-900", className)} {...p} />;
}

/** Card heading: serif title over a hairline rule. `icon` is accepted for compatibility but kept quiet. */
export function CardHeader({ title, description, action }: { title: ReactNode; description?: ReactNode; action?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-zinc-200 px-5 pb-3 pt-4 dark:border-zinc-800">
      <div>
        <h2 className="font-display text-lg font-medium leading-snug text-zinc-900 dark:text-zinc-50">{title}</h2>
        {description && <p className="mt-0.5 text-xs leading-relaxed text-zinc-500">{description}</p>}
      </div>
      {action && <div className="pt-1 text-sm">{action}</div>}
    </div>
  );
}

const tones = {
  green: { pill: "bg-brand-50 text-brand-700 ring-brand-200 dark:bg-brand-900/40 dark:text-brand-200", dot: "bg-brand-500" },
  red: { pill: "bg-red-50 text-red-700 ring-red-200 dark:bg-red-900/40 dark:text-red-200", dot: "bg-red-600" },
  amber: { pill: "bg-amber-50 text-amber-800 ring-amber-200 dark:bg-amber-800/30 dark:text-amber-200", dot: "bg-amber-400" },
  blue: { pill: "bg-zinc-100 text-zinc-800 ring-zinc-300 dark:bg-zinc-800 dark:text-zinc-200", dot: "bg-crust-500" },
  gray: { pill: "bg-zinc-100 text-zinc-700 ring-zinc-200 dark:bg-zinc-800 dark:text-zinc-300", dot: "bg-zinc-400" },
};

/** Small tag (allergens, versions, tool names). */
export function Badge({ tone = "gray", children, className }: { tone?: keyof typeof tones; children: ReactNode; className?: string }) {
  return <span className={cn("inline-flex items-center gap-1 whitespace-nowrap rounded px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-inset", tones[tone].pill, className)}>{children}</span>;
}

export const STATUS_TONE: Record<string, keyof typeof tones> = {
  succeeded: "green", answered: "green", active: "green", expired: "amber", withdrawn: "gray", refused: "amber", clarification: "blue", awaiting_confirmation: "blue",
  failed: "red", rejected: "red", running: "gray", ok: "green", fail: "red", info: "gray",
  // order lifecycle
  confirmed: "blue", ready: "amber", collected: "green", no_show: "red", cancelled: "gray",
  // stock and production
  in_stock: "green", low_stock: "amber", out_of_stock: "red", planned: "blue", completed: "green", short_of_ingredients: "red",
};

/** Status as a coloured dot and a word, like a note in an order book. */
export function StatusBadge({ status }: { status: string }) {
  const t = tones[STATUS_TONE[status] ?? "gray"];
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-xs font-medium text-zinc-700 dark:text-zinc-300">
      <span className={cn("size-2 shrink-0 rounded-full", t.dot)} aria-hidden />{status.replace(/_/g, " ")}
    </span>
  );
}

const field = "rounded-md border border-zinc-300 bg-ivory text-sm text-zinc-900 outline-none transition placeholder:text-zinc-500 focus:border-brand-600 focus:ring-2 focus:ring-brand-600/15 dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-100";

export function Input({ className, ...p }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cn("h-10 w-full px-3", field, className)} {...p} />;
}

export function Textarea({ className, ...p }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={cn("w-full px-3 py-2", field, className)} {...p} />;
}

export function Select({ className, ...p }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={cn("h-10 px-3", field, className)} {...p} />;
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return <div className="flex items-center gap-2 p-8 text-sm text-zinc-500"><Loader2 className="size-4 animate-spin text-crust-500" />{label}…</div>;
}

/** Compact empty state: an icon in a soft tile, a short title and one line of guidance, optionally an action. */
export function Empty({ title, children, art, icon, action }: { icon?: ReactNode; title: string; children?: ReactNode; art?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-6 py-8 text-center">
      {art ?? (icon && <div className="mb-3 grid size-10 place-items-center rounded-full bg-beige text-crust-500 dark:bg-zinc-800 dark:text-crust-200">{icon}</div>)}
      <p className="font-display text-base font-medium text-zinc-800 dark:text-zinc-200">{title}</p>
      {children && <div className="mt-1 max-w-xs text-[13px] leading-relaxed text-zinc-500">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <div role="alert" className="m-3 flex items-start gap-2 rounded-md border-l-2 border-red-600 bg-red-50 px-3.5 py-2.5 text-sm text-red-700 dark:bg-red-950/60 dark:text-red-200">
      <TriangleAlert className="mt-0.5 size-4 shrink-0" />{error}
    </div>
  );
}

/** A figure in the ledger style: small caps label, serif number, short note. */
export function Stat({ label, value, hint, onClick, className }: { label: string; value: ReactNode; hint?: ReactNode; icon?: ReactNode; tone?: string; onClick?: () => void; className?: string }) {
  const body = (
    <>
      <div className="label-caps text-crust-500">{label}</div>
      <div className="mt-1 font-display text-4xl leading-none text-zinc-900 num dark:text-zinc-50" data-figure={label}>{value}</div>
      {hint && <div className="mt-1.5 text-xs text-zinc-500">{hint}</div>}
    </>
  );
  const cls = cn("block w-full bg-vanilla px-5 py-4 text-left dark:bg-zinc-900", className);
  return onClick ? <button type="button" onClick={onClick} className={cn(cls, "transition-colors hover:bg-oat/60 dark:hover:bg-zinc-800")}>{body}</button> : <div className={cls}>{body}</div>;
}

export function PageHeader({ title, description, action, eyebrow, art }: { title: string; description?: string; action?: ReactNode; eyebrow?: string; art?: ReactNode }) {
  return (
    <header className="mb-7">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex items-end gap-5">
          {art && <div className="hidden shrink-0 sm:block">{art}</div>}
          <div>
            <div className="label-caps text-crust-500">{eyebrow ?? "Sunrise Bakery"}</div>
            <h1 className="mt-1 font-display text-4xl font-medium tracking-tight text-zinc-900 dark:text-zinc-50">{title}</h1>
            {description && <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">{description}</p>}
          </div>
        </div>
        {action}
      </div>
      <div className="ribbon mt-5 w-24" />
    </header>
  );
}

export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-crumb bg-beige text-left text-zinc-600 dark:border-zinc-700 dark:bg-transparent">
            {head.map((h, i) => <th key={`${h}-${i}`} className="label-caps px-5 pb-2.5 pt-3 font-semibold">{h}</th>)}
          </tr>
        </thead>
        <tbody className="divide-y divide-crumb/70 dark:divide-zinc-800">{children}</tbody>
      </table>
    </div>
  );
}

export const Td = ({ className, ...p }: HTMLAttributes<HTMLTableCellElement>) => <td className={cn("px-5 py-3.5 align-middle", className)} {...p} />;

/** Tabs as an underlined row of words. */
export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: readonly T[]; value: T; onChange: (t: T) => void; icons?: Partial<Record<T, ReactNode>> }) {
  return (
    <div role="tablist" className="mb-6 flex flex-wrap gap-x-6 gap-y-1 border-b border-zinc-300 dark:border-zinc-700">
      {tabs.map((t) => (
        <button key={t} role="tab" aria-selected={value === t} onClick={() => onChange(t)}
          className={cn("-mb-px border-b-2 pb-2.5 pt-1 text-sm transition-colors", value === t ? "border-brand-700 font-medium text-zinc-900 dark:border-brand-300 dark:text-zinc-50" : "border-transparent text-zinc-500 hover:border-zinc-300 hover:text-zinc-800 dark:hover:text-zinc-200")}>
          {t}
        </button>
      ))}
    </div>
  );
}

/** Stock meter: green well above the reorder level, honey when close, cranberry at or below it. */
export function Meter({ value, level, max }: { value: number; level: number; max?: number }) {
  const top = max ?? Math.max(level * 3, value, 1);
  const width = Math.max(0, Math.min(100, (value / top) * 100));
  const color = value <= 0 || value <= level ? "bg-red-600" : value <= level * 1.5 ? "bg-amber-400" : "bg-brand-500";
  return (
    <div className="relative h-1.5 w-28 overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800" aria-hidden>
      <div className={cn("h-full rounded-full", color)} style={{ width: `${width}%` }} />
      {level > 0 && <div className="absolute inset-y-0 w-px bg-zinc-600/60" style={{ left: `${Math.min(100, (level / top) * 100)}%` }} />}
    </div>
  );
}

/** Number field that only saves when the user presses Save (or Enter); Escape restores the saved value. */
export function NumberField({ value, onSave, step = 1, min = 0, max, label, prefix, suffix, decimals, width = "w-24" }: { value: number; onSave: (v: number) => Promise<unknown> | void; step?: number; min?: number; max?: number; label: string; prefix?: string; suffix?: string; decimals?: number; width?: string }) {
  const show = (v: number) => (decimals == null ? String(v) : v.toFixed(decimals));
  const [draft, setDraft] = useState(show(value));
  const [saved, setSaved] = useState(value);
  const [busy, setBusy] = useState(false);
  if (saved !== value) { setSaved(value); setDraft(show(value)); }  // server value changed: show it
  const n = Number(draft);
  const dirty = draft !== "" && !Number.isNaN(n) && n !== value;
  const save = async () => { if (!dirty) return; setBusy(true); try { await onSave(n); } finally { setBusy(false); } };
  return (
    <div className="flex items-center gap-1.5">
      {prefix && <span className="text-sm text-zinc-500">{prefix}</span>}
      <Input type="number" aria-label={label} step={step} min={min} max={max} value={draft} className={cn("h-8", width)}
        onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") save(); if (e.key === "Escape") setDraft(show(value)); }} />
      {suffix && <span className="text-xs text-zinc-500">{suffix}</span>}
      {dirty && <Button size="sm" loading={busy} onClick={save}>Save</Button>}
    </div>
  );
}

// ------------------------------------------------------------------ confirmation dialog

type ConfirmOptions = { title: string; body?: ReactNode; confirmLabel?: string; cancelLabel?: string; tone?: "primary" | "danger" };
type Pending = ConfirmOptions & { resolve: (ok: boolean) => void };
const ConfirmCtx = createContext<(o: ConfirmOptions) => Promise<boolean>>(async () => false);

/** Styled replacement for window.confirm(): `if (await confirm({ title, body })) ...` */
export const useConfirm = () => useContext(ConfirmCtx);

export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [pending, setPending] = useState<Pending | null>(null);
  const ask = useCallback((o: ConfirmOptions) => new Promise<boolean>((resolve) => setPending({ ...o, resolve })), []);
  const okRef = useRef<HTMLButtonElement>(null);
  const close = useCallback((ok: boolean) => setPending((p) => { p?.resolve(ok); return null; }), []);
  useEffect(() => {
    if (!pending) return;
    okRef.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") close(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [pending, close]);
  return (
    <ConfirmCtx.Provider value={ask}>
      {children}
      {pending && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-zinc-950/35 p-4" onMouseDown={(e) => e.target === e.currentTarget && close(false)}>
          <div role="alertdialog" aria-modal="true" aria-labelledby="confirm-title" className="raised w-full max-w-md overflow-hidden rounded-xl border border-zinc-300 bg-vanilla dark:border-zinc-700 dark:bg-zinc-900">
            <div className="px-6 pb-4 pt-6">
              <h2 id="confirm-title" className="font-display text-xl font-medium">{pending.title}</h2>
              {pending.body && <div className="mt-2 text-sm leading-relaxed text-zinc-600 dark:text-zinc-300">{pending.body}</div>}
            </div>
            <div className="flex justify-end gap-2 border-t border-zinc-200 px-6 py-3.5 dark:border-zinc-800">
              <Button variant="secondary" data-confirm="cancel" onClick={() => close(false)}>{pending.cancelLabel ?? "Keep it"}</Button>
              <Button ref={okRef} variant={pending.tone ?? "primary"} data-confirm="ok" onClick={() => close(true)}>{pending.confirmLabel ?? "Confirm"}</Button>
            </div>
          </div>
        </div>
      )}
    </ConfirmCtx.Provider>
  );
}
