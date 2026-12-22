import { ReactNode, useState } from "react";
import { scaleLinear, scaleLog } from "d3-scale";
import { area as d3area, curveMonotoneX, line as d3line } from "d3-shape";
import { AMBER, DOWN, INFO, Tip, UP, spread, useSvgId, useWidth } from "./kit";

// Company-page charts: quarterly revenue over margins (two panels on one time axis, never two y-scales), the share
// price as a gradient area with its 52-week range, the adverse-reaction dot plot, and the in-cell share dumbbell.

type R = Record<string, any>;
const pctS = (v: number | null | undefined, d = 1) => (v == null ? "—" : `${v.toFixed(d)}%`);

export function FinPanels({ rows, cr }: { rows: R[]; cr: (v: number | null | undefined) => string }) {
  const [box, w] = useWidth<HTMLDivElement>(760, 320);
  const id = useSvgId("fin");
  const [hover, setHover] = useState<number | null>(null);
  if (!rows.length) return <div ref={box} />;
  const L = 52, R = 92, T1 = 26, H1 = 150, gap = 26, H2 = 96, B = 20;
  const top2 = T1 + H1 + gap, H = top2 + H2 + B;
  const pw = w - L - R, slot = pw / rows.length, bw = Math.min(40, slot * 0.58);
  const cx = (i: number) => L + slot * (i + 0.5);
  const yr = scaleLinear().domain([0, Math.max(...rows.map((r) => r.revenue ?? 0), 1)]).nice(3).range([T1 + H1, T1]);
  const ms = rows.flatMap((r) => [r.margin, r.ebitda_margin]).filter((x) => x != null) as number[];
  const ym = scaleLinear().domain([Math.min(0, ...ms), Math.max(10, ...ms)]).nice(3).range([top2 + H2, top2]);
  const series: [string, string, string][] = [["ebitda_margin", "EBITDA", INFO], ["margin", "Net", UP]];
  const lineOf = (k: string) => d3line<R>().defined((r) => r[k] != null).x((_, i) => cx(i)).y((r) => ym(r[k])).curve(curveMonotoneX)(rows) ?? "";
  const lastOf = (k: string) => { for (let i = rows.length - 1; i >= 0; i--) if (rows[i][k] != null) return i; return -1; };
  const ends = series.map(([k]) => { const i = lastOf(k); return i < 0 ? top2 : ym(rows[i][k]); });
  const endY = spread(ends, 13, top2, top2 + H2);
  const labelEvery = Math.max(1, Math.ceil(rows.length / Math.floor(pw / 46)));
  const hr = hover != null ? rows[hover] : null;
  return (
    <div ref={box} className="chart" style={{ position: "relative" }}>
      <svg width={w} height={H} onMouseLeave={() => setHover(null)} role="img" aria-label="quarterly revenue and margins">
        <defs>
          <linearGradient id={`${id}-c`} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor={AMBER} /><stop offset="1" stopColor={AMBER} stopOpacity={0.35} /></linearGradient>
        </defs>
        <text x={L} y={11} className="fin-h">Revenue <tspan className="ax">₹ cr · chip: growth vs same quarter last year</tspan></text>
        {yr.ticks(3).map((t) => <g key={t}>
          <line x1={L} x2={w - R} y1={yr(t)} y2={yr(t)} stroke="var(--line)" strokeDasharray={t ? "2 4" : undefined} />
          <text x={L - 6} y={yr(t) + 3} textAnchor="end" className="ax">{cr(t)}</text>
        </g>)}
        <g className="tc-cols">
          {rows.map((r, i) => {
            const v = r.revenue ?? 0, top = yr(v), h = Math.max(1, T1 + H1 - top), rr = Math.min(3, bw / 2);
            return <path key={r.period_end} d={`M${cx(i) - bw / 2},${top + h}V${top + rr}Q${cx(i) - bw / 2},${top} ${cx(i) - bw / 2 + rr},${top}H${cx(i) + bw / 2 - rr}Q${cx(i) + bw / 2},${top} ${cx(i) + bw / 2},${top + rr}V${top + h}Z`}
              fill={`url(#${id}-c)`} opacity={hover == null || hover === i ? 1 : 0.45} />;
          })}
        </g>
        {rows.map((r, i) => r.revenue_yoy != null && slot >= 30 && (
          <g key={"y" + r.period_end}>
            <rect x={cx(i) - 18} y={yr(r.revenue ?? 0) - 17} width={36} height={13} rx={6.5} fill={r.revenue_yoy >= 0 ? "#2fd57522" : "#ff4d4d22"} />
            <text x={cx(i)} y={yr(r.revenue ?? 0) - 7.5} textAnchor="middle" className="fin-chip" fill={r.revenue_yoy >= 0 ? UP : DOWN}>
              {r.revenue_yoy >= 0 ? "+" : ""}{r.revenue_yoy.toFixed(0)}%
            </text>
          </g>
        ))}

        <text x={L} y={top2 - 9} className="fin-h">Margins <tspan className="ax">% of revenue</tspan></text>
        {ym.ticks(3).map((t) => <g key={t}>
          <line x1={L} x2={w - R} y1={ym(t)} y2={ym(t)} stroke="var(--line)" strokeDasharray={t ? "2 4" : undefined} />
          <text x={L - 6} y={ym(t) + 3} textAnchor="end" className="ax">{t}%</text>
        </g>)}
        {series.map(([k, name, c], si) => {
          const li = lastOf(k);
          return <g key={k}>
            <path d={lineOf(k)} fill="none" stroke={c} strokeWidth={1.8} className="tc-line" pathLength={1} />
            {rows.map((r, i) => r[k] != null && <circle key={i} cx={cx(i)} cy={ym(r[k])} r={hover === i ? 3.6 : 2.2} fill={c} stroke="var(--panel)" strokeWidth={hover === i ? 1.5 : 0} />)}
            {li >= 0 && <>
              <path d={`M${cx(li) + 5},${ym(rows[li][k])} L${w - R + 6},${endY[si]}`} stroke={c} strokeOpacity={0.35} fill="none" />
              <text x={w - R + 10} y={endY[si] + 3.5} className="tc-endlab">{name} <tspan className="tc-endval">{pctS(rows[li][k], 0)}</tspan></text>
            </>}
          </g>;
        })}
        {rows.map((r, i) => i % labelEvery === 0 && <text key={"x" + i} x={cx(i)} y={H - 5} textAnchor="middle" className="ax">{String(r.label).replace(" FY", "·")}</text>)}
        {rows.map((_, i) => <rect key={"h" + i} x={cx(i) - slot / 2} y={T1} width={slot} height={H - T1 - B} fill="transparent" onMouseEnter={() => setHover(i)} />)}
        {hover != null && <line x1={cx(hover)} x2={cx(hover)} y1={top2} y2={top2 + H2} stroke="var(--dim)" strokeOpacity={0.5} strokeDasharray="3 3" pointerEvents="none" />}
      </svg>
      {hr && (
        <Tip x={cx(hover!)} y={T1} width={w}>
          <b>{hr.label}</b>
          <div><span className="sw" style={{ background: AMBER }} /><span className="lab">revenue</span><span className="val">₹{cr(hr.revenue)} cr</span></div>
          <div><span className="lab mut">growth vs last year</span><span className="val">{hr.revenue_yoy == null ? "—" : `${hr.revenue_yoy >= 0 ? "+" : ""}${hr.revenue_yoy.toFixed(1)}%`}</span></div>
          <div><span className="sw" style={{ background: INFO }} /><span className="lab">EBITDA margin</span><span className="val">{pctS(hr.ebitda_margin)}</span></div>
          <div><span className="sw" style={{ background: UP }} /><span className="lab">net margin</span><span className="val">{pctS(hr.margin)}</span></div>
          {hr.net_profit != null && <div><span className="lab mut">net profit</span><span className="val">₹{cr(hr.net_profit)} cr</span></div>}
        </Tip>
      )}
    </div>
  );
}

/** Price as a gradient area, coloured by direction over the range, with the trailing 52-week high/low and the last price. */
export function PriceArea({ data, x, y, h = 200, fmt, range52 }: {
  data: R[]; x: string; y: string; h?: number; fmt: (v: number) => string; range52?: [number, number];
}) {
  const [box, w] = useWidth<HTMLDivElement>(800, 280);
  const id = useSvgId("px");
  const [hover, setHover] = useState<number | null>(null);
  const pts = data.filter((d) => d[y] != null && !Number.isNaN(Number(d[y])));
  if (pts.length < 2) return <div ref={box} className="empty">no history yet</div>;
  const vals = pts.map((d) => Number(d[y]));
  const L = 8, T = 14, B = 20;
  const c = vals[vals.length - 1] >= vals[0] ? UP : DOWN;
  // trailing 52 weeks, measured from the last date in view
  const lastD = String(pts[pts.length - 1][x]).slice(0, 10);
  const cut = new Date(Date.parse(lastD) - 365 * 864e5).toISOString().slice(0, 10);
  const yr = pts.filter((d) => String(d[x]).slice(0, 10) >= cut).map((d) => Number(d[y]));
  // prefer the range from full daily closes (the caller may have thinned long ranges); else what is in view
  const [lo52, hi52] = range52 ?? [Math.min(...yr), Math.max(...yr)];
  const R = Math.max(...[`52w hi ${fmt(hi52)}`, `52w lo ${fmt(lo52)}`].map((t) => t.length)) * 5.9 + 20;
  const ys = scaleLinear().domain([Math.min(...vals, lo52), Math.max(...vals, hi52)]).nice(4).range([h - B, T]);
  const X = (i: number) => L + (i / (pts.length - 1)) * (w - L - R);
  const ln = d3line<R>().x((_, i) => X(i)).y((d) => ys(Number(d[y])))(pts) ?? "";
  const ar = d3area<R>().x((_, i) => X(i)).y0(h - B).y1((d) => ys(Number(d[y])))(pts) ?? "";
  const last = vals[vals.length - 1];
  const tags = spread([ys(hi52), ys(last), ys(lo52)], 15, T, h - B);
  const hv = hover != null ? pts[hover] : null;
  return (
    <div ref={box} className="chart" style={{ position: "relative" }}>
      <svg width={w} height={h} role="img" aria-label="share price"
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          setHover(Math.max(0, Math.min(pts.length - 1, Math.round((((e.clientX - r.left) / r.width) * w - L) / (w - L - R) * (pts.length - 1)))));
        }}>
        <defs>
          <linearGradient id={`${id}-f`} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor={c} stopOpacity={0.28} /><stop offset="1" stopColor={c} stopOpacity={0} /></linearGradient>
          <filter id={`${id}-g`} x="-5%" y="-20%" width="110%" height="140%"><feGaussianBlur stdDeviation="2" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
        </defs>
        {ys.ticks(4).map((t) => <line key={t} x1={L} x2={w - R} y1={ys(t)} y2={ys(t)} stroke="var(--line)" strokeDasharray="2 4" />)}
        <rect x={L} y={ys(hi52)} width={w - L - R} height={Math.max(1, ys(lo52) - ys(hi52))} fill="#ffffff" opacity={0.025} />
        <line x1={L} x2={w - R} y1={ys(hi52)} y2={ys(hi52)} stroke={UP} strokeOpacity={0.45} strokeDasharray="4 3" />
        <line x1={L} x2={w - R} y1={ys(lo52)} y2={ys(lo52)} stroke={DOWN} strokeOpacity={0.45} strokeDasharray="4 3" />
        <path d={ar} fill={`url(#${id}-f)`} className="tc-area" />
        <path d={ln} fill="none" stroke={c} strokeWidth={1.6} filter={`url(#${id}-g)`} className="tc-line" pathLength={1} />
        <circle cx={X(pts.length - 1)} cy={ys(last)} r={3.5} fill={c} stroke="var(--panel)" strokeWidth={1.5} />
        <PriceTag x={w - R + 4} y={tags[0]} text={`52w hi ${fmt(hi52)}`} color={UP} faint />
        <PriceTag x={w - R + 4} y={tags[1]} text={fmt(last)} color={c} />
        <PriceTag x={w - R + 4} y={tags[2]} text={`52w lo ${fmt(lo52)}`} color={DOWN} faint />
        <text x={L} y={h - 4} className="ax">{String(pts[0][x]).slice(0, 10)}</text>
        <text x={w - R} y={h - 4} textAnchor="end" className="ax">{lastD}</text>
        {hv && <>
          <line x1={X(hover!)} x2={X(hover!)} y1={T} y2={h - B} stroke="var(--dim)" strokeOpacity={0.6} strokeDasharray="3 3" />
          <circle cx={X(hover!)} cy={ys(Number(hv[y]))} r={4} fill={AMBER} stroke="var(--panel)" strokeWidth={2} />
        </>}
      </svg>
      {hv && (
        <Tip x={X(hover!)} y={T} width={w}>
          <b>{String(hv[x]).slice(0, 10)}</b>
          <div><span className="lab">close</span><span className="val">{fmt(Number(hv[y]))}</span></div>
          <div><span className="lab mut">vs start of range</span><span className="val" style={{ color: Number(hv[y]) >= vals[0] ? UP : DOWN }}>
            {((Number(hv[y]) / vals[0] - 1) * 100).toFixed(1)}%</span></div>
          <div><span className="lab mut">vs 52w high (close)</span><span className="val">{((Number(hv[y]) / hi52 - 1) * 100).toFixed(1)}%</span></div>
        </Tip>
      )}
    </div>
  );
}

function PriceTag({ x, y, text, color, faint = false }: { x: number; y: number; text: string; color: string; faint?: boolean }) {
  return <g>
    <rect x={x} y={y - 7.5} width={text.length * 5.9 + 10} height={15} rx={3} fill={faint ? "var(--panel-head)" : color} stroke={faint ? color : "none"} strokeOpacity={0.4} />
    <text x={x + 5} y={y + 3.5} className="px-tag" fill={faint ? "var(--dim)" : "#0b0f13"}>{text}</text>
  </g>;
}

/** Adverse reactions: report count as a lollipop and the disproportionality (PRR, log scale) as a dot, with the
 * signal threshold (PRR ≥ 2 with ≥ 3 reports) drawn as a line, so frequent-but-ordinary and rare-but-specific separate. */
export function FaersDots({ rows, threshold = 2, label }: { rows: R[]; threshold?: number; label?: (r: R) => ReactNode }) {
  const [box, w] = useWidth<HTMLDivElement>(420, 260);
  const cmax = Math.max(...rows.map((r) => r.count), 1);
  const prrs = rows.map((r) => r.prr).filter((p) => p != null && p > 0) as number[];
  const pmax = Math.max(threshold * 2, ...prrs);
  const prrW = Math.max(90, Math.min(170, w * 0.32));
  const px = scaleLog().domain([0.25, pmax]).range([6, prrW - 8]).clamp(true);
  const ticks = [0.5, 1, 2, 5, 10, 20, 50, 100].filter((t) => t <= pmax * 1.01);
  return (
    <div ref={box} className="faers">
      <div className="faers-head">
        <span />
        <span className="ax-h">reports</span>
        <span className="ax-h" style={{ width: prrW }}>
          <svg width={prrW} height={14}>
            {ticks.map((t) => <text key={t} x={px(t)} y={10} textAnchor="middle" className="ax">{t}</text>)}
          </svg>
        </span>
      </div>
      {rows.map((r) => (
        <div className={`faers-row ${r.signal ? "sig" : ""}`} key={r.term}
          title={r.prr != null ? `${r.term}: ${r.count} reports · PRR ${r.prr}: reported ${r.prr}× as often as across all FAERS${r.signal ? " (signal)" : ""}` : `${r.term}: ${r.count} reports`}>
          <span className="rank-label">{label ? label(r) : r.term}</span>
          <span className="lolli">
            <span className="lolli-stem" style={{ width: `${(r.count / cmax) * 100}%`, background: "linear-gradient(90deg, transparent, #8a97a5)" }} />
            <span className="lolli-dot" style={{ left: `${(r.count / cmax) * 100}%`, background: "#8a97a5", width: 8, height: 8, marginLeft: -4, top: 1 }} />
            <span className="faers-n">{r.count.toLocaleString("en-IN")}</span>
          </span>
          <svg width={prrW} height={16} className="faers-prr">
            <line x1={6} x2={prrW - 8} y1={8} y2={8} stroke="var(--line)" />
            <line x1={px(threshold)} x2={px(threshold)} y1={0} y2={16} stroke={DOWN} strokeOpacity={0.5} strokeDasharray="2 2" />
            <line x1={px(1)} x2={px(1)} y1={3} y2={13} stroke="var(--faint)" strokeOpacity={0.6} />
            {r.prr != null && <circle cx={px(r.prr)} cy={8} r={r.signal ? 4.5 : 3.5} fill={r.signal ? DOWN : "var(--dim)"} stroke="var(--panel)" strokeWidth={1.5}
              style={r.signal ? { filter: `drop-shadow(0 0 4px ${DOWN})` } : undefined} />}
          </svg>
        </div>
      ))}
      <div className="rank-key block">
        dot: PRR on a log scale, how much more often than across all FAERS; <span style={{ color: DOWN }}>┆ {threshold}×</span> is the signal line
      </div>
    </div>
  );
}

/** In-cell dumbbell: estimated value share against SKU (breadth) share. Value right of breadth = more estimated value
 * per SKU than the segment average (higher price and/or wider availability; the estimate is MRP × availability × breadth). */
export function ShareDumbbell({ value, breadth, max }: { value: number; breadth: number | null | undefined; max: number }) {
  const W = 110, X = (v: number) => 4 + (Math.min(v, max) / (max || 1)) * (W - 8);
  const b = breadth ?? null;
  const premium = b != null && value > b;
  return (
    <svg width={W} height={12} className="dumbbell" aria-hidden>
      <line x1={4} x2={W - 4} y1={6} y2={6} stroke="#1f2730" strokeWidth={2} strokeLinecap="round" />
      {b != null && <line x1={X(b)} x2={X(value)} y1={6} y2={6} stroke={premium ? AMBER : "#8a97a5"} strokeOpacity={0.55} strokeWidth={2} />}
      {b != null && <circle cx={X(b)} cy={6} r={3} fill="var(--panel)" stroke="#8a97a5" strokeWidth={1.4} />}
      <circle cx={X(value)} cy={6} r={3.6} fill={AMBER} />
    </svg>
  );
}
