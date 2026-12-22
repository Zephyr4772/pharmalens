import { ReactNode, useId, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { SEV_CLASS, ago, type Row } from "../lib/api";
import { useWatchlist } from "../state/watchlist";
import { useMe } from "../state/me";
import { PriceArea } from "./charts/Fin";

export function Panel({ title, sub, right, children, className = "", bodyClass = "", style }: {
  title: ReactNode; sub?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; bodyClass?: string; style?: React.CSSProperties;
}) {
  return (
    <section className={`panel ${className}`} style={style}>
      <div className="panel-head">
        <span>{title} {sub && <span className="sub">{sub}</span>}</span>
        {right && <span className="panel-right">{right}</span>}
      </div>
      <div className={`panel-body ${bodyClass}`}>{children}</div>
    </section>
  );
}

// `history`: a TRENDS link for the number's past (trendsHref in screens/Trends.tsx)
export function Kpi({ label, value, sub, tone, history }: { label: string; value: ReactNode; sub?: ReactNode; tone?: "amber" | "down" | "up"; history?: string }) {
  return (
    <div className={`kpi ${tone ? "kpi-" + tone : ""}`}>
      <div className="k-label">{label}{history && <Link className="k-hist" to={history} title="see how this changed over time">↗ history</Link>}</div>
      <div className={`k-value ${tone ?? ""}`}>{value}</div>
      {sub && <div className="k-sub">{sub}</div>}
    </div>
  );
}

export const Loading = ({ what = "loading" }: { what?: string }) => <div className="loading">{what}…</div>;
export const ErrorBox = ({ e }: { e: unknown }) => <div className="err">⚠ {String((e as Error)?.message ?? e)}</div>;
export const Empty = ({ children = "nothing here yet" }: { children?: ReactNode }) => <div className="empty">{children}</div>;

export function Sev({ s }: { s: string }) {
  return <span className={`badge ${SEV_CLASS[s] ?? "b-mute"}`}>{s}</span>;
}

export function Bar({ label, value, max, text, tone = "", to }: { label: ReactNode; value: number; max: number; text: ReactNode; tone?: string; to?: string }) {
  const w = max > 0 ? Math.max(0.5, (value / max) * 100) : 0;
  const lab = to ? <Link to={to}>{label}</Link> : label;
  return (
    <div className="bar-row">
      <span className="bar-label" title={typeof label === "string" ? label : undefined}>{lab}</span>
      <span className="bar-track"><span className={`bar-fill ${tone}`} style={{ width: `${w}%`, display: "block" }} /></span>
      <span className="bar-val">{text}</span>
    </div>
  );
}

export function Spark({ data, w = 90, h = 22 }: { data: number[]; w?: number; h?: number }) {
  const gid = "sp" + useId().replace(/[^a-zA-Z0-9]/g, "");
  if (!data || data.length < 2) return <span className="faint">—</span>;
  const min = Math.min(...data), max = Math.max(...data);
  const X = (i: number) => (i / (data.length - 1)) * (w - 4) + 1;
  const Y = (v: number) => h - ((v - min) / (max - min || 1)) * (h - 4) - 2;
  const pts = data.map((v, i) => `${X(i).toFixed(1)},${Y(v).toFixed(1)}`);
  const up = data[data.length - 1] >= data[0];
  const c = up ? "var(--up)" : "var(--down)";
  return (
    <svg width={w} height={h} className="spark" aria-hidden>
      <defs><linearGradient id={gid} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor={up ? "#2fd575" : "#ff4d4d"} stopOpacity={0.3} /><stop offset="1" stopColor={up ? "#2fd575" : "#ff4d4d"} stopOpacity={0} /></linearGradient></defs>
      <line x1={1} x2={w - 3} y1={Y(data[0])} y2={Y(data[0])} stroke="var(--faint)" strokeOpacity={0.5} strokeDasharray="1 2" />
      <path d={`M${pts[0]}L${pts.slice(1).join("L")}L${X(data.length - 1)},${h}L${X(0)},${h}Z`} fill={`url(#${gid})`} />
      <polyline points={pts.join(" ")} fill="none" stroke={c} strokeWidth="1.3" strokeLinejoin="round" />
      <circle cx={X(data.length - 1)} cy={Y(data[data.length - 1])} r={2.2} fill={c} />
    </svg>
  );
}

// Share price and similar single series: gradient area with the 52-week range (see charts/Fin.tsx)
export function LineChart({ data, x, y, h = 180, fmt = (v: number) => v.toFixed(0), range52 }: {
  data: Row[]; x: string; y: string; h?: number; fmt?: (v: number) => string; range52?: [number, number];
}) {
  return <PriceArea data={data} x={x} y={y} h={h + 30} fmt={fmt} range52={range52} />;
}

export function Star({ k, label, href }: { k: string; label: string; href: string }) {
  const { has, toggle } = useWatchlist();
  const on = has(k);
  return (
    <span className={`star ${on ? "on" : ""}`} title={on ? "remove from watchlist" : "add to watchlist"}
      onClick={(e) => { e.stopPropagation(); toggle({ key: k, label, href }); }}>
      {on ? "★" : "☆"}
    </span>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: [T, ReactNode][]; value: T; onChange: (t: T) => void }) {
  return (
    <div className="tabs">
      {tabs.map(([k, label]) => (
        <button key={k} className={value === k ? "active" : ""} onClick={() => onChange(k)}>{label}</button>
      ))}
    </div>
  );
}

export function Pager({ meta, page, setPage }: { meta?: { total: number; pages: number }; page: number; setPage: (p: number) => void }) {
  if (!meta) return null;
  return (
    <div className="pager">
      <button disabled={page <= 1} onClick={() => setPage(page - 1)}>◀</button>
      <span>page {page} / {meta.pages} · {meta.total.toLocaleString("en-IN")} rows</span>
      <button disabled={page >= meta.pages} onClick={() => setPage(page + 1)}>▶</button>
    </div>
  );
}

export function EventRow({ e, compact = false }: { e: Row; compact?: boolean }) {
  const href = e.entity_type === "parent" ? null : null;
  void href;
  return (
    <div className={`ev ev-${e.severity}`}>
      <span className="ev-time" title={e.ts}>{ago(e.ts)}</span>
      <span className="ev-kind">{String(e.kind).toUpperCase()}</span>
      {e.url ? <a href={e.url} target="_blank" rel="noreferrer" className="ev-title">{e.title}</a> : <span className="ev-title">{e.title}</span>}
      {!compact && <span className="ev-src">{e.source}</span>}
    </div>
  );
}

export function useSort<T extends Row>(rows: T[] | undefined, initial: string, desc = true) {
  const [key, setKey] = useState(initial);
  const [d, setD] = useState(desc);
  const sorted = useMemo(() => {
    const r = [...(rows ?? [])];
    r.sort((a, b) => {
      const x = a[key], y = b[key];
      if (x == null) return 1;
      if (y == null) return -1;
      return (x > y ? 1 : x < y ? -1 : 0) * (d ? -1 : 1);
    });
    return r;
  }, [rows, key, d]);
  const th = (k: string, label: ReactNode, cls = "") => (
    <th className={`${cls} sortable`} onClick={() => (k === key ? setD(!d) : (setKey(k), setD(true)))}>
      {label}{k === key ? (d ? " ▾" : " ▴") : ""}
    </th>
  );
  return { sorted, th };
}

// CSV and Excel download links, shown to the owner only.
export function Csv({ href, label = "CSV ⤓" }: { href: string; label?: string }) {
  const me = useMe();
  if (!me.owner) return null;   // exports are the owner's only (the server enforces it too)
  return <span className="dl-links"><a href={href}>{label}</a><a href={href.replace("format=csv", "format=xlsx")}>XLSX ⤓</a></span>;
}

// An Excel report for one molecule, plant, company or group (owner only): summary, five years by area, timeline.
export function ReportLink({ scope, k }: { scope: string; k: string | number }) {
  const me = useMe();
  if (!me.owner) return null;
  return <a className="btn-link" href={`/api/v1/export/report?scope=${scope}&key=${encodeURIComponent(String(k))}`} title="Excel report: summary, five years by area, timeline">REPORT ⤓</a>;
}
