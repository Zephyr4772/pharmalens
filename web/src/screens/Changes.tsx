import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { get, type Row } from "../lib/api";
import { Empty, ErrorBox, Loading, Panel } from "../components/ui";
import { fmtNum } from "../components/TimeChart";
import { trendsHref } from "./Trends";

// What changed: every metric for India or one group, this period against the one before it, and the dated records of the period.
const SPANS: [string, number][] = [["7D", 7], ["30D", 30], ["90D", 90], ["1Y", 365]];
const iso = (d: Date) => d.toISOString().slice(0, 10);

export default function Changes() {
  const [sp, setSp] = useSearchParams();
  const scope = sp.get("scope") || "market";
  const key = sp.get("key") || (scope === "market" ? "IN" : "");
  const days = Number(sp.get("days") || 30);
  const to = sp.get("to") || iso(new Date());
  const from = sp.get("from") || iso(new Date(Date.parse(to) - (days - 1) * 86400000));
  const set = (p: Record<string, string | null>) => { const n = new URLSearchParams(sp); for (const [k, v] of Object.entries(p)) v ? n.set(k, v) : n.delete(k); setSp(n, { replace: true }); };
  const [find, setFind] = useState("");
  const groups = useQuery({ queryKey: ["metric-keys", "fda.inspections", "group-all", find],
    queryFn: () => get("/metrics/keys", { metric: "catalog.active_skus", scope: "group", q: find, limit: 10 }), enabled: !!find });
  const q = useQuery({ queryKey: ["changes", scope, key, from, to], queryFn: () => get("/changes", { scope, key, from, to }), enabled: !!key });

  const byArea: Record<string, Row[]> = {};
  for (const r of q.data?.data ?? []) (byArea[r.area] ??= []).push(r);
  return (
    <div className="stack">
      <div className="filterbar">
        <button className={scope === "market" ? "active" : ""} onClick={() => set({ scope: "market", key: null })}>INDIA</button>
        {scope === "group" && <button className="active">{q.data?.label ?? key}</button>}
        <input value={find} onChange={(e) => setFind(e.target.value)} placeholder="a corporate group…" />
        {find && groups.data?.data.map((g: Row) => <button key={g.key} onClick={() => { set({ scope: "group", key: g.key }); setFind(""); }}>+ {g.label}</button>)}
        <label>period</label>
        {SPANS.map(([l, d]) => <button key={l} className={days === d && !sp.get("from") ? "active" : ""} onClick={() => set({ days: String(d), from: null, to: null })}>{l}</button>)}
        <input type="date" value={from} onChange={(e) => set({ from: e.target.value })} />
        <input type="date" value={to} onChange={(e) => set({ to: e.target.value })} />
      </div>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox e={q.error} /> : <>
        <Panel title={`What changed: ${q.data.label === "IN" ? "India" : q.data.label}`} sub={`${q.data.from} to ${q.data.to}, against ${q.data.previous[0]} to ${q.data.previous[1]}`}>
          {!q.data.data.length ? <Empty>No recorded values in these periods.</Empty> : (
            <table className="tt">
              <thead><tr><th>Area</th><th>Metric</th><th className="num">Before</th><th className="num">Now</th><th className="num">Change</th><th className="num">%</th><th /></tr></thead>
              <tbody>{Object.entries(byArea).flatMap(([area, rows]) => rows.map((r, i) => (
                <tr key={r.metric}>
                  <td className="mut">{i === 0 ? area : ""}</td>
                  <td title={r.roll === "sum" ? "total over each period" : r.roll === "ratio" ? "ratio of the period totals" : "latest value in each period"}>{r.label}</td>
                  <td className="num">{fmtNum(r.before, r.unit)}</td><td className="num">{fmtNum(r.now, r.unit)}</td>
                  <td className={`num ${r.delta == null ? "" : r.delta > 0 ? "pos" : r.delta < 0 ? "neg" : ""}`}>{r.delta == null ? "—" : (r.delta > 0 ? "+" : "") + fmtNum(r.delta, r.unit)}</td>
                  <td className="num">{r.pct == null ? "—" : `${r.pct > 0 ? "+" : ""}${r.pct.toFixed(0)}%`}</td>
                  <td><Link to={trendsHref(r.metric, scope, scope === "market" ? [] : [key], "5Y")}>chart ›</Link></td>
                </tr>
              )))}</tbody>
            </table>
          )}
        </Panel>
        <Panel title="What happened" sub="dated records in the period (busiest sources such as import refusals are left out; see TRENDS to add them)">
          {!q.data.events.length ? <Empty>Nothing dated in this period.</Empty> : (
            <table className="tt"><tbody>{q.data.events.map((e: Row, i: number) => (
              <tr key={i}><td className="mut">{String(e.d).slice(0, 10)}</td>
                <td><span className={`badge ${e.severity === "high" ? "b-down" : e.severity === "medium" ? "b-warn" : "b-mute"}`}>{q.data.kinds[e.kind] ?? e.kind}</span></td>
                <td title={e.title}>{e.url ? <a href={e.url} target="_blank" rel="noreferrer">{e.title}</a> : e.title}</td><td className="mut" title={e.detail}>{e.detail}</td></tr>
            ))}</tbody></table>
          )}
        </Panel>
      </>}
    </div>
  );
}
