const KEY = "fovea.token";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.status = status; }
}

export const token = { get: () => localStorage.getItem(KEY), set: (t: string) => localStorage.setItem(KEY, t), clear: () => localStorage.removeItem(KEY) };

export async function api<T = any>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(init.headers as Record<string, string>) };
  const t = token.get();
  if (t) headers.Authorization = `Bearer ${t}`;
  if (init.json !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api${path}`, { ...init, headers, body: init.json !== undefined ? JSON.stringify(init.json) : init.body });
  if (res.status === 401 && t) { token.clear(); location.href = "/login"; }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, typeof data.detail === "string" ? data.detail : res.statusText);
  return data as T;
}

// Money is stored in paise (₹1 = 100 paise) and shown in rupees with Indian digit grouping: ₹1,440 or ₹1,50,000.
// Whole rupees are shown without decimals; amounts with paise show two decimals (₹70.50).
const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const rupeesAndPaise = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2 });
export const inr = (paise: number | null | undefined) => (paise == null ? "—" : (paise % 100 ? rupeesAndPaise : rupees).format(paise / 100));
export const pct = (x: number | null | undefined) => (x == null ? "—" : `${Math.round(x * 100)}%`);
export const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");

// Pickup slots run on the bakery's clock: the backend stores UTC instants and reasons about pickup
// times in the bakery's configured timezone ("Friday after 5 PM" means 17:00 bakery time). Show
// them on that clock, not the browser's own timezone, so a 5 PM slot never appears as another hour.
// The zone comes from /api/health at startup (setBakeryClock); the default matches the backend's.
// Times when something happened (an order being placed) still use `when`, in the viewer's local time.
let BAKERY_CLOCK = "Asia/Kolkata";
export const setBakeryClock = (tz: unknown) => {
  if (typeof tz !== "string" || !tz) return;
  try {
    new Intl.DateTimeFormat(undefined, { timeZone: tz });
    BAKERY_CLOCK = tz;
  } catch {
    // Unknown zone name: keep the default rather than breaking every slot label.
  }
};
export const slotWhen = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: BAKERY_CLOCK }) : "—");
export const slotTime = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", timeZone: BAKERY_CLOCK });
export const slotDay = (iso: string) => new Date(iso).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", timeZone: BAKERY_CLOCK });
