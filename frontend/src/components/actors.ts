import { BadgeCheck, Lightbulb, ShieldCheck, Warehouse } from "lucide-react";
import type { LucideIcon } from "lucide-react";

// The four actors of the Krew.sh principle. Every view that attributes a step to one of them uses these
// colours and words, so "who did this?" reads the same on the Order Desk, the trace and the evaluation.
export type Actor = "model" | "controller" | "service" | "verifier";

export const ACTORS: Record<Actor, { label: string; verb: string; detail: string; icon: LucideIcon; text: string; bg: string; ring: string; dot: string }> = {
  model: { label: "Model", verb: "proposes", detail: "Suggests what to look up or order. It cannot act on its own.", icon: Lightbulb, text: "text-model", bg: "bg-model-soft dark:bg-model/20", ring: "ring-model/30", dot: "bg-model" },
  controller: { label: "Controller", verb: "authorises", detail: "Seven deny-by-default checks on every proposed step.", icon: ShieldCheck, text: "text-controller", bg: "bg-controller-soft dark:bg-controller/20", ring: "ring-controller/30", dot: "bg-controller" },
  service: { label: "Service", verb: "executes", detail: "Live stock, prices and slots; the order is written once, in one transaction.", icon: Warehouse, text: "text-service dark:text-brand-300", bg: "bg-service-soft dark:bg-service/25", ring: "ring-service/30", dot: "bg-service" },
  verifier: { label: "Verifier", verb: "confirms", detail: "Re-reads the saved order and checks it independently.", icon: BadgeCheck, text: "text-verifier", bg: "bg-verifier-soft dark:bg-verifier/20", ring: "ring-verifier/30", dot: "bg-verifier" },
};
export const ACTOR_ORDER: Actor[] = ["model", "controller", "service", "verifier"];

