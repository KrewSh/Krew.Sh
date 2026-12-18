import { useState } from "react";
import { api, token } from "../lib/api";
import { Button, Card, ErrorNote, Input } from "../components/ui";
import { Monogram } from "../components/art";
import { FoveaMark } from "../components/brand";
import { ACTORS, ACTOR_ORDER } from "../components/actors";
import { cn } from "../components/ui";
import { PHOTOS } from "../lib/photos";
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
    <div className="grid min-h-dvh lg:grid-cols-[1.15fr_1fr]">
      <section className="relative hidden overflow-hidden lg:block">
        <img src={PHOTOS.loaves} alt="Artisan sourdough loaves cooling on a rack" className="absolute inset-0 size-full object-cover" />
        <div className="absolute inset-0 bg-gradient-to-t from-zinc-950/80 via-zinc-950/25 to-transparent" />
        <div className="absolute inset-x-0 bottom-0 p-12 text-vanilla">
          <div className="label-caps text-crust-200">Sunrise Bakery · Christmas season</div>
          <h1 className="mt-3 max-w-lg font-display text-5xl font-medium leading-[1.1]">Every order checked, every loaf accounted for.</h1>
          <ol className="mt-8 grid max-w-lg grid-cols-2 gap-3">
            {ACTOR_ORDER.map((k, i) => {
              const a = ACTORS[k];
              return (
                <li key={k} className="flex items-center gap-3 rounded-xl border border-white/15 bg-white/10 px-3.5 py-3 backdrop-blur-md">
                  <span className="grid size-8 shrink-0 place-items-center rounded-full bg-white/90 text-zinc-900"><a.icon className="size-4" style={{ color: `var(--color-${k})` }} /></span>
                  <span className="text-sm leading-tight"><span className="block text-[10px] uppercase tracking-wider text-zinc-300">Step {i + 1}</span><span className="font-semibold">{a.label}</span> {a.verb}</span>
                </li>
              );
            })}
          </ol>
        </div>
      </section>
      <section className="grid place-items-center px-4 py-10">
        <div className="w-full max-w-sm">
          <div className="mb-8">
            <div className="flex items-center gap-2"><FoveaMark className="size-6" /><span className="font-display text-xl font-semibold tracking-tight">Fovea</span><span className="text-zinc-400">/</span><Monogram className="size-7 text-[10px]" /><span className="text-sm font-medium">Sunrise Bakery</span></div>
            <h2 className="mt-8 font-display text-4xl font-medium tracking-tight">Good to see you</h2>
            <p className="mt-1 text-sm text-zinc-500">Sign in to the bakery's workspace.</p>
            <div className="ribbon mt-5 w-24" />
          </div>
          <Card className="p-6">
            <form onSubmit={submit} className="space-y-4">
              <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300">Email<Input className="mt-1.5" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" /></label>
              <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300">Password<Input className="mt-1.5" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" /></label>
              <ErrorNote error={error} />
              <Button className="w-full" loading={busy}>Sign in</Button>
            </form>
            <div className="mt-5 border-t border-zinc-200 pt-4 dark:border-zinc-800">
              <p className="label-caps mb-2 text-[10px] text-zinc-500">Local demo accounts · password <code className="whitespace-nowrap font-mono normal-case tracking-normal">fovea-demo-123</code></p>
              <div className="space-y-1.5">
                {DEMO.map(([e, d]) => (
                  <button key={e} type="button" onClick={() => setEmail(e)} aria-pressed={email === e} className={cn("flex w-full items-center gap-3 rounded-lg border px-3 py-2 text-left text-xs transition-colors", email === e ? "border-brand-300 bg-brand-50 dark:border-brand-700 dark:bg-brand-900/30" : "border-crumb hover:bg-beige/60 dark:border-zinc-800 dark:hover:bg-zinc-800")}>
                    <span className={cn("grid size-7 shrink-0 place-items-center rounded-full font-display text-sm font-semibold", email === e ? "bg-brand-700 text-vanilla" : "bg-beige text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300")}>{e[0].toUpperCase()}</span>
                    <span className="min-w-0"><span className="block font-medium text-zinc-900 dark:text-zinc-100">{e}</span><span className="text-zinc-500">{d}</span></span>
                  </button>
                ))}
              </div>
            </div>
          </Card>
        </div>
      </section>
    </div>
  );
}
