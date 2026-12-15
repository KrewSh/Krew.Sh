import { createContext, useContext, useEffect, useState } from "react";
import { Navigate, NavLink, Route, Routes, useNavigate } from "react-router-dom";
import { Activity, Bot, Brain, Cog, FlaskConical, LayoutDashboard, LogOut, Moon, Store, Sun } from "lucide-react";
import { api, token } from "./lib/api";
import { cn, Spinner } from "./components/ui";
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

const NAV = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/agents", label: "Agents", icon: Bot },
  { to: "/memory", label: "Memory", icon: Brain },
  { to: "/business", label: "Business", icon: Store },
  { to: "/runs", label: "Execution monitor", icon: Activity },
  { to: "/evaluation", label: "Evaluation", icon: FlaskConical },
  { to: "/settings", label: "Settings", icon: Cog },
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

  return (
    <UserCtx.Provider value={user}>
      <div className="flex min-h-dvh">
        <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col border-r border-zinc-200 bg-white px-3 py-4 md:flex dark:border-zinc-800 dark:bg-zinc-900">
          <div className="mb-6 flex items-center gap-2 px-2">
            <img src="/favicon.svg" className="size-7" alt="" />
            <div><div className="text-sm font-semibold">Fovea</div><div className="text-[11px] text-zinc-500">Sunrise Bakery</div></div>
          </div>
          <nav className="flex flex-col gap-0.5">
            {NAV.map(({ to, label, icon: Icon, end }) => (
              <NavLink key={to} to={to} end={end} className={({ isActive }) => cn("flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm text-zinc-600 transition-colors hover:bg-zinc-100 dark:text-zinc-400 dark:hover:bg-zinc-800",
                isActive && "bg-zinc-100 font-medium text-zinc-900 dark:bg-zinc-800 dark:text-zinc-100")}>
                <Icon className="size-4" />{label}
              </NavLink>
            ))}
          </nav>
          <div className="mt-auto space-y-2 border-t border-zinc-100 pt-3 dark:border-zinc-800">
            <div className="px-2 text-xs"><div className="font-medium">{user.name}</div><div className="text-zinc-500">{user.role}</div></div>
            <div className="flex gap-1">
              <button onClick={toggleTheme} className="grid size-8 place-items-center rounded-lg hover:bg-zinc-100 dark:hover:bg-zinc-800" aria-label="Toggle theme"><Sun className="hidden size-4 dark:block" /><Moon className="size-4 dark:hidden" /></button>
              <button onClick={() => { token.clear(); location.href = "/login"; }} className="flex items-center gap-2 rounded-lg px-2 text-xs text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"><LogOut className="size-4" />Sign out</button>
            </div>
          </div>
        </aside>
        <main className="min-w-0 flex-1 px-4 py-6 md:px-8">
          <div className="mb-4 flex gap-1 overflow-x-auto md:hidden">
            {NAV.map(({ to, label, end }) => <NavLink key={to} to={to} end={end} className={({ isActive }) => cn("shrink-0 rounded-lg px-3 py-1.5 text-xs", isActive ? "bg-zinc-900 text-white dark:bg-white dark:text-zinc-900" : "text-zinc-500")}>{label}</NavLink>)}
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
    </UserCtx.Provider>
  );
}
