import { useState } from "react";
import { DOWN, Tip, isPartial, ramp, useWidth } from "./kit";

// Year × month heatmap: each row a year, each cell a month shaded on the amber magnitude ramp, a total per year at the
// right. A second, rare count (e.g. spurious batches) shows as a red dot in the cell's corner rather than a fill. The
// month that contains today is outlined as unfinished. Click a cell to pick that month.
export interface CalCell { month: string; value: number; extra?: number }

const MON = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"];
const MONTH_NAME = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function CalendarHeat({ cells, valueLabel = "value", extraLabel = "extra", onPick, picked }: {
  cells: CalCell[]; valueLabel?: string; extraLabel?: string; onPick?: (month: string) => void; picked?: string;
}) {
  const [box, w] = useWidth<HTMLDivElement>(700, 300);
  const [hover, setHover] = useState<{ c: CalCell; x: number; y: number; up: boolean } | null>(null);
  if (!cells.length) return <div ref={box} className="empty">No data.</div>;
  const byMonth = new Map(cells.map((c) => [c.month, c]));
  const years = [...new Set(cells.map((c) => Number(c.month.slice(0, 4))))].sort();
  const max = Math.max(...cells.map((c) => c.value), 1);
  const totals = years.map((y) => cells.filter((c) => c.month.startsWith(String(y))).reduce((a, c) => a + c.value, 0));
  const extras = years.map((y) => cells.filter((c) => c.month.startsWith(String(y))).reduce((a, c) => a + (c.extra ?? 0), 0));
  const maxT = Math.max(...totals, 1);
  const narrow = w < 480;
  const L = narrow ? 32 : 40, RT = narrow ? 40 : Math.min(150, Math.max(96, w * 0.17)), T = 18, gap = narrow ? 2 : 3;
  const cw = Math.max(10, (w - L - RT - 12 * gap) / 12);
  const ch = Math.max(18, Math.min(30, cw * 0.62));
  const H = T + years.length * (ch + gap) + 26;
  const showNum = cw >= 30;
  const first = cells[0].month, lastM = cells[cells.length - 1].month;
  const firstYear = years[0];

  return (
    <div ref={box} className="chart" style={{ position: "relative" }}>
      <svg width={w} height={H} role="img" aria-label={`${valueLabel} by month`} onMouseLeave={() => setHover(null)}>
        {MON.map((m, i) => <text key={i} x={L + i * (cw + gap) + cw / 2} y={11} textAnchor="middle" className="ax">{m}</text>)}
        {years.map((y, yi) => {
          const yy = T + yi * (ch + gap);
          const tw = Math.max(0, ((RT - 50) * totals[yi]) / maxT);
          return <g key={y} className="ch-fade" style={{ animationDelay: `${yi * 60}ms` }}>
            <text x={L - 8} y={yy + ch / 2 + 3.5} textAnchor="end" className="ax">{y}</text>
            {MON.map((_, mi) => {
              const key = `${y}-${String(mi + 1).padStart(2, "0")}`;
              const c = byMonth.get(key);
              const x = L + mi * (cw + gap);
              if (!c) {
                const outside = key < first || key > lastM || (y === firstYear && key < first);
                return <rect key={key} x={x} y={yy} width={cw} height={ch} rx={3} fill="none" stroke="var(--line)" strokeDasharray={outside ? "2 3" : undefined} />;
              }
              const part = isPartial(key, "month");
              const t = c.value / max;
              const on = picked === key || hover?.c.month === key;
              return <g key={key} style={{ cursor: onPick ? "pointer" : "default" }}
                onMouseEnter={() => setHover({ c, x: x + cw / 2, y: yi >= years.length / 2 ? yy - 6 : yy + ch + 6, up: yi >= years.length / 2 })} onClick={() => onPick?.(key)}>
                <rect x={x} y={yy} width={cw} height={ch} rx={3} fill={ramp(t)} opacity={part ? 0.55 : 1}
                  stroke={on ? "var(--text)" : part ? "var(--amber)" : "none"} strokeDasharray={part && !on ? "3 2" : undefined} strokeWidth={on ? 1.4 : 1} />
                {showNum && <text x={x + cw / 2} y={yy + ch / 2 + 3.5} textAnchor="middle" className="cal-num" fill={t > 0.55 ? "#1a1205" : "var(--dim)"}>{c.value}</text>}
                {(c.extra ?? 0) > 0 && <circle cx={x + cw - 4} cy={yy + 4} r={2.6} fill={DOWN} stroke="var(--panel)" strokeWidth={1} />}
              </g>;
            })}
            {!narrow && <rect x={w - RT + 6} y={yy + ch / 2 - 3} width={Math.max(1, tw)} height={6} rx={3} fill="url(#cal-tot)" className="ch-growx" />}
            <text x={w - 2} y={yy + ch / 2 + 3.5} textAnchor="end" className="cal-tot">{totals[yi].toLocaleString("en-IN")}</text>
            {extras[yi] > 0 && !narrow && <circle cx={w - RT + 1} cy={yy + ch / 2} r={2.4} fill={DOWN} />}
          </g>;
        })}
        <defs>
          <linearGradient id="cal-tot" x1="0" x2="1"><stop offset="0" stopColor="#5c4410" /><stop offset="1" stopColor="#ffb000" /></linearGradient>
          <linearGradient id="cal-key" x1="0" x2="1">{[0, 0.2, 0.35, 0.6, 1].map((s) => <stop key={s} offset={s} stopColor={ramp(s)} />)}</linearGradient>
        </defs>
        <g transform={`translate(${L},${H - 12})`}>
          <text x={0} y={3} className="ax">0</text>
          <rect x={12} y={-4} width={90} height={7} rx={3.5} fill="url(#cal-key)" />
          <text x={108} y={3} className="ax">{max.toLocaleString("en-IN")}{narrow ? "" : ` ${valueLabel} / month`}</text>
          {!narrow && <>
            <circle cx={250} cy={0} r={2.8} fill={DOWN} />
            <text x={258} y={3} className="ax">{extraLabel}</text>
            {cells.some((c) => isPartial(c.month, "month")) && <>
              <rect x={340} y={-5} width={14} height={9} rx={2} fill="none" stroke="var(--amber)" strokeDasharray="3 2" />
              <text x={360} y={3} className="ax">month to date</text>
            </>}
          </>}
        </g>
        <text x={w - 2} y={11} textAnchor="end" className="ax">{narrow ? "total" : "year total"}</text>
      </svg>
      {hover && (
        <Tip x={hover.x} y={hover.y} width={w} up={hover.up}>
          <b>{MONTH_NAME[Number(hover.c.month.slice(5)) - 1]} {hover.c.month.slice(0, 4)}{isPartial(hover.c.month, "month") ? " · to date" : ""}</b>
          <div><span className="lab">{valueLabel}</span><span className="val">{hover.c.value.toLocaleString("en-IN")}</span></div>
          {(hover.c.extra ?? 0) > 0 && <div><span className="sw" style={{ background: DOWN }} /><span className="lab">{extraLabel}</span><span className="val">{hover.c.extra}</span></div>}
          {onPick && <div className="ev">click to list these batches</div>}
        </Tip>
      )}
    </div>
  );
}
