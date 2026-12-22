import { useState } from "react";
import { AMBER, Tip, useWidth } from "./kit";

// Expiry timeline: one dot per item, stacked upward in its month column along a time axis from today to the end of
// the window. Filled amber = has the highlighted property (e.g. Indian ANDA holders), hollow grey = not; highlighted
// dots sit at the bottom of each stack. Year counts run along the top. Click a column to pick that month.
export interface SwarmItem { key: string; date: string; hot: boolean; label: string; sub?: string; detail?: string }

export function MonthSwarm({ items, years, hotLabel, coldLabel, onPick, picked }: {
  items: SwarmItem[]; years: number; hotLabel: string; coldLabel: string; onPick?: (month: string | null) => void; picked?: string | null;
}) {
  const [box, w] = useWidth<HTMLDivElement>(900, 300);
  const [hover, setHover] = useState<{ it: SwarmItem; x: number; y: number } | null>(null);
  if (!items.length) return <div ref={box} className="empty">Nothing in this window.</div>;
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth(), 1);
  const months = years * 12 + 1;
  const L = 8, R = 8, T = 30, B = 26;
  const col = (w - L - R) / months;
  const mi = (d: string) => (Number(d.slice(0, 4)) - start.getFullYear()) * 12 + Number(d.slice(5, 7)) - 1 - start.getMonth();
  const byMonth = new Map<number, SwarmItem[]>();
  for (const it of items) {
    const m = mi(it.date);
    if (m < 0 || m >= months) continue;
    (byMonth.get(m) ?? byMonth.set(m, []).get(m)!).push(it);
  }
  for (const list of byMonth.values()) list.sort((a, b) => Number(b.hot) - Number(a.hot) || a.label.localeCompare(b.label));
  const tallest = Math.max(...[...byMonth.values()].map((l) => l.length), 1);
  const d = Math.max(4, Math.min(12, col - 2, 150 / tallest));
  const H = T + tallest * (d + 2) + B + 8;
  const base = H - B;
  const yearStarts = Array.from({ length: years + 2 }, (_, i) => start.getFullYear() + i)
    .map((y) => ({ y, m: (y - start.getFullYear()) * 12 - start.getMonth() })).filter((o) => o.m >= 0 && o.m < months);
  const yearCount = (y: number) => items.filter((it) => it.date.startsWith(String(y))).length;
  const yearHot = (y: number) => items.filter((it) => it.hot && it.date.startsWith(String(y))).length;
  const key = (m: number) => {
    const dt = new Date(start.getFullYear(), start.getMonth() + m, 1);
    return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}`;
  };
  const pickedM = picked ? mi(picked) : null;

  return (
    <div ref={box} className="chart" style={{ position: "relative" }}>
      <svg width={w} height={H} role="img" aria-label="expiry timeline" onMouseLeave={() => setHover(null)}>
        <defs>
          <radialGradient id="sw-hot" cx="35%" cy="35%" r="70%"><stop offset="0" stopColor="#ffd27a" /><stop offset="1" stopColor={AMBER} /></radialGradient>
        </defs>
        {yearStarts.map(({ y, m }, i) => {
          const x = L + m * col;
          const next = yearStarts[i + 1]?.m ?? months;
          return <g key={y}>
            <line x1={x} x2={x} y1={T - 12} y2={base} stroke="var(--line)" strokeDasharray={m === 0 ? undefined : "2 4"} />
            {(next - m) * col > 34 && <text x={x + 5} y={T - 16} className="tc-endval">{y}</text>}
            {(next - m) * col > 70 && (
              <text x={x + 40} y={T - 16} className="ax">{yearCount(y)} <tspan fill={AMBER}>· {yearHot(y)}{(next - m) * col > 230 ? " with Indian holders" : ""}</tspan></text>
            )}
          </g>;
        })}
        <line x1={L} x2={w - R} y1={base} y2={base} stroke="var(--line-2)" />
        <text x={L + 2} y={base + 16} className="ax tc-partial">today</text>
        {[...byMonth.entries()].map(([m, list]) => {
          const cx = L + (m + 0.5) * col;
          const on = pickedM === m;
          return <g key={m} style={{ cursor: onPick ? "pointer" : "default" }} onClick={() => onPick?.(on ? null : key(m))}>
            <rect x={cx - col / 2} y={T - 4} width={col} height={base - T + 4} fill={on ? "#ffffff0d" : "transparent"} rx={3} />
            {list.map((it, k) => {
              const cy = base - 4 - d / 2 - k * (d + 2);
              const hv = hover?.it.key === it.key;
              return <circle key={it.key} cx={cx} cy={cy} r={d / 2 + (hv ? 1.5 : 0)} className="ch-fade" style={{ animationDelay: `${Math.min(m * 8, 600)}ms` }}
                fill={it.hot ? "url(#sw-hot)" : "var(--panel)"} stroke={it.hot ? "none" : "#6b7884"} strokeWidth={1.2}
                fillOpacity={pickedM != null && !on ? 0.3 : 1} strokeOpacity={pickedM != null && !on ? 0.3 : 1}
                onMouseEnter={() => setHover({ it, x: cx, y: cy })} />;
            })}
          </g>;
        })}
        {years <= 3 && Array.from({ length: months }, (_, m) => m).filter((m) => m > 0 && m % 3 === 0).map((m) => (
          <text key={m} x={L + (m + 0.5) * col} y={base + 16} textAnchor="middle" className="ax">{key(m)}</text>
        ))}
      </svg>
      <div className="rank-key">
        <svg width={10} height={10}><circle cx={5} cy={5} r={4} fill={AMBER} /></svg> {hotLabel}
        <svg width={10} height={10} style={{ marginLeft: 12 }}><circle cx={5} cy={5} r={4} fill="none" stroke="#6b7884" strokeWidth={1.2} /></svg> {coldLabel}
        <span style={{ marginLeft: 12 }}>· year: products <span style={{ color: AMBER }}>· with Indian holders</span></span>
        {onPick && <span style={{ marginLeft: 12 }}>· click a month to list it</span>}
      </div>
      {hover && (
        <Tip x={hover.x} y={hover.y - 8} width={w} up>
          <b>{hover.it.label}</b>
          <div><span className="lab mut">last patent</span><span className="val">{hover.it.date.slice(0, 10)}</span></div>
          {hover.it.sub && <div><span className="lab">{hover.it.sub}</span></div>}
          {hover.it.detail && <div className="ev">{hover.it.detail}</div>}
        </Tip>
      )}
    </div>
  );
}
