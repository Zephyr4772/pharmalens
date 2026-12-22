import { useMemo, useState } from "react";
import { scaleLinear } from "d3-scale";
import { area as d3area, curveMonotoneX, line as d3line } from "d3-shape";
import { Defs, Tip, bucketEnd, bucketStart, isPartial, spread, useSvgId, useWidth } from "./charts/kit";

// Multi-series chart over time (SVG + d3 maths): gradient areas with a glowing line, or rounded columns. Series are
// named at their line ends instead of a legend, hovering dims all but the nearest series, events sit as pins under
// the axis, and the bucket that contains today is drawn as unfinished (hatched column / dashed last segment), so a
// half-counted year never reads as a collapse. Four or more line series switch to small multiples on one y-scale.
// Series points are [ISO date, value | null].
export interface Series { key: string; label: string; points: [string, number | null][] }
export interface Marker { d: string; severity?: string; title: string; kind?: string }

export const PALETTE = ["#ffb000", "#4db8ff", "#2fd575", "#ff6b9a", "#b48cff", "#ff8a3d", "#7fe0d0", "#d6d63a"];
const SEV: Record<string, string> = { critical: "#ff4d4d", high: "#ff4d4d", medium: "#ffd166", low: "#8a97a5" };

export function fmtNum(v: number | null | undefined, unit = "") {
  if (v == null || Number.isNaN(v)) return "—";
  const a = Math.abs(v);
  if (Number.isInteger(v) && a < 1e5) return v.toLocaleString("en-US") + (unit === "%" ? "%" : "");
  const s = a >= 1e7 ? (v / 1e7).toFixed(1) + " cr" : a >= 1e5 ? (v / 1e5).toFixed(1) + " L" : a >= 1000 ? Math.round(v).toLocaleString("en-US")
    : a >= 100 ? v.toFixed(0) : a >= 10 ? v.toFixed(1) : v.toFixed(2);
  return unit === "%" ? `${s}%` : s;
}

const short = (s: string, n = 16) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

// `accumulating`: the value is a total that grows through its period (counts, sums), so the bucket containing today
// is drawn as unfinished. Pass false for levels and ratios (market cap, P/E, prices), whose latest value is complete.
export function TimeChart({ series, kind = "line", unit = "", height = 300, markers = [], rollup = "month", accumulating = true }: {
  series: Series[]; kind?: "line" | "bar"; unit?: string; height?: number; markers?: Marker[]; rollup?: string; accumulating?: boolean;
}) {
  const [box, w] = useWidth<HTMLDivElement>(800, 320);
  const dates = useMemo(() => [...new Set(series.flatMap((s) => s.points.map((p) => p[0])))].sort(), [series]);
  if (!dates.length) return <div ref={box} className="empty" style={{ height }}>No data for this selection.</div>;
  // small multiples need room; a short or narrow tile (DASH) overlays the lines instead
  const multiples = kind === "line" && series.length >= 4 && height >= 260 && w >= 560;
  const endLabels = kind === "line" && series.length > 1 && w >= 560;
  return (
    <div ref={box} className="timechart">
      {multiples
        ? <Multiples series={series} dates={dates} unit={unit} rollup={rollup} w={w} height={height} markers={markers} accumulating={accumulating} />
        : <Plot series={series} dates={dates} kind={kind} unit={unit} rollup={rollup} w={w} height={height} markers={markers}
          accumulating={accumulating} endLabels={endLabels} />}
      {!multiples && !endLabels && series.length > 1 && <Legend series={series} force />}
    </div>
  );
}

function useScales(series: Series[], dates: string[], w: number, H: number, pad: { L: number; R: number; T: number; B: number }, band = false) {
  const vals = series.flatMap((s) => s.points.map((p) => p[1]).filter((v): v is number => v != null));
  const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals);
  const y = scaleLinear().domain([lo, hi || 1]).nice(4).range([H - pad.B, pad.T]);
  const n = Math.max(1, dates.length);
  const pw = w - pad.L - pad.R;
  // band: each date owns an equal slot (columns); otherwise dates sit on the edges (lines)
  const X = (i: number) => pad.L + (band ? (i + 0.5) * (pw / n) : n === 1 ? pw / 2 : (i / (n - 1)) * pw);
  return { y, X, n, pw };
}

// Which bucket an event date falls in, and how far through that bucket it is (0..1).
function makeBuckets(dates: string[], rollup: string) {
  const starts = dates.map((d) => bucketStart(d).getTime());
  const endT = bucketEnd(dates[dates.length - 1], rollup).getTime();
  const bucketOf = (d: string) => {
    const t = bucketStart(d).getTime();
    if (t < starts[0] || t >= endT) return -1;
    let i = starts.length - 1;
    while (i > 0 && starts[i] > t) i--;
    return i;
  };
  const frac = (d: string, i: number) => {
    const t = bucketStart(d).getTime(), a = starts[i], b = starts[i + 1] ?? endT;
    return (t - a) / ((b - a) || 1);
  };
  return { bucketOf, frac };
}

const fmtDateFor = (rollup: string) => (d: string) =>
  rollup === "year" ? d.slice(0, 4) : rollup === "day" || rollup === "week" ? d.slice(2, 10)
    : rollup === "quarter" ? `${d.slice(0, 4)}-Q${Math.floor((Number(d.slice(5, 7)) - 1) / 3) + 1}` : d.slice(0, 7);

function Plot({ series, dates, kind, unit, rollup, w, height, markers, accumulating, endLabels }: {
  series: Series[]; dates: string[]; kind: "line" | "bar"; unit: string; rollup: string; w: number; height: number; markers: Marker[];
  accumulating: boolean; endLabels: boolean;
}) {
  const id = useSvgId("tc");
  const [hover, setHover] = useState<number | null>(null);
  const [focus, setFocus] = useState<number | null>(null);
  const idx = useMemo(() => new Map(dates.map((d, i) => [d, i])), [dates]);
  const lane = markers.length ? 24 : 0;
  const labelled = endLabels;
  const labelW = labelled ? Math.min(150, Math.max(70, ...series.map((s) => short(s.label).length * 6.4 + 46))) : 0;
  const pad = { L: 50, R: 12 + labelW, T: 14, B: 24 + lane };
  const H = height;
  const { y, X, n, pw } = useScales(series, dates, w, H, pad, kind === "bar");
  const fmtDate = fmtDateFor(rollup);
  const ticks = y.ticks(4);
  const labelEvery = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(pw / 74))));
  const last = dates[dates.length - 1];
  const partialLast = accumulating && isPartial(last, rollup);
  const slot = pw / n;
  const base = y(Math.max(y.domain()[0], Math.min(0, y.domain()[1])));
  // events: find the bucket each falls in and place it proportionally inside that bucket's span
  const { bucketOf, frac } = makeBuckets(dates, rollup);
  const XT = (d: string) => {
    const i = bucketOf(d), f = frac(d, i);
    if (kind === "bar") return X(i) - slot / 2 + f * slot;
    return i < n - 1 ? X(i) + f * (X(i + 1) - X(i)) : X(i);
  };
  const inRange = markers.filter((m) => bucketOf(m.d) >= 0);

  // columns: groups per date; one series → peak + latest labels and a faint 3-bucket rolling mean
  const barW = Math.max(2, Math.min(34, (slot * 0.62) / Math.max(1, series.length)));
  const single = series.length === 1 ? series[0] : null;
  const singleVals = single ? single.points.filter((p) => p[1] != null) as [string, number][] : [];
  const peak = singleVals.reduce<[string, number] | null>((a, p) => (!a || p[1] > a[1] ? p : a), null);

  const lineGen = (s: Series) => d3line<[string, number | null]>()
    .defined((p) => p[1] != null).x((p) => X(idx.get(p[0])!)).y((p) => y(p[1] as number)).curve(curveMonotoneX)(s.points) ?? "";
  const areaGen = (s: Series) => d3area<[string, number | null]>()
    .defined((p) => p[1] != null).x((p) => X(idx.get(p[0])!)).y0(base).y1((p) => y(p[1] as number)).curve(curveMonotoneX)(s.points) ?? "";

  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * w, py = ((e.clientY - r.top) / r.height) * H;
    const i = kind === "bar" ? Math.floor((px - pad.L) / slot) : Math.round(((px - pad.L) / (pw || 1)) * (n - 1));
    const hi = Math.max(0, Math.min(n - 1, i));
    setHover(hi);
    if (series.length > 1) {
      let best = -1, bd = Infinity;
      series.forEach((s, si) => {
        const v = s.points.find((p) => p[0] === dates[hi])?.[1];
        if (v != null && Math.abs(y(v) - py) < bd) { bd = Math.abs(y(v) - py); best = si; }
      });
      setFocus(best >= 0 && bd < 40 ? best : null);
    }
  };
  const dim = (si: number) => (focus == null || focus === si ? 1 : 0.22);

  // end labels for lines
  const ends = labelled ? series.map((s, si) => {
    const p = [...s.points].reverse().find((q) => q[1] != null);
    return { si, s, v: p?.[1] ?? null, x: p ? X(idx.get(p[0])!) : 0, want: p ? y(p[1] as number) : H };
  }) : [];
  const endYs = spread(ends.map((e) => e.want), 13, pad.T + 4, H - pad.B - 2);
  const hoverMarks = hover == null ? [] : inRange.filter((m) => bucketOf(m.d) === hover);

  return (
    <div style={{ position: "relative" }}>
      <svg width={w} height={H} onMouseMove={onMove} onMouseLeave={() => { setHover(null); setFocus(null); }} role="img"
        aria-label={`${series.map((s) => s.label).join(", ")} over time`}>
        <Defs id={id} colors={series.map((_, i) => PALETTE[i % PALETTE.length])} />
        {ticks.map((t) => (
          <g key={t}>
            <line x1={pad.L} x2={w - pad.R} y1={y(t)} y2={y(t)} stroke="var(--line)" strokeDasharray={t === 0 ? undefined : "2 4"} />
            <text x={pad.L - 8} y={y(t) + 3.5} textAnchor="end" className="ax">{fmtNum(t, unit)}</text>
          </g>
        ))}
        {dates.map((d, i) => i % labelEvery === 0 && (
          <text key={d} x={X(i)} y={H - pad.B + 15} textAnchor="middle" className="ax">{fmtDate(d)}</text>
        ))}

        {kind === "bar" && series.map((s, si) => (
          <g key={s.key} className="tc-cols" style={{ opacity: dim(si) }}>
            {s.points.map(([d, v]) => {
              if (v == null || v === 0) return null;
              const cx = X(idx.get(d)!) - (barW * series.length) / 2 + si * barW;
              const top = Math.min(y(v), base), h = Math.max(1, Math.abs(base - y(v)));
              const part = partialLast && d === last;
              const rr = Math.min(3, barW / 2);
              return <g key={d}>
                <path className="tc-col" d={colPath(cx + 0.5, top, barW - 1, h, rr, v >= 0)}
                  fill={part ? `url(#${id}-hatch${si || ""})` : `url(#${id}-col${si})`}
                  stroke={part ? PALETTE[si % PALETTE.length] : "none"} strokeDasharray={part ? "3 2" : undefined} strokeOpacity={0.8} />
              </g>;
            })}
          </g>
        ))}
        {single && kind === "bar" && singleVals.length >= 6 && (() => {
          const avg = singleVals.map((p, i) => {
            const win = singleVals.slice(Math.max(0, i - 2), i + 1).filter((q) => !(partialLast && q[0] === last));
            return [p[0], win.length ? win.reduce((a, q) => a + q[1], 0) / win.length : null] as [string, number | null];
          }).filter((p) => !(partialLast && p[0] === last));
          const la = [...avg].reverse().find((p) => p[1] != null);
          return <g pointerEvents="none">
            <path d={d3line<[string, number | null]>().defined((p) => p[1] != null).x((p) => X(idx.get(p[0])!)).y((p) => y(p[1] as number)).curve(curveMonotoneX)(avg) ?? ""}
              fill="none" stroke="var(--text)" strokeOpacity={0.35} strokeWidth={1.2} strokeDasharray="1 3" strokeLinecap="round" />
            {la && <text x={X(idx.get(la[0])!) - 6} y={y(la[1] as number) + 13} textAnchor="end" className="ax" opacity={0.8}>3-{rollup} avg</text>}
          </g>;
        })()}
        {single && kind === "bar" && peak && (
          <ValueTag x={X(idx.get(peak[0])!)} y={y(peak[1])} text={`peak ${fmtNum(peak[1], unit)}`} w={w} />
        )}
        {single && kind === "bar" && singleVals.length > 1 && singleVals[singleVals.length - 1][0] !== peak?.[0] && (() => {
          const [d, v] = singleVals[singleVals.length - 1];
          return <ValueTag x={X(idx.get(d)!)} y={y(v)} text={`${fmtNum(v, unit)}${partialLast && d === last ? " to date" : ""}`} w={w} dim />;
        })()}

        {kind === "line" && series.map((s, si) => {
          const c = PALETTE[si % PALETTE.length];
          const pts = s.points.filter((p) => p[1] != null);
          const lastPt = pts[pts.length - 1];
          const partialPt = partialLast && lastPt?.[0] === last;
          // the unfinished final bucket gets its own dashed segment
          const solid = partialPt && pts.length > 1 ? { ...s, points: s.points.filter((p) => p[0] !== last) } : s;
          return <g key={s.key} style={{ opacity: dim(si), transition: "opacity .15s" }}>
            {(series.length <= 2 || focus === si) && <path d={areaGen(solid)} fill={`url(#${id}-fade${si})`} className="tc-area" />}
            <path d={lineGen(solid)} fill="none" stroke={c} strokeWidth={focus === si ? 2.4 : 1.8} filter={series.length <= 3 ? `url(#${id}-glow)` : undefined}
              className="tc-line" pathLength={1} strokeLinejoin="round" strokeLinecap="round" />
            {partialPt && pts.length > 1 && (() => {
              const prev = pts[pts.length - 2];
              return <line x1={X(idx.get(prev[0])!)} y1={y(prev[1] as number)} x2={X(idx.get(lastPt[0])!)} y2={y(lastPt[1] as number)}
                stroke={c} strokeWidth={1.6} strokeDasharray="3 3" />;
            })()}
            {pts.length < 40 && pts.map(([d, v]) => <circle key={d} cx={X(idx.get(d)!)} cy={y(v as number)} r={2.4} fill="var(--panel)" stroke={c} strokeWidth={1.4} />)}
            {lastPt && <circle cx={X(idx.get(lastPt[0])!)} cy={y(lastPt[1] as number)} r={3.6} fill={partialPt ? "var(--panel)" : c} stroke={c} strokeWidth={1.5} />}
          </g>;
        })}
        {single && kind === "line" && (() => {
          const pts = single.points.filter((p) => p[1] != null) as [string, number][];
          const lp = pts[pts.length - 1];
          return lp ? <ValueTag x={X(idx.get(lp[0])!)} y={y(lp[1])} text={`${fmtNum(lp[1], unit)}${partialLast && lp[0] === last ? " to date" : ""}`} w={w} /> : null;
        })()}

        {ends.map((e, k) => e.v != null && (
          <g key={e.s.key} className="tc-end" style={{ opacity: dim(e.si), cursor: "default" }}
            onMouseEnter={() => setFocus(e.si)} onMouseLeave={() => setFocus(null)}>
            <path d={`M${e.x + 5},${e.want} C${e.x + 14},${e.want} ${w - pad.R + 2},${endYs[k]} ${w - pad.R + 8},${endYs[k]}`}
              stroke={PALETTE[e.si % PALETTE.length]} strokeOpacity={0.35} fill="none" />
            <rect x={w - pad.R + 10} y={endYs[k] - 4} width={8} height={8} rx={2} fill={PALETTE[e.si % PALETTE.length]} />
            <text x={w - pad.R + 22} y={endYs[k] + 3.5} className="tc-endlab">
              {short(e.s.label)} <tspan className="tc-endval">{fmtNum(e.v, unit)}</tspan>
            </text>
          </g>
        ))}

        {partialLast && (
          <text x={X(n - 1)} y={pad.T - 3} textAnchor="end" className="ax tc-partial">◌ {fmtDate(last)} to date</text>
        )}

        {lane > 0 && <g>
          <line x1={pad.L} x2={w - pad.R} y1={H - lane / 2 + 2} y2={H - lane / 2 + 2} stroke="var(--line)" />
          {inRange.map((m, i) => {
            const x = XT(m.d), c = SEV[m.severity ?? "low"] ?? SEV.low, big = m.severity === "high" || m.severity === "critical";
            return <g key={i}>
              {big && <line x1={x} x2={x} y1={pad.T} y2={H - pad.B} stroke={c} strokeOpacity={0.18} strokeDasharray="2 3" />}
              <line x1={x} x2={x} y1={H - lane / 2 + 2} y2={H - lane + 6} stroke={c} strokeOpacity={0.7} />
              <circle cx={x} cy={H - lane + 5} r={big ? 3.2 : 2.4} fill={c}><title>{`${m.d.slice(0, 10)} · ${m.title}`}</title></circle>
            </g>;
          })}
          <text x={pad.L - 8} y={H - lane / 2 + 5} textAnchor="end" className="ax">events</text>
        </g>}
        {hover != null && <line x1={X(hover)} x2={X(hover)} y1={pad.T} y2={H - pad.B} stroke="var(--dim)" strokeOpacity={0.6} strokeDasharray="3 3" />}
        {hover != null && kind === "line" && series.map((s, si) => {
          const v = s.points.find((p) => p[0] === dates[hover])?.[1];
          return v != null && <circle key={s.key} cx={X(hover)} cy={y(v)} r={4} fill={PALETTE[si % PALETTE.length]} stroke="var(--panel)" strokeWidth={2} />;
        })}
      </svg>
      {hover != null && (
        <Tip x={X(hover)} width={w}>
          <b>{fmtDate(dates[hover])}{partialLast && dates[hover] === last ? " · to date" : ""}</b>
          {series.map((s, si) => ({ s, si, v: s.points.find((x) => x[0] === dates[hover])?.[1] }))
            .sort((a, b) => (b.v ?? -Infinity) - (a.v ?? -Infinity))
            .map(({ s, si, v }) => (
              <div key={s.key} className={focus === si ? "on" : ""}>
                <span className="sw" style={{ background: PALETTE[si % PALETTE.length] }} />
                <span className="lab">{s.label}</span><span className="val">{fmtNum(v, unit)}{unit && unit !== "%" ? ` ${unit}` : ""}</span>
              </div>
            ))}
          {hoverMarks.slice(0, 3).map((m, i) => <div key={i} className="ev"><span style={{ color: SEV[m.severity ?? "low"] }}>●</span> {short(m.title, 46)}</div>)}
          {hoverMarks.length > 3 && <div className="ev">+{hoverMarks.length - 3} more events</div>}
        </Tip>
      )}
    </div>
  );
}

function ValueTag({ x, y, text, w, dim = false }: { x: number; y: number; text: string; w: number; dim?: boolean }) {
  const tw = text.length * 6 + 10;
  const left = Math.max(2, Math.min(x - tw / 2, w - tw - 2));
  return <g className="tc-tag" pointerEvents="none">
    <rect x={left} y={y - 21} width={tw} height={15} rx={3} fill="var(--panel-head)" stroke={dim ? "var(--line-2)" : "var(--amber-dim)"} />
    <text x={left + tw / 2} y={y - 10.5} textAnchor="middle" className={dim ? "ax" : "tc-tagtxt"}>{text}</text>
  </g>;
}

/** Column with rounded data-end (top for positive, bottom for negative) and a square baseline. */
function colPath(x: number, top: number, bw: number, h: number, r: number, up: boolean) {
  const rr = Math.max(0, Math.min(r, h, bw / 2));
  if (up) return `M${x},${top + h}V${top + rr}Q${x},${top} ${x + rr},${top}H${x + bw - rr}Q${x + bw},${top} ${x + bw},${top + rr}V${top + h}Z`;
  return `M${x},${top}V${top + h - rr}Q${x},${top + h} ${x + rr},${top + h}H${x + bw - rr}Q${x + bw},${top + h} ${x + bw},${top + h - rr}V${top}Z`;
}

// Four or more series: one small panel each on a shared y-scale, the others drawn faintly behind for context.
function Multiples({ series, dates, unit, rollup, w, height, markers, accumulating }: {
  series: Series[]; dates: string[]; unit: string; rollup: string; w: number; height: number; markers: Marker[]; accumulating: boolean;
}) {
  const id = useSvgId("tm");
  const [hover, setHover] = useState<number | null>(null);
  const cols = w > 900 ? 3 : w > 560 ? 2 : 1;
  const cw = Math.floor((w - (cols - 1) * 10) / cols);
  const ch = Math.max(110, Math.min(150, Math.round(height / 2)));
  const lane = markers.length ? 10 : 0;
  const pad = { L: 40, R: 10, T: 22, B: 18 + lane };
  const { y, X, n, pw } = useScales(series, dates, cw, ch, pad);
  const idx = new Map(dates.map((d, i) => [d, i]));
  const fmtDate = fmtDateFor(rollup);
  const partialLast = accumulating && isPartial(dates[dates.length - 1], rollup);
  const { bucketOf, frac } = makeBuckets(dates, rollup);
  const evs = markers.map((m) => ({ m, i: bucketOf(m.d) })).filter((e) => e.i >= 0)
    .map((e) => ({ ...e, x: e.i < n - 1 ? X(e.i) + frac(e.m.d, e.i) * (X(e.i + 1) - X(e.i)) : X(e.i) }));
  const hoverEvs = hover == null ? 0 : evs.filter((e) => e.i === hover).length;
  const base = y(Math.max(y.domain()[0], Math.min(0, y.domain()[1])));
  const gen = (s: Series) => d3line<[string, number | null]>().defined((p) => p[1] != null).x((p) => X(idx.get(p[0])!)).y((p) => y(p[1] as number)).curve(curveMonotoneX)(s.points) ?? "";
  const ar = (s: Series) => d3area<[string, number | null]>().defined((p) => p[1] != null).x((p) => X(idx.get(p[0])!)).y0(base).y1((p) => y(p[1] as number)).curve(curveMonotoneX)(s.points) ?? "";
  return (
    <div className="tc-multiples" style={{ gridTemplateColumns: `repeat(${cols}, ${cw}px)` }}>
      {series.map((s, si) => {
        const c = PALETTE[si % PALETTE.length];
        const pts = s.points.filter((p) => p[1] != null);
        const lp = pts[pts.length - 1];
        const hv = hover != null ? s.points.find((p) => p[0] === dates[hover])?.[1] : null;
        return (
          <svg key={s.key} width={cw} height={ch} className="tc-mini"
            onMouseMove={(e) => {
              const r = e.currentTarget.getBoundingClientRect();
              setHover(Math.max(0, Math.min(n - 1, Math.round(((((e.clientX - r.left) / r.width) * cw - pad.L) / (pw || 1)) * (n - 1)))));
            }} onMouseLeave={() => setHover(null)}>
            <Defs id={`${id}${si}`} colors={[c]} />
            {y.ticks(3).map((t) => <g key={t}>
              <line x1={pad.L} x2={cw - pad.R} y1={y(t)} y2={y(t)} stroke="var(--line)" strokeDasharray={t === 0 ? undefined : "2 4"} />
              <text x={pad.L - 6} y={y(t) + 3} textAnchor="end" className="ax">{fmtNum(t, unit)}</text>
            </g>)}
            {series.map((o, oi) => oi !== si && <path key={o.key} d={gen(o)} fill="none" stroke="var(--faint)" strokeOpacity={0.35} strokeWidth={1} />)}
            <path d={ar(s)} fill={`url(#${id}${si}-fade0)`} />
            <path d={gen(s)} fill="none" stroke={c} strokeWidth={1.8} filter={`url(#${id}${si}-glow)`} className="tc-line" pathLength={1} />
            {lp && <circle cx={X(idx.get(lp[0])!)} cy={y(lp[1] as number)} r={3.2} fill={partialLast && lp[0] === dates[dates.length - 1] ? "var(--panel)" : c} stroke={c} strokeWidth={1.4} />}
            <rect x={pad.L} y={5} width={8} height={8} rx={2} fill={c} />
            <text x={pad.L + 13} y={12.5} className="tc-endlab">{short(s.label, 26)}</text>
            <text x={cw - pad.R} y={12.5} textAnchor="end" className="tc-endval">
              {hover != null ? `${fmtDate(dates[hover])} · ${fmtNum(hv, unit)}${hoverEvs ? ` · ${hoverEvs} ev` : ""}` : fmtNum(lp?.[1], unit)}
            </text>
            {lane > 0 && <g>
              <line x1={pad.L} x2={cw - pad.R} y1={ch - pad.B + lane - 2} y2={ch - pad.B + lane - 2} stroke="var(--line)" />
              {evs.map((e, k) => <circle key={k} cx={e.x} cy={ch - pad.B + lane - 2} r={e.m.severity === "high" || e.m.severity === "critical" ? 2.4 : 1.6}
                fill={SEV[e.m.severity ?? "low"] ?? SEV.low} opacity={0.85}><title>{`${e.m.d.slice(0, 10)} · ${e.m.title}`}</title></circle>)}
            </g>}
            <text x={pad.L} y={ch - 4} className="ax">{fmtDate(dates[0])}</text>
            <text x={cw - pad.R} y={ch - 4} textAnchor="end" className="ax">{fmtDate(dates[dates.length - 1])}</text>
            {hover != null && <>
              <line x1={X(hover)} x2={X(hover)} y1={pad.T} y2={ch - pad.B} stroke="var(--dim)" strokeOpacity={0.6} strokeDasharray="3 3" />
              {hv != null && <circle cx={X(hover)} cy={y(hv)} r={3.6} fill={c} stroke="var(--panel)" strokeWidth={2} />}
            </>}
          </svg>
        );
      })}
    </div>
  );
}

// The chart names its own series (end labels, panel titles, or this key when it has no room), so screens no longer
// need to render a Legend; kept for compatibility and renders nothing unless forced by the chart itself.
export function Legend({ series, force = false }: { series: Series[]; force?: boolean }) {
  if (!force || series.length < 2) return null;
  return <div className="tc-legend">{series.map((s, i) => <span key={s.key}><span className="sw" style={{ background: PALETTE[i % PALETTE.length] }} /> {s.label}</span>)}</div>;
}
