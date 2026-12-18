/* Bakery imagery: licensed product photos (see public/photos/CREDITS.md), the "SB" monogram and one
   small hand-drawn holly-and-pine sprig used as the only Christmas decoration. */
import type { SVGProps } from "react";
import { productPhoto } from "../lib/photos";

/** Square product photo for tables, lists and the order slip. */
export function ProductThumb({ sku, category, name, size = "md" }: { sku?: string; category?: string; name?: string; size?: "sm" | "md" | "lg" | "fill" }) {
  if (size === "fill") return <img src={productPhoto(sku, category)} alt={name ?? ""} loading="lazy" className="size-full object-cover transition-transform duration-500 group-hover:scale-105" />;
  const box = size === "sm" ? "size-9" : size === "lg" ? "size-16" : "size-12";
  return <img src={productPhoto(sku, category)} alt={name ?? ""} loading="lazy" className={`${box} shrink-0 rounded-md object-cover ring-1 ring-zinc-200 dark:ring-zinc-700`} />;
}

/** The bakery's monogram: used for the brand and as the Order Desk's avatar. */
export function Monogram({ className = "size-9 text-sm" }: { className?: string }) {
  return <span className={`grid shrink-0 place-items-center rounded-full bg-brand-700 font-display font-semibold tracking-wide text-vanilla ring-2 ring-paper ${className}`}>SB</span>;
}

/** Small holly-and-pine sprig: the one Christmas decoration. */
export function Sprig(p: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 64 32" aria-hidden {...p}>
      <g stroke="#36533a" strokeWidth="1.6" strokeLinecap="round">
        {[8, 14, 20, 26].map((x) => <path key={x} d={`M${x} 18 l-4 -7 M${x} 18 l3 -7 M${x} 18 l-4 6 M${x} 18 l3 6`} />)}
        <path d="M4 18 H30" stroke="#633c21" strokeWidth="1.4" />
      </g>
      <path d="M38 17 c-4 -6 -11 -7 -15 -5 3 1 3 4 2 6 3 0 5 1 6 4 2 -3 4 -4 7 -5z" fill="#2f4a36" />
      <path d="M42 17 c4 -6 11 -7 15 -5 -3 1 -3 4 -2 6 -3 0 -5 1 -6 4 -2 -3 -4 -4 -7 -5z" fill="#456645" />
      <circle cx="38.5" cy="17.5" r="3" fill="#9e2b3a" /><circle cx="43" cy="16.5" r="3" fill="#a63a48" /><circle cx="41" cy="21" r="2.8" fill="#7e2230" />
    </svg>
  );
}
