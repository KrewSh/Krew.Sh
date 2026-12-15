import { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { api, token } from "../lib/api";
import { Button, Card, ErrorNote, Input } from "../components/ui";
import type { User } from "../App";

const DEMO = [["alice@example.com", "Customer · has preferences"], ["bob@example.com", "Customer · nut allergy"], ["staff@example.com", "Staff · manages the bakery"]];

export default function Login({ onLogin }: { onLogin: (u: User) => void }) {
  const [email, setEmail] = useState("alice@example.com");
  const [password, setPassword] = useState("fovea-demo-123");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const r = await api<{ token: string; user: User }>("/auth/login", { method: "POST", json: { email, password } });
      token.set(r.token);
      onLogin(r.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="grid min-h-dvh place-items-center bg-[radial-gradient(ellipse_at_top,rgba(20,184,166,.12),transparent_60%)] px-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 text-center">
          <img src="/favicon.svg" className="mx-auto size-10" alt="" />
          <h1 className="mt-3 text-xl font-semibold tracking-tight">Sign in to Fovea</h1>
          <p className="mt-1 text-sm text-zinc-500">The model proposes. The controller authorises. The service executes. The verifier confirms.</p>
        </div>
        <Card className="p-5">
          <form onSubmit={submit} className="space-y-3">
            <label className="block text-xs font-medium">Email<Input className="mt-1" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" /></label>
            <label className="block text-xs font-medium">Password<Input className="mt-1" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" /></label>
            <ErrorNote error={error} />
            <Button className="w-full" loading={busy}>Sign in</Button>
          </form>
          <div className="mt-4 border-t border-zinc-100 pt-3 dark:border-zinc-800">
            <p className="mb-2 flex items-center gap-1.5 text-xs text-zinc-500"><ShieldCheck className="size-3.5" />Local demo accounts (password <code>fovea-demo-123</code>)</p>
            {DEMO.map(([e, d]) => (
              <button key={e} type="button" onClick={() => setEmail(e)} className="flex w-full justify-between rounded-md px-2 py-1.5 text-left text-xs hover:bg-zinc-50 dark:hover:bg-zinc-800">
                <span className="font-medium">{e}</span><span className="text-zinc-500">{d}</span>
              </button>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
