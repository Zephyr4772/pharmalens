import { useEffect, useMemo, useRef, useState } from "react";

// Multi-series chart over time (SVG, no library): line or bars, a hover readout, and optional event markers in a lane
// under the axis. Series points are [ISO date, value | null].
export interface Series { key: string; label: string; points: [string, number | null][] }
export interface Marker { d: string; severity?: string; title: string; kind?: string }

export const PALETTE = ["#ffb000", "#4db8ff", "#2fd575", "#ff6b9a", "#b48cff", "#ff8a3d", "#7fe0d0", "#d6d63a"];
const SEV: Record<string, string> = { high: "#ff4d4d", medium: "#ffd166", low: "#8a97a5" };

function niceMax(v: number) {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v)), n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

export function fmtNum(v: number | null | undefined, unit = "") {
  if (v == null || Number.isNaN(v)) return "—";
  const a = Math.abs(v);
  if (Number.isInteger(v) && a < 1e5) return v.toLocaleString("en-US") + (unit === "%" ? "%" : "");
  const s = a >= 1e7 ? (v / 1e7).toFixed(1) + " cr" : a >= 1e5 ? (v / 1e5).toFixed(1) + " L" : a >= 1000 ? Math.round(v).toLocaleString("en-US")
    : a >= 100 ? v.toFixed(0) : a >= 10 ? v.toFixed(1) : v.toFixed(2);
  return unit === "%" ? `${s}%` : s;
}

export function TimeChart({ series, kind = "line", unit = "", height = 300, markers = [], rollup = "month" }: {
  series: Series[]; kind?: "line" | "bar"; unit?: string; height?: number; markers?: Marker[]; rollup?: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(800);
  const [hover, setHover] = useState<number | null>(null);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(320, e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const dates = useMemo(() => [...new Set(series.flatMap((s) => s.points.map((p) => p[0])))].sort(), [series]);
  const idx = useMemo(() => new Map(dates.map((d, i) => [d, i])), [dates]);
  const vals = series.flatMap((s) => s.points.map((p) => p[1]).filter((v): v is number => v != null));
  const lo = Math.min(0, ...vals), hi = niceMax(Math.max(0, ...vals));
  const lane = markers.length ? 22 : 0;
  const L = 56, R = 12, T = 10, B = 24 + lane, H = height;
  const pw = w - L - R, ph = H - T - B;
  const n = Math.max(1, dates.length);
  const X = (i: number) => L + (n === 1 ? pw / 2 : (i / (n - 1)) * pw);
  const Y = (v: number) => T + ph - ((v - lo) / (hi - lo || 1)) * ph;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => lo + f * (hi - lo));
  const labelEvery = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(pw / 70))));
  const fmtDate = (d: string) => (rollup === "year" ? d.slice(0, 4) : rollup === "day" || rollup === "week" ? d.slice(2, 10) : d.slice(0, 7));
  const barW = Math.max(1, Math.min(24, (pw / n) / Math.max(1, series.length) - 1));
  const t0 = dates.length ? Date.parse(dates[0]) : 0, t1 = dates.length ? Date.parse(dates[dates.length - 1]) : 1;
  const XT = (d: string) => L + ((Date.parse(d) - t0) / ((t1 - t0) || 1)) * pw;

  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
    const x = ((e.clientX - r.left) / r.width) * w;
    setHover(Math.max(0, Math.min(n - 1, Math.round(((x - L) / (pw || 1)) * (n - 1)))));
  };

  if (!dates.length) return <div ref={box} className="empty" style={{ height }}>No data for this selection.</div>;
  return (
    <div ref={box} className="timechart" style={{ position: "relative" }}>
      <svg width={w} height={H} onMouseMove={onMove} onMouseLeave={() => setHover(null)} role="img" aria-label="chart over time">
        {ticks.map((t, i) => (
          <g key={i}>
            <line x1={L} x2={w - R} y1={Y(t)} y2={Y(t)} stroke="var(--line)" />
            <text x={L - 6} y={Y(t) + 4} textAnchor="end" fill="var(--faint)" fontSize="10">{fmtNum(t, unit)}</text>
          </g>
        ))}
        {dates.map((d, i) => i % labelEvery === 0 && (
          <text key={d} x={X(i)} y={T + ph + 15} textAnchor="middle" fill="var(--faint)" fontSize="10">{fmtDate(d)}</text>
        ))}
        {series.map((s, si) => {
          const color = PALETTE[si % PALETTE.length];
          if (kind === "bar") {
            return <g key={s.key}>{s.points.map(([d, v]) => v != null && (
              <rect key={d} x={X(idx.get(d)!) - (barW * series.length) / 2 + si * barW} y={Math.min(Y(v), Y(0))} width={barW}
                height={Math.abs(Y(0) - Y(v))} fill={color} opacity={0.85} />
            ))}</g>;
          }
          const path = s.points.filter((p) => p[1] != null).map(([d, v], j) => `${j ? "L" : "M"}${X(idx.get(d)!).toFixed(1)},${Y(v as number).toFixed(1)}`).join("");
          return <g key={s.key}>
            <path d={path} fill="none" stroke={color} strokeWidth={1.8} />
            {s.points.length < 40 && s.points.map(([d, v]) => v != null && <circle key={d} cx={X(idx.get(d)!)} cy={Y(v)} r={2.5} fill={color} />)}
          </g>;
        })}
        {lane > 0 && <g>
          <line x1={L} x2={w - R} y1={H - lane / 2} y2={H - lane / 2} stroke="var(--line)" />
          {markers.filter((m) => m.d >= dates[0] && m.d <= dates[dates.length - 1] + "~").map((m, i) => (
            <rect key={i} x={XT(m.d) - 1.5} y={H - lane + 4} width={3} height={lane - 8} fill={SEV[m.severity ?? "low"] ?? SEV.low} opacity={0.9}>
              <title>{`${m.d.slice(0, 10)} · ${m.title}`}</title>
            </rect>
          ))}
        </g>}
        {hover != null && <line x1={X(hover)} x2={X(hover)} y1={T} y2={T + ph} stroke="var(--dim)" strokeDasharray="3 3" />}
      </svg>
      {hover != null && (
        <div className="tc-tip" style={{ left: Math.min(X(hover) + 10, w - 220) }}>
          <b>{fmtDate(dates[hover])}</b>
          {series.map((s, si) => {
            const p = s.points.find((x) => x[0] === dates[hover]);
            return <div key={s.key}><span style={{ color: PALETTE[si % PALETTE.length] }}>■</span> {s.label}: {fmtNum(p?.[1], unit)} {unit !== "%" ? unit : ""}</div>;
          })}
        </div>
      )}
    </div>
  );
}

export function Legend({ series }: { series: Series[] }) {
  return <div className="tc-legend">{series.map((s, i) => <span key={s.key}><span style={{ color: PALETTE[i % PALETTE.length] }}>■</span> {s.label}</span>)}</div>;
}
