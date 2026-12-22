import { ReactNode, useState } from "react";
import { Link } from "react-router-dom";
import { AMBER, DOWN, INFO, Tip, isPartial, useSvgId, useWidth } from "./kit";

// Ranking marks: horizontal lollipops (one value, optional highlight), bullets (a part inside its total) and lollipop
// columns over time (click to pick a period). Labels are HTML so long names ellipsize and links stay real links.

export interface LolliItem { key: string; label: string; value: number; to?: string; text?: ReactNode; hot?: boolean; tip?: ReactNode }

export function Lollipop({ items, hotLabel, color = AMBER }: { items: LolliItem[]; hotLabel?: string; color?: string }) {
  if (!items.length) return <div className="empty">No data.</div>;
  const max = Math.max(...items.map((i) => i.value), 1);
  return (
    <div className="rank">
      {items.map((it, i) => {
        const p = (it.value / max) * 100;
        const c = it.hot ? DOWN : color;
        return (
          <div className="rank-row" key={it.key} title={typeof it.tip === "string" ? it.tip : undefined}>
            <span className="rank-n">{i + 1}</span>
            <span className="rank-label">{it.to ? <Link to={it.to}>{it.label}</Link> : it.label}</span>
            <span className="lolli">
              <span className="lolli-stem ch-growx" style={{ width: `${p}%`, background: `linear-gradient(90deg, transparent, ${c})`, animationDelay: `${i * 30}ms` }} />
              <span className="lolli-dot" style={{ left: `${p}%`, background: c, boxShadow: `0 0 8px ${c}88` }} />
            </span>
            <span className="rank-val">{it.text ?? it.value.toLocaleString("en-IN")}</span>
          </div>
        );
      })}
      {hotLabel && items.some((i) => i.hot) && <div className="rank-key"><span className="lolli-dot inline" style={{ background: DOWN }} /> {hotLabel}</div>}
    </div>
  );
}

export interface BulletItem { key: string; label: string; total: number; part: number; to?: string }

/** Each row: the dim track is the total, the bright inner bar is the part; the label shows both and the part's share. */
export function Bullets({ items, partLabel, totalLabel, color = AMBER }: { items: BulletItem[]; partLabel: string; totalLabel: string; color?: string }) {
  if (!items.length) return <div className="empty">No data.</div>;
  const max = Math.max(...items.map((i) => i.total), 1);
  return (
    <div className="rank">
      <div className="rank-key top">
        <span className="bkey" style={{ background: "#2a333e" }} /> {totalLabel}
        <span className="bkey" style={{ background: color, marginLeft: 10 }} /> {partLabel}
      </div>
      {items.map((it, i) => {
        const tp = (it.total / max) * 100, pp = (it.part / max) * 100;
        const share = it.total ? Math.round((it.part / it.total) * 100) : 0;
        return (
          <div className="rank-row" key={it.key} title={`${it.label}: ${it.part} of ${it.total} ${partLabel} (${share}%)`}>
            <span className="rank-n">{i + 1}</span>
            <span className="rank-label">{it.to ? <Link to={it.to}>{it.label}</Link> : it.label}</span>
            <span className="bullet">
              <span className="bullet-total ch-growx" style={{ width: `${tp}%`, animationDelay: `${i * 30}ms` }} />
              <span className="bullet-part ch-growx" style={{ width: `${pp}%`, background: `linear-gradient(90deg, ${color}66, ${color})`, animationDelay: `${120 + i * 30}ms` }} />
            </span>
            <span className="rank-val"><b>{it.total}</b> <span className="faint">·</span> <span style={{ color }}>{share}%</span></span>
          </div>
        );
      })}
    </div>
  );
}

export interface ColItem { key: string; label: string; value: number }

/** Lollipop columns over periods. `rollup` marks the period containing today as unfinished (hollow head, dashed stem). */
export function LolliColumns({ items, rollup = "year", onPick, unit = "", height = 150, color = INFO }: {
  items: ColItem[]; rollup?: string; onPick?: (key: string) => void; unit?: string; height?: number; color?: string;
}) {
  const [box, w] = useWidth<HTMLDivElement>(360, 200);
  const id = useSvgId("lc");
  const [hover, setHover] = useState<number | null>(null);
  if (!items.length) return <div ref={box} className="empty">No data.</div>;
  const max = Math.max(...items.map((i) => i.value), 1);
  const T = 18, B = 18, H = height, L = 4, R = 4;
  const slot = (w - L - R) / items.length;
  const Y = (v: number) => H - B - (v / max) * (H - T - B);
  const labelEvery = Math.max(1, Math.ceil(items.length / Math.floor((w - L - R) / 30)));
  const maxI = items.reduce((a, it, i) => (it.value > items[a].value ? i : a), 0);
  return (
    <div ref={box} className="chart" style={{ position: "relative" }}>
      <svg width={w} height={H} onMouseLeave={() => setHover(null)} role="img" aria-label="values by period">
        <defs>
          <linearGradient id={`${id}-s`} gradientUnits="userSpaceOnUse" x1="0" x2="0" y1={H - B} y2={T}><stop offset="0" stopColor={color} stopOpacity={0.05} /><stop offset="1" stopColor={color} stopOpacity={0.9} /></linearGradient>
        </defs>
        <line x1={L} x2={w - R} y1={H - B} y2={H - B} stroke="var(--line)" />
        {items.map((it, i) => {
          const x = L + slot * (i + 0.5), part = isPartial(it.key, rollup), on = hover === i;
          const showVal = on || slot >= 24 || i === maxI || i === items.length - 1;
          return <g key={it.key} style={{ cursor: onPick ? "pointer" : "default" }} onMouseEnter={() => setHover(i)} onClick={() => onPick?.(it.key)}>
            <rect x={x - slot / 2} y={T - 6} width={slot} height={H - T - B + 6} fill="transparent" />
            {on && <rect x={x - slot / 2 + 1} y={T - 6} width={slot - 2} height={H - T - B + 6} rx={3} fill="#ffffff08" />}
            <line x1={x} x2={x} y1={H - B} y2={Y(it.value)} stroke={`url(#${id}-s)`} strokeWidth={Math.min(3, Math.max(1.5, slot * 0.18))}
              strokeDasharray={part ? "3 2" : undefined} className="ch-fade" />
            <circle cx={x} cy={Y(it.value)} r={Math.min(5, Math.max(3, slot * 0.22))} fill={part ? "var(--panel)" : color} stroke={color} strokeWidth={1.5}
              style={{ filter: `drop-shadow(0 0 4px ${color}aa)` }} className="ch-fade" />
            {showVal && <text x={x} y={Y(it.value) - 8} textAnchor="middle" className={on ? "tc-endval" : "ax"}>{it.value}{part ? "*" : ""}</text>}
            {i % labelEvery === 0 && <text x={x} y={H - 4} textAnchor="middle" className="ax">{it.label}</text>}
          </g>;
        })}
      </svg>
      {hover != null && (
        <Tip x={L + slot * (hover + 0.5)} y={4} width={w}>
          <b>{items[hover].key}{isPartial(items[hover].key, rollup) ? " · to date" : ""}</b>
          <div><span className="lab">{unit || "count"}</span><span className="val">{items[hover].value.toLocaleString("en-IN")}</span></div>
          {onPick && <div className="ev">click to list them</div>}
        </Tip>
      )}
    </div>
  );
}
