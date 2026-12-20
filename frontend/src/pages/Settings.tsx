import { CheckCircle2, CircleDashed, FlaskConical, Moon, Sparkles } from "lucide-react";
import { useResource } from "../lib/hooks";
import { toggleTheme } from "../App";
import { Button, Card, CardHeader, PageHeader, Spinner, cn } from "../components/ui";

const Row = ({ k, v, ok }: { k: string; v: string; ok?: boolean }) => (
  <div className="flex items-center justify-between px-5 py-3 text-sm"><span className="text-zinc-500">{k}</span><span className="flex items-center gap-1.5 font-medium">{ok !== undefined && (ok ? <CheckCircle2 className="size-4 text-brand-600" /> : <CircleDashed className="size-4 text-zinc-400" />)}{v}</span></div>
);

export default function Settings() {
  const s = useResource<any>("/settings");
  if (!s.data) return <Spinner />;
  const d = s.data;
  const testMode = String(d.active_provider).startsWith("Deterministic");
  return (
    <>
      <PageHeader eyebrow="Workspace" title="Settings" description="Provider status and workspace preferences. Secrets are configured as server environment variables and are never sent to the browser." />
      <div className={cn("mb-6 flex flex-wrap items-center gap-4 rounded-xl border px-5 py-4", testMode ? "border-amber-300 bg-amber-50 dark:border-amber-800 dark:bg-amber-950/30" : "border-brand-200 bg-brand-50 dark:border-brand-800 dark:bg-brand-900/30")}>
        <span className={cn("grid size-10 place-items-center rounded-full", testMode ? "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-200" : "bg-brand-100 text-brand-800 dark:bg-brand-800 dark:text-brand-100")}>{testMode ? <FlaskConical className="size-5" /> : <Sparkles className="size-5" />}</span>
        <div className="min-w-0 flex-1">
          <div className="text-xs text-zinc-600 dark:text-zinc-400">Replies at the Order Desk come from</div>
          <div className="font-display text-xl font-medium">{d.active_provider}</div>
        </div>
        <span className="text-xs text-zinc-600 dark:text-zinc-400">{testMode ? "Rule-based test mode: not an LLM. Add a model key on the server to use one." : "A language model proposes; the controller still authorises every step."}</span>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Model provider" />
          <div className="divide-y divide-crumb/70 dark:divide-zinc-800">
            <Row k="Active provider" v={d.active_provider} />
            <Row k="Selection (LLM_PROVIDER)" v={d.llm_provider} />
            <Row k={`Anthropic · ${d.anthropic_model}`} v={d.anthropic_configured ? "API key configured" : "not configured"} ok={d.anthropic_configured} />
            <Row k={`Gemini · ${d.gemini_model}`} v={d.gemini_configured ? "API key configured" : "not configured"} ok={d.gemini_configured} />
          </div>
          <p className="px-5 pb-4 text-xs text-zinc-500">Without a key, Krew.sh runs a clearly labelled deterministic test provider that drives the same controller. It is not an LLM, and its results are reported as such.</p>
        </Card>
        <Card>
          <CardHeader title="Execution" />
          <div className="divide-y divide-crumb/70 dark:divide-zinc-800">
            <Row k="Confirmation expiry" v={`${Math.round(d.confirmation_ttl_seconds / 60)} minutes`} />
            <Row k="Signed in as" v={`${d.user.name} (${d.user.role})`} />
          </div>
          <p className="px-5 pb-4 text-xs text-zinc-500">Per-agent limits and tools are edited on the Agents page and saved as new configuration versions.</p>
        </Card>
        <Card>
          <CardHeader title="Appearance" />
          <div className="p-5"><Button variant="secondary" onClick={toggleTheme}><Moon className="size-4" />Toggle light / dark</Button></div>
        </Card>
      </div>
    </>
  );
}
