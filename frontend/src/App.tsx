import { createContext, useContext, useEffect, useState } from "react";
import { Navigate, NavLink, Route, Routes, useNavigate } from "react-router-dom";
import { Activity, Brain, Cog, FlaskConical, LayoutDashboard, LogOut, MessageSquareText, Moon, Store, Sun } from "lucide-react";
import { api, token } from "./lib/api";
import { ConfirmProvider, cn, Spinner } from "./components/ui";
import { Monogram } from "./components/art";
import { FoveaMark } from "./components/brand";
import Login from "./pages/Login";
import Overview from "./pages/Overview";
import Agents from "./pages/Agents";
import Workspace from "./pages/Workspace";
import Memory from "./pages/Memory";
import Business from "./pages/Business";
import Monitor from "./pages/Monitor";
import Evaluation from "./pages/Evaluation";
import Settings from "./pages/Settings";

export type User = { id: number; name: string; email: string; role: "customer" | "staff" | "admin" };
const UserCtx = createContext<User | null>(null);
export const useUser = () => useContext(UserCtx)!;
export const isStaff = (u: User) => u.role !== "customer";

// Same routes as before, grouped for the bakery: daily operations first, then the research views.
// Customers get a shorter menu; the research pages stay reachable from links (e.g. a run's trace).
const STAFF_NAV = [
  { group: "Bakery", items: [
    { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
    { to: "/agents", label: "Order Desk", icon: MessageSquareText },
    { to: "/business", label: "Bakery operations", icon: Store },
  ] },
  { group: "Verifiable AI", items: [
    { to: "/runs", label: "Execution monitor", icon: Activity },
    { to: "/memory", label: "Memory", icon: Brain },
    { to: "/evaluation", label: "Evaluation", icon: FlaskConical },
  ] },
  { group: "Workspace", items: [{ to: "/settings", label: "Settings", icon: Cog }] },
];
const CUSTOMER_NAV = [
  { group: "Sunrise Bakery", items: [
    { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
    { to: "/agents", label: "Order Desk", icon: MessageSquareText },
    { to: "/business", label: "My bakery", icon: Store },
  ] },
  { group: "Your account", items: [
    { to: "/memory", label: "My memory", icon: Brain },
    { to: "/settings", label: "Settings", icon: Cog },
  ] },
];

export function toggleTheme() {
  const dark = document.documentElement.classList.toggle("dark");
  localStorage.setItem("fovea.theme", dark ? "dark" : "light");
}

export default function App() {
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const nav = useNavigate();
  useEffect(() => {
    if (!token.get()) { setUser(null); return; }
    api<User>("/auth/me").then(setUser).catch(() => setUser(null));
  }, []);
  if (user === undefined) return <Spinner />;
  if (!user) return <Routes><Route path="*" element={<Login onLogin={(u) => { setUser(u); nav("/"); }} />} /></Routes>;
  const menu = isStaff(user) ? STAFF_NAV : CUSTOMER_NAV;

  return (
    <UserCtx.Provider value={user}>
      <ConfirmProvider>
        <div className="flex min-h-dvh">
          <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col border-r border-crumb bg-oat px-3 py-6 md:flex dark:border-zinc-800 dark:bg-zinc-900">
            <div className="mb-7 px-2">
              <div className="flex items-center gap-2 text-zinc-900 dark:text-zinc-50">
                <FoveaMark className="size-5" />
                <span className="font-display text-[19px] font-semibold tracking-tight">Fovea</span>
                <span className="ml-auto rounded-full bg-beige px-2 py-0.5 text-[10px] font-medium text-zinc-600 dark:bg-zinc-800 dark:text-zinc-400">Prototype</span>
              </div>
              <div className="mt-4 flex items-center gap-2.5 rounded-lg border border-crumb bg-vanilla px-2.5 py-2 dark:border-zinc-800 dark:bg-zinc-950">
                <Monogram className="size-8 text-[11px]" />
                <div className="min-w-0 leading-tight">
                  <div className="truncate text-sm font-medium text-zinc-900 dark:text-zinc-50">Sunrise Bakery</div>
                  <div className="text-[11px] text-zinc-500">Pickup ordering</div>
                </div>
              </div>
            </div>
            <nav className="flex flex-col gap-6">
              {menu.map((g) => (
                <div key={g.group}>
                  <div className="label-caps mb-1.5 px-3 text-[10px] text-zinc-500">{g.group}</div>
                  <div className="flex flex-col gap-0.5">
                    {g.items.map(({ to, label, icon: Icon, end }) => (
                      <NavLink key={to} to={to} end={end} className={({ isActive }) => cn("group flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
                        isActive ? "paper bg-vanilla font-medium text-zinc-900 dark:bg-zinc-800 dark:text-zinc-50" : "text-zinc-600 hover:bg-vanilla/70 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800/70 dark:hover:text-zinc-100")}>
                        {({ isActive }) => <><Icon className={cn("size-4 transition-colors", isActive ? "text-brand-700 dark:text-brand-300" : "text-zinc-400 group-hover:text-zinc-600")} />{label}</>}
                      </NavLink>
                    ))}
                  </div>
                </div>
              ))}
            </nav>
            <div className="mt-auto space-y-3 border-t border-crumb pt-4 dark:border-zinc-800">
              <div className="flex items-center gap-3 px-2">
                <span className="grid size-8 place-items-center rounded-full bg-brand-700 font-display text-sm font-semibold text-vanilla dark:bg-brand-800">{user.name.slice(0, 1)}</span>
                <div className="min-w-0 text-xs"><div className="truncate font-medium text-zinc-900 dark:text-zinc-100">{user.name}</div><div className="capitalize text-zinc-500">{user.role}</div></div>
              </div>
              <div className="flex gap-1 px-1">
                <button onClick={toggleTheme} className="grid size-8 place-items-center rounded-lg text-zinc-500 hover:bg-vanilla hover:text-zinc-900 dark:hover:bg-zinc-800" aria-label="Toggle theme" title="Toggle theme"><Sun className="hidden size-4 dark:block" /><Moon className="size-4 dark:hidden" /></button>
                <button onClick={() => { token.clear(); location.href = "/login"; }} className="ml-auto flex items-center gap-2 rounded-lg px-2.5 text-xs text-zinc-600 hover:bg-vanilla hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800"><LogOut className="size-4" />Sign out</button>
              </div>
            </div>
          </aside>
          <main className="min-w-0 flex-1 px-4 py-6 md:px-10 md:py-9">
            <div className="-mx-4 -mt-6 mb-6 flex items-center gap-1 overflow-x-auto border-b border-crumb bg-oat px-4 py-2.5 md:hidden dark:border-zinc-800 dark:bg-zinc-900">
              <FoveaMark className="mr-2 size-5 shrink-0" />
              {menu.flatMap((g) => g.items).map(({ to, label, end }) => <NavLink key={to} to={to} end={end} className={({ isActive }) => cn("shrink-0 rounded-full px-3 py-1.5 text-xs transition-colors", isActive ? "bg-vanilla font-medium text-zinc-900 shadow-sm dark:bg-zinc-800 dark:text-zinc-50" : "text-zinc-600 dark:text-zinc-400")}>{label}</NavLink>)}
            </div>
            <div className="mx-auto max-w-6xl rise">
              <Routes>
                <Route path="/" element={<Overview />} />
                <Route path="/agents" element={<Agents />} />
                <Route path="/agents/:id" element={<Workspace />} />
                <Route path="/memory" element={<Memory />} />
                <Route path="/business" element={<Business />} />
                <Route path="/runs" element={<Monitor />} />
                <Route path="/runs/:id" element={<Monitor />} />
                <Route path="/evaluation" element={<Evaluation />} />
                <Route path="/settings" element={<Settings />} />
                <Route path="*" element={<Navigate to="/" />} />
              </Routes>
            </div>
          </main>
        </div>
      </ConfirmProvider>
    </UserCtx.Provider>
  );
}
