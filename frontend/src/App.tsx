import { createContext, useContext, useEffect, useState } from "react";
import { Navigate, NavLink, Route, Routes, useNavigate } from "react-router-dom";
import { Activity, Brain, Cog, FlaskConical, LayoutDashboard, LogOut, MessageSquareText, Moon, Store, Sun } from "lucide-react";
import { api, token } from "./lib/api";
import { ConfirmProvider, cn, Spinner } from "./components/ui";
import { Monogram, Sprig } from "./components/art";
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
            <div className="mb-8 px-2">
              <div className="flex items-center gap-3">
                <Monogram className="size-10 text-sm" />
                <div className="min-w-0">
                  <div className="font-display text-xl font-medium leading-tight text-zinc-900 dark:text-zinc-50">Sunrise Bakery</div>
                  <div className="label-caps mt-0.5 text-[10px] text-crust-500">Fovea · operations</div>
                </div>
              </div>
              <Sprig className="ml-12 mt-2 h-4 w-12" />
            </div>
            <nav className="flex flex-col gap-6">
              {menu.map((g) => (
                <div key={g.group}>
                  <div className="label-caps mb-1.5 px-3 text-[10px] text-zinc-400">{g.group}</div>
                  <div className="flex flex-col">
                    {g.items.map(({ to, label, icon: Icon, end }) => (
                      <NavLink key={to} to={to} end={end} className={({ isActive }) => cn("flex items-center gap-3 border-l-2 px-3 py-1.5 text-sm transition-colors",
                        isActive ? "border-red-600 bg-vanilla font-medium text-zinc-900 dark:bg-zinc-800 dark:text-zinc-50" : "border-transparent text-zinc-600 hover:bg-vanilla/60 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800")}>
                        <Icon className="size-4 text-zinc-400" />{label}
                      </NavLink>
                    ))}
                  </div>
                </div>
              ))}
            </nav>
            <div className="mt-auto space-y-3 border-t border-zinc-200 pt-4 dark:border-zinc-800">
              <div className="flex items-center gap-3 px-2">
                <span className="grid size-8 place-items-center rounded-full bg-crust-100 font-display text-sm font-semibold text-crust-600 dark:bg-zinc-800 dark:text-crust-200">{user.name.slice(0, 1)}</span>
                <div className="min-w-0 text-xs"><div className="truncate font-medium text-zinc-900 dark:text-zinc-100">{user.name}</div><div className="capitalize text-zinc-500">{user.role}</div></div>
              </div>
              <div className="flex gap-1 px-1">
                <button onClick={toggleTheme} className="grid size-8 place-items-center rounded-md text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800" aria-label="Toggle theme"><Sun className="hidden size-4 dark:block" /><Moon className="size-4 dark:hidden" /></button>
                <button onClick={() => { token.clear(); location.href = "/login"; }} className="flex items-center gap-2 rounded-md px-2 text-xs text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800"><LogOut className="size-4" />Sign out</button>
              </div>
            </div>
          </aside>
          <main className="min-w-0 flex-1 px-4 py-6 md:px-10 md:py-9">
            <div className="-mx-4 -mt-6 mb-6 flex items-center gap-1 overflow-x-auto border-b border-crumb bg-oat px-4 py-2.5 md:hidden dark:border-zinc-800 dark:bg-zinc-900">
              <Monogram className="mr-2 size-7 text-[10px]" />
              {menu.flatMap((g) => g.items).map(({ to, label, end }) => <NavLink key={to} to={to} end={end} className={({ isActive }) => cn("shrink-0 border-b-2 px-2.5 py-1 text-xs", isActive ? "border-red-600 font-medium text-zinc-900 dark:text-zinc-50" : "border-transparent text-zinc-600")}>{label}</NavLink>)}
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
