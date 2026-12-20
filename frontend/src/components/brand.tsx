import type { SVGProps } from "react";

/** Krew.sh's mark: four dots in the actor colours, in the order of the principle (propose, authorise, execute, verify). */
export function KrewMark(p: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 20 20" aria-hidden {...p}>
      <circle cx="5.5" cy="5.5" r="4" fill="var(--color-model)" />
      <circle cx="14.5" cy="5.5" r="4" fill="var(--color-controller)" />
      <circle cx="5.5" cy="14.5" r="4" fill="var(--color-service)" />
      <circle cx="14.5" cy="14.5" r="4" fill="var(--color-verifier)" />
    </svg>
  );
}
