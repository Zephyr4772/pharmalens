import { ReactNode, useEffect, useId, useRef, useState } from "react";
import { scaleLinear } from "d3-scale";

// Shared pieces for every chart: width tracking, the tooltip, the amber magnitude ramp, the up/down pair, SVG defs
// (glow, gradients, the hatch that marks an unfinished period) and the "is this bucket still filling?" test.

export const AMBER = "#ffb000";
export const AMBER_DIM = "#9a6f08";
export const UP = "#2fd575";
export const DOWN = "#ff4d4d";
export const INFO = "#4db8ff";
export const FAINT = "#57646f";

/** Sequential amber ramp for magnitude (0..1 → near-panel to full amber). */
export const ramp = scaleLinear<string>().domain([0, 0.35, 1]).range(["#1a1d1f", "#5c4410", AMBER]).clamp(true);
/** Sequential cool ramp, the second family (e.g. price level). */
export const coolRamp = scaleLinear<string>().domain([0, 1]).range(["#163a55", INFO]).clamp(true);

export function useWidth<T extends HTMLElement>(initial = 640, min = 220) {
  const ref = useRef<T>(null);
  const [w, setW] = useState(initial);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(min, Math.floor(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, [min]);
  return [ref, w] as const;
}

/** A stable id prefix for SVG defs (useId gives ":r1:", which is not valid inside url(#...)). */
export function useSvgId(prefix: string) {
  return prefix + useId().replace(/[^a-zA-Z0-9]/g, "");
}

const STEP: Record<string, (d: Date) => Date> = {
  day: (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1),
  week: (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + 7),
  month: (d) => new Date(d.getFullYear(), d.getMonth() + 1, 1),
  quarter: (d) => new Date(d.getFullYear(), d.getMonth() + 3, 1),
  year: (d) => new Date(d.getFullYear() + 1, 0, 1),
};

/** Parse "2026", "2026-11" or "2026-11-01" as a local date at the start of that bucket. */
export function bucketStart(s: string): Date {
  const [y, m = "1", d = "1"] = String(s).slice(0, 10).split("-");
  return new Date(Number(y), Number(m) - 1, Number(d));
}

/** Start of the bucket after the one starting at `s`. */
export function bucketEnd(s: string, rollup: string): Date {
  return (STEP[rollup] ?? STEP.month)(bucketStart(s));
}

/** True when the bucket starting at `s` (of size `rollup`) contains today: its total is still growing. */
export function isPartial(s: string, rollup: string, today: Date = new Date()): boolean {
  const step = STEP[rollup] ?? STEP.month;
  const a = bucketStart(s);
  return today >= a && today < step(a);
}

/** Tooltip box. `up`: sit above the anchor y instead of below it (use in the lower half of a chart so it stays inside). */
export function Tip({ x, y = 8, width, up = false, children }: { x: number; y?: number; width: number; up?: boolean; children: ReactNode }) {
  // right half: hang the box to the left of the anchor so it never runs past the chart's right edge
  const side = x > width / 2 ? { right: Math.max(4, width - x + 12) } : { left: Math.max(4, x + 12) };
  return <div className="ct-tip" style={{ ...side, top: y, transform: up ? "translateY(-100%)" : undefined }}>{children}</div>;
}

/** Glow filter, a vertical fade gradient per colour, and the unfinished-period hatch. */
export function Defs({ id, colors = [AMBER] }: { id: string; colors?: string[] }) {
  return (
    <defs>
      <filter id={`${id}-glow`} x="-20%" y="-20%" width="140%" height="140%">
        <feGaussianBlur stdDeviation="2.2" result="b" />
        <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
      </filter>
      {colors.map((c, i) => (
        <linearGradient key={c + i} id={`${id}-fade${i}`} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0%" stopColor={c} stopOpacity={0.34} />
          <stop offset="100%" stopColor={c} stopOpacity={0.02} />
        </linearGradient>
      ))}
      {colors.map((c, i) => (
        <linearGradient key={"col" + c + i} id={`${id}-col${i}`} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0%" stopColor={c} stopOpacity={0.95} />
          <stop offset="100%" stopColor={c} stopOpacity={0.45} />
        </linearGradient>
      ))}
      {colors.map((c, i) => (
        <pattern key={"h" + c + i} id={i ? `${id}-hatch${i}` : `${id}-hatch`} width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="5" height="5" fill={c} opacity="0.12" />
          <line x1="0" y1="0" x2="0" y2="5" stroke={c} strokeWidth="2" opacity="0.6" />
        </pattern>
      ))}
    </defs>
  );
}

/** Space labels at least `gap` apart vertically, keeping each as close as possible to its wish (sorted top to bottom). */
export function spread(ys: number[], gap: number, lo: number, hi: number): number[] {
  const order = ys.map((y, i) => [y, i] as const).sort((a, b) => a[0] - b[0]);
  const out = new Array<number>(ys.length);
  let prev = -Infinity;
  for (const [y, i] of order) {
    const v = Math.max(y, prev + gap, lo);
    out[i] = v;
    prev = v;
  }
  // pull back up if the last ones overflow the bottom
  let over = Math.max(0, prev - hi);
  for (let k = order.length - 1; k >= 0 && over > 0; k--) {
    const i = order[k][1];
    out[i] -= over;
    const above = k > 0 ? out[order[k - 1][1]] : -Infinity;
    over = Math.max(0, above + gap - out[i]);
  }
  return out;
}

export function ChartEmpty({ height = 160, children = "No data for this selection." }: { height?: number; children?: ReactNode }) {
  return <div className="empty" style={{ height, display: "grid", placeItems: "center" }}>{children}</div>;
}
