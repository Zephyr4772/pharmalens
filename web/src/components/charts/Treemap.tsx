import { useState } from "react";
import { Link } from "react-router-dom";
import { hierarchy, treemap, treemapSquarify } from "d3-hierarchy";
import { AMBER, Tip, coolRamp, useSvgId, useWidth } from "./kit";

// Squarified treemap for part-to-whole. Area is the value; tiles are one amber hue unless a second, ordered measure is
// given (`shade` 0..1, drawn on the cool ramp with a scale key). A residual tile ("other", "rest") is neutral grey.
// Labels sit inside a tile only when they fit. Tiles with `to` are links.
export interface TreeItem { key: string; label: string; value: number; to?: string; shade?: number; note?: string; rest?: boolean }

export function Treemap({ items, height = 240, fmt = (v) => v.toLocaleString("en-IN"), total, shadeLabel, shadeRange }: {
  items: TreeItem[]; height?: number; fmt?: (v: number) => string; total?: number;
  shadeLabel?: string; shadeRange?: [string, string];
}) {
  const [box, w] = useWidth<HTMLDivElement>(400, 200);
  const id = useSvgId("tm");
  const [hover, setHover] = useState<{ it: TreeItem; x: number; y: number; up: boolean } | null>(null);
  const data = items.filter((i) => i.value > 0);
  if (!data.length) return <div ref={box} className="empty">No data.</div>;
  const sum = total ?? data.reduce((a, i) => a + i.value, 0);
  const keyH = shadeLabel ? 18 : 0;
  const H = height;
  const root = treemap<{ children?: TreeItem[] } & Partial<TreeItem>>().tile(treemapSquarify.ratio(1.3)).size([w, H - keyH]).paddingInner(2).round(true)(
    hierarchy<{ children?: TreeItem[] } & Partial<TreeItem>>({ children: data }).sum((d) => d.value ?? 0).sort((a, b) => (b.value ?? 0) - (a.value ?? 0)),
  );
  const leaves = root.leaves();
  return (
    <div ref={box} className="chart" style={{ position: "relative" }}>
      <svg width={w} height={H} role="img" aria-label="treemap" onMouseLeave={() => setHover(null)}>
        <defs>
          <linearGradient id={`${id}-a`} x1="0" x2="0.35" y1="0" y2="1">
            <stop offset="0" stopColor={AMBER} stopOpacity={0.95} /><stop offset="1" stopColor="#8a6206" stopOpacity={0.9} />
          </linearGradient>
          <linearGradient id={`${id}-g`} x1="0" x2="0.35" y1="0" y2="1">
            <stop offset="0" stopColor="#2a333e" /><stop offset="1" stopColor="#1a2029" />
          </linearGradient>
          <linearGradient id={`${id}-shine`} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="#fff" stopOpacity={0.10} /><stop offset="0.5" stopColor="#fff" stopOpacity={0} />
          </linearGradient>
          {shadeLabel && <linearGradient id={`${id}-key`} x1="0" x2="1"><stop offset="0" stopColor={coolRamp(0)} /><stop offset="1" stopColor={coolRamp(1)} /></linearGradient>}
        </defs>
        {leaves.map((l, i) => {
          const it = l.data as TreeItem;
          const tw = l.x1 - l.x0, th = l.y1 - l.y0;
          const fill = it.rest ? `url(#${id}-g)` : it.shade != null ? coolRamp(it.shade) : `url(#${id}-a)`;
          const dark = !it.rest && (it.shade == null || it.shade > 0.55);
          const ink = dark ? "#16110a" : "var(--text)";
          const pct = `${((it.value / sum) * 100).toFixed(it.value / sum < 0.1 ? 1 : 0)}%`;
          const fitName = tw > 46 && th > 26, fitVal = tw > 34 && th > 15;
          const on = hover?.it.key === it.key;
          const up = l.y0 + th / 2 > (H - keyH) / 2;
          const tile = <g key={it.key} className="ch-fade" style={{ animationDelay: `${i * 25}ms`, cursor: it.to ? "pointer" : "default" }}
            onMouseEnter={() => setHover({ it, x: l.x0 + tw / 2, y: up ? l.y0 + 4 : l.y0 + Math.min(th, 40), up })}>
            <rect x={l.x0} y={l.y0} width={tw} height={th} rx={4} fill={fill} opacity={hover && !on ? 0.55 : 1}
              stroke={on ? "var(--text)" : "none"} strokeWidth={1.2} style={{ transition: "opacity .15s" }} />
            <rect x={l.x0} y={l.y0} width={tw} height={th} rx={4} fill={`url(#${id}-shine)`} pointerEvents="none" />
            <clipPath id={`${id}-c${i}`}><rect x={l.x0 + 4} y={l.y0} width={Math.max(0, tw - 8)} height={th} /></clipPath>
            <g clipPath={`url(#${id}-c${i})`} pointerEvents="none">
              {fitName && <text x={l.x0 + 6} y={l.y0 + 14} className="tm-name" fill={ink}>{fitText(it.label, tw - 10, 6.8)}</text>}
              {fitVal && <text x={l.x0 + 6} y={l.y0 + (fitName ? 27 : 12)} className="tm-val" fill={ink} opacity={0.8}>{pct}</text>}
            </g>
          </g>;
          return it.to ? <Link key={it.key} to={it.to} aria-label={it.label}>{tile}</Link> : tile;
        })}
        {shadeLabel && <g transform={`translate(0,${H - 6})`}>
          <text x={0} y={0} className="ax">{shadeRange?.[0] ?? "low"}</text>
          <rect x={Math.max(44, (shadeRange?.[0]?.length ?? 3) * 6 + 6)} y={-7} width={80} height={7} rx={3.5} fill={`url(#${id}-key)`} />
          <text x={Math.max(44, (shadeRange?.[0]?.length ?? 3) * 6 + 6) + 86} y={0} className="ax">{shadeRange?.[1] ?? "high"} · colour: {shadeLabel}</text>
        </g>}
      </svg>
      {hover && (
        <Tip x={hover.x} y={hover.y} width={w} up={hover.up}>
          <b>{hover.it.label}</b>
          <div><span className="lab">value</span><span className="val">{fmt(hover.it.value)}</span></div>
          {total == null && <div><span className="lab">share</span><span className="val">{((hover.it.value / sum) * 100).toFixed(1)}%</span></div>}
          {hover.it.note && <div><span className="lab mut">{hover.it.note}</span></div>}
          {hover.it.to && <div className="ev">click to open</div>}
        </Tip>
      )}
    </div>
  );
}

// A 100% strip: how much of the whole the listed items cover versus everything else.
export function ShareStrip({ part, label, restLabel = "rest of market" }: { part: number; label: string; restLabel?: string }) {
  const p = Math.max(0, Math.min(1, part));
  return (
    <div className="share-strip" title={`${label}: ${(p * 100).toFixed(1)}%`}>
      <div className="ss-bar"><span className="ch-growx" style={{ width: `${p * 100}%` }} /></div>
      <div className="ss-lab"><span className="amb">{label} {(p * 100).toFixed(1)}%</span><span className="faint">{restLabel} {((1 - p) * 100).toFixed(1)}%</span></div>
    </div>
  );
}

function fitText(s: string, px: number, charW: number) {
  const n = Math.floor(px / charW);
  return s.length <= n ? s : n <= 3 ? "" : s.slice(0, n - 1) + "…";
}
