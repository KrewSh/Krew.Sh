import { CheckCircle2, CircleDashed, Moon } from "lucide-react";
import { useResource } from "../lib/hooks";
import { toggleTheme } from "../App";
import { Button, Card, CardHeader, PageHeader, Spinner } from "../components/ui";

export default function Settings() {
  const s = useResource<any>("/settings");
  if (!s.data) return <Spinner />;
  const d = s.data;
  const Row = ({ k, v, ok }: { k: string; v: string; ok?: boolean }) => (
    <div className="flex items-center justify-between px-5 py-3 text-sm"><span className="text-zinc-500">{k}</span><span className="flex items-center gap-1.5 font-medium">{ok !== undefined && (ok ? <CheckCircle2 className="size-4 text-emerald-500" /> : <CircleDashed className="size-4 text-zinc-400" />)}{v}</span></div>
  );
  return (
    <>
      <PageHeader eyebrow="Workspace" title="Settings" description="Provider status and workspace preferences. Secrets are configured as server environment variables and are never sent to the browser." />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Model provider" />
          <div className="divide-y divide-zinc-100 dark:divide-zinc-800">
            <Row k="Active provider" v={d.active_provider} />
            <Row k="Selection (LLM_PROVIDER)" v={d.llm_provider} />
            <Row k={`Anthropic · ${d.anthropic_model}`} v={d.anthropic_configured ? "API key configured" : "not configured"} ok={d.anthropic_configured} />
            <Row k={`Gemini · ${d.gemini_model}`} v={d.gemini_configured ? "API key configured" : "not configured"} ok={d.gemini_configured} />
          </div>
          <p className="px-5 pb-4 text-xs text-zinc-500">Without a key, Fovea runs a clearly labelled deterministic test provider that drives the same controller. It is not an LLM, and its results are reported as such.</p>
        </Card>
        <Card>
          <CardHeader title="Execution" />
          <div className="divide-y divide-zinc-100 dark:divide-zinc-800">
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
