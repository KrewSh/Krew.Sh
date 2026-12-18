import { Check, Loader2, X } from "lucide-react";
import { ACTORS, ACTOR_ORDER, type Actor } from "./actors";
import { cn } from "./ui";

export type StepState = "idle" | "active" | "done" | "blocked";

/** Small coloured tag naming the actor responsible for a step. */
export function ActorTag({ actor, className }: { actor: Actor; className?: string }) {
  const a = ACTORS[actor];
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider ring-1 ring-inset", a.bg, a.text, a.ring, className)}>
      <a.icon className="size-3" aria-hidden />{a.label}
    </span>
  );
}

/**
 * The principle as a live, vertical pipeline: each actor shows whether it has not started, is working,
 * has finished, or stopped the request. `notes` replace the default description with what actually happened.
 */
export function Pipeline({ states, notes = {}, compact }: { states: Record<Actor, StepState>; notes?: Partial<Record<Actor, string>>; compact?: boolean }) {
  return (
    <ol className="relative">
      {ACTOR_ORDER.map((key, i) => {
        const a = ACTORS[key];
        const st = states[key];
        const last = i === ACTOR_ORDER.length - 1;
        return (
          <li key={key} className={cn("relative flex gap-3.5", !last && (compact ? "pb-4" : "pb-5"))} data-actor={key} data-state={st}>
            {!last && <span aria-hidden className={cn("absolute left-[15px] top-8 bottom-0 w-px", st === "done" ? a.dot : "bg-crumb dark:bg-zinc-700")} />}
            <span className={cn("relative z-10 grid size-8 shrink-0 place-items-center rounded-full ring-1 ring-inset transition-colors",
              st === "idle" ? "bg-ivory text-zinc-400 ring-crumb dark:bg-zinc-900 dark:ring-zinc-700" : st === "blocked" ? "bg-red-50 text-red-600 ring-red-200 dark:bg-red-950/50" : cn(a.bg, a.text, a.ring),
              st === "active" && "pulse-ring")}>
              {st === "done" ? <Check className="size-4" strokeWidth={2.5} /> : st === "blocked" ? <X className="size-4" strokeWidth={2.5} /> : st === "active" ? <Loader2 className="size-4 animate-spin" /> : <a.icon className="size-4" />}
            </span>
            <div className="min-w-0 pt-1">
              <div className="flex items-baseline gap-1.5 text-sm">
                <span className={cn("font-semibold", st === "idle" ? "text-zinc-500" : st === "blocked" ? "text-red-700 dark:text-red-300" : "text-zinc-900 dark:text-zinc-50")}>{a.label}</span>
                <span className="text-zinc-500">{a.verb}</span>
              </div>
              {!compact && <p className="mt-0.5 text-xs leading-relaxed text-zinc-500">{notes[key] ?? a.detail}</p>}
              {compact && notes[key] && <p className="mt-0.5 text-xs leading-relaxed text-zinc-500">{notes[key]}</p>}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
