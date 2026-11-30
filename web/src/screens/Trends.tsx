import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { get, post, send, type Row } from "../lib/api";
import { Empty, ErrorBox, Loading, Panel } from "../components/ui";
import { Legend, TimeChart, fmtNum, type Series } from "../components/TimeChart";
import { useMe } from "../state/me";

// Any metric over any period: pick a metric, a breakdown (market, group, molecule...), up to five entities, a period and
// a roll-up. The timeline of dated events for the first entity runs under the chart. State lives in the URL.
const PERIODS: [string, number | null][] = [["1Y", 1], ["3Y", 3], ["5Y", 5], ["10Y", 10], ["All", null]];
const SCOPE_LABEL: Record<string, string> = { market: "India (all)", group: "Corporate group", company: "Company", site: "Plant", molecule: "Molecule",
  category: "Category", state: "State", segment: "Therapeutic class" };

function yearsAgo(y: number) { const d = new Date(); d.setFullYear(d.getFullYear() - y); return d.toISOString().slice(0, 10); }

export function trendsHref(metric: string, scope = "market", keys: string[] = [], period = "5Y") {
  const p = new URLSearchParams({ metric, scope, period });
  if (keys.length) p.set("keys", keys.join(","));
  return `/trends?${p}`;
}

export default function Trends() {
  const [sp, setSp] = useSearchParams();
  const { owner, name: who } = useMe();
  const qcl = useQueryClient();
  const [alertOpen, setAlertOpen] = useState(false);
  const [cond, setCond] = useState("above");
  const [threshold, setThreshold] = useState("");
  const rulesQ = useQuery({ queryKey: ["metric-rules"], queryFn: () => get<{ data: Row[] }>("/alerts/metric-rules"), enabled: owner });
  const addRule = useMutation({
    mutationFn: (b: Row) => post("/alerts/metric-rules", b),
    onSuccess: () => { setAlertOpen(false); setThreshold(""); qcl.invalidateQueries({ queryKey: ["metric-rules"] }); },
  });
  const delRule = useMutation({ mutationFn: (id: number) => send("DELETE", `/alerts/metric-rules/${id}`), onSettled: () => qcl.invalidateQueries({ queryKey: ["metric-rules"] }) });
  const pin = useMutation({ mutationFn: (title: string) => post("/dashboard", { title, params: sp.toString() || `metric=${metric}` }) });
  const cat = useQuery({ queryKey: ["metric-catalog"], queryFn: () => get<{ data: Row[] }>("/metrics/catalog"), staleTime: Infinity });
  const metric = sp.get("metric") || "fda.inspections";
  const m = cat.data?.data.find((x) => x.id === metric);
  const scope = sp.get("scope") || "market";
  const keys = (sp.get("keys") || "").split(",").filter(Boolean);
  const period = sp.get("period") || "10Y";
  const rollup = sp.get("rollup") || (period === "1Y" ? "month" : period === "All" || period === "10Y" ? "year" : "quarter");
  const kind = (sp.get("chart") as "line" | "bar") || (m?.roll === "sum" || m?.kind === "derived" ? "bar" : "line");
  const from = sp.get("from") || (PERIODS.find((p) => p[0] === period)?.[1] ? yearsAgo(PERIODS.find((p) => p[0] === period)![1]!) : "");
  const to = sp.get("to") || "";
  const set = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(sp);
    for (const [k, v] of Object.entries(patch)) v == null || v === "" ? next.delete(k) : next.set(k, v);
    setSp(next, { replace: true });
  };

  const q = useQuery({
    queryKey: ["series", metric, scope, keys.join(","), from, to, rollup],
    queryFn: () => get("/metrics/series", { metric, scope, keys: keys.join(","), from, to, rollup }),
    enabled: !!m,
  });
  const firstKey = scope === "market" ? null : (q.data?.series?.[0]?.key ?? null);
  const tlScope = ["group", "company", "site", "molecule"].includes(scope) ? scope : "market";
  const [kinds, setKinds] = useState<string[] | null>(null);
  const tl = useQuery({
    queryKey: ["timeline", tlScope, firstKey, from, to, kinds?.join(",")],
    queryFn: () => get("/timeline", { scope: tlScope, key: tlScope === "market" ? "" : firstKey, from, to, kinds: kinds?.join(","), limit: 300 }),
    enabled: !!m && (tlScope === "market" || !!firstKey),
  });

  const [search, setSearch] = useState("");
  const pick = useQuery({
    queryKey: ["metric-keys", metric, scope, search],
    queryFn: () => get("/metrics/keys", { metric, scope, q: search, limit: 12 }),
    enabled: !!m && scope !== "market",
  });

  const byArea = useMemo(() => {
    const g: Record<string, Row[]> = {};
    for (const x of cat.data?.data ?? []) (g[x.area] ??= []).push(x);
    return g;
  }, [cat.data]);

  if (cat.isLoading) return <Loading />;
  if (cat.error) return <ErrorBox e={cat.error} />;
  const series: Series[] = q.data?.series ?? [];
  const stats = series.map((s) => {
    const v = s.points.map((p) => p[1]).filter((x): x is number => x != null);
    const first = v[0], last = v[v.length - 1];
    return { s, total: v.reduce((a, b) => a + b, 0), first, last, min: Math.min(...v), max: Math.max(...v),
      change: first ? ((last - first) / Math.abs(first)) * 100 : null };
  });
  const flow = m?.roll === "sum";
  const exportHref = `/api/v1/export/xlsx?${new URLSearchParams({ metric, scope, keys: (keys.length ? keys : series.map((s) => s.key)).join(","), from, to, rollup })}`;

  return (
    <div className="stack">
      <div className="filterbar trends-bar">
        <label>metric</label>
        <select value={metric} onChange={(e) => {
          const nm = cat.data!.data.find((x) => x.id === e.target.value);
          set({ metric: e.target.value, scope: nm?.scopes.includes(scope) ? scope : nm?.scopes[0], keys: null, chart: null });
        }}>
          {Object.entries(byArea).map(([area, list]) => (
            <optgroup key={area} label={area}>{list.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}</optgroup>
          ))}
        </select>
        <label>by</label>
        <select value={scope} onChange={(e) => set({ scope: e.target.value, keys: null })}>
          {(m?.scopes ?? ["market"]).map((s: string) => <option key={s} value={s}>{SCOPE_LABEL[s] ?? s}</option>)}
        </select>
        {PERIODS.map(([p]) => <button key={p} className={period === p && !sp.get("from") ? "active" : ""} onClick={() => set({ period: p, from: null, to: null, rollup: null })}>{p}</button>)}
        <input type="date" value={sp.get("from") ?? ""} onChange={(e) => set({ from: e.target.value })} title="from" />
        <input type="date" value={to} onChange={(e) => set({ to: e.target.value })} title="to" />
        <select value={rollup} onChange={(e) => set({ rollup: e.target.value })}>
          {["day", "week", "month", "quarter", "year"].map((r) => <option key={r} value={r}>by {r}</option>)}
        </select>
        <button className={kind === "line" ? "active" : ""} onClick={() => set({ chart: "line" })}>LINE</button>
        <button className={kind === "bar" ? "active" : ""} onClick={() => set({ chart: "bar" })}>BARS</button>
        {owner && series.length > 0 && <a className="btn-link" href={exportHref}>EXCEL ⤓</a>}
        {(who || owner) && <button disabled={pin.isPending || pin.isSuccess} title="add this chart to your dashboard (DASH)"
          onClick={() => pin.mutate(`${m?.label ?? metric}${scope !== "market" ? " · by " + (SCOPE_LABEL[scope] ?? scope).toLowerCase() : ""}`)}>
          {pin.isSuccess ? "PINNED ✓" : "PIN ☆"}</button>}
        {owner && <button className={alertOpen ? "active" : ""} onClick={() => setAlertOpen((v) => !v)} title="get a Telegram message when this moves">ALERT ME</button>}
      </div>
      {owner && alertOpen && (
        <div className="filterbar">
          <label>alert when</label>
          <span>{scope === "market" ? "India" : series[0]?.label ?? "the first entity"}</span>
          <select value={cond} onChange={(e) => setCond(e.target.value)}>
            <option value="above">rises above</option><option value="below">falls below</option><option value="change">changes by at least (%)</option>
          </select>
          <input value={threshold} onChange={(e) => setThreshold(e.target.value)} placeholder={cond === "change" ? "e.g. 50" : "a value"} style={{ width: 90 }} />
          <span className="faint">per {["month", "quarter", "year"].includes(rollup) ? rollup : "month"}</span>
          <button disabled={!threshold || Number.isNaN(Number(threshold)) || addRule.isPending}
            onClick={() => addRule.mutate({ metric, scope, key: scope === "market" ? "IN" : series[0]?.key, cond, threshold: Number(threshold),
              rollup: ["month", "quarter", "year"].includes(rollup) ? rollup : "month" })}>SAVE</button>
          {addRule.error && <span className="neg">{String((addRule.error as Error).message).slice(0, 120)}</span>}
        </div>
      )}
      {owner && (rulesQ.data?.data ?? []).some((r: Row) => r.metric === metric) && (
        <div className="filterbar">
          <label>your alerts</label>
          {(rulesQ.data?.data ?? []).filter((r: Row) => r.metric === metric).map((r: Row) => (
            <button key={r.id} title={r.last_fired ? `last fired for the period starting ${r.last_fired}` : "not fired yet"} onClick={() => delRule.mutate(r.id)}>{r.text} ✕</button>
          ))}
        </div>
      )}

      {scope !== "market" && (
        <div className="filterbar">
          <label>compare</label>
          {keys.map((k) => {
            const s = series.find((x) => x.key === k);
            return <button key={k} className="active" onClick={() => set({ keys: keys.filter((x) => x !== k).join(",") })}>{s?.label ?? k} ✕</button>;
          })}
          {!keys.length && <span className="faint">showing the 5 most active; search to choose (up to 5)</span>}
          <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={`find a ${(SCOPE_LABEL[scope] ?? scope).toLowerCase()}`} />
          {search && pick.data?.data.slice(0, 8).map((k: Row) => (
            <button key={k.key} disabled={keys.includes(k.key) || keys.length >= 5} onClick={() => { set({ keys: [...keys, k.key].join(",") }); setSearch(""); }}>
              + {k.label}</button>
          ))}
        </div>
      )}

      <Panel title={m?.label ?? metric} sub={`${m?.unit ?? ""} · ${flow ? "total per " + rollup : m?.kind === "derived" ? "ratio per " + rollup : "level at end of each " + rollup}`
        + `${m?.kind === "snapshot" ? " · recorded daily since tracking began" : ""}`} right={<span className="faint">licence: {m?.licence}</span>}>
        {q.isLoading ? <Loading /> : q.error ? <ErrorBox e={q.error} /> : <>
          <TimeChart series={series} kind={kind} unit={m?.unit} rollup={rollup} height={320}
            markers={(tl.data?.data ?? []).map((e: Row) => ({ d: e.d, severity: e.severity, title: `${e.title} · ${e.detail ?? ""}` }))} />
          <Legend series={series} />
          {m?.note && <div className="faint" style={{ marginTop: 4 }}>{m.note}</div>}
          {q.data?.metric?.sources && <div className="faint" style={{ marginTop: 2 }}>
            Source: {q.data.metric.sources.join("; ")}{q.data.metric.through ? ` · data through ${q.data.metric.through}` : ""}</div>}
        </>}
      </Panel>

      {stats.length > 0 && (
        <Panel title="Summary" sub={`over the selected period, by ${rollup}`}>
          <table className="tt">
            <thead><tr><th>{SCOPE_LABEL[scope] ?? scope}</th>{flow && <th className="num">Total</th>}<th className="num">First</th><th className="num">Latest</th>
              <th className="num">Change</th><th className="num">Low</th><th className="num">High</th></tr></thead>
            <tbody>{stats.map(({ s, total, first, last, min, max, change }) => (
              <tr key={s.key}><td>{s.label}</td>{flow && <td className="num">{fmtNum(total)}</td>}<td className="num">{fmtNum(first)}</td>
                <td className="num">{fmtNum(last)}</td><td className={`num ${change == null ? "" : change >= 0 ? "pos" : "neg"}`}>{change == null ? "—" : `${change.toFixed(0)}%`}</td>
                <td className="num">{fmtNum(min)}</td><td className="num">{fmtNum(max)}</td></tr>
            ))}</tbody>
          </table>
        </Panel>
      )}

      <Panel title="Timeline" sub={`${tlScope === "market" ? "India" : series[0]?.label ?? ""} · dated records in the period; markers under the chart`}
        right={<span className="tl-kinds">{Object.entries(tl.data?.kinds ?? {}).map(([k, label]) => {
          const on = (kinds ?? tl.data?.default_kinds ?? []).includes(k);
          return <button key={k} className={on ? "active" : ""} onClick={() => {
            const cur = kinds ?? tl.data?.default_kinds ?? [];
            setKinds(on ? cur.filter((x: string) => x !== k) : [...cur, k]);
          }}>{String(label)}</button>;
        })}</span>}>
        {tl.isLoading ? <Loading /> : !(tl.data?.data ?? []).length ? <Empty>Nothing dated in this period.</Empty> : (
          <table className="tt"><tbody>{tl.data.data.slice(0, 120).map((e: Row, i: number) => (
            <tr key={i}><td className="mut">{String(e.d).slice(0, 10)}</td>
              <td><span className={`badge ${e.severity === "high" ? "b-down" : e.severity === "medium" ? "b-warn" : "b-mute"}`}>{tl.data.kinds[e.kind] ?? e.kind}</span></td>
              <td title={e.title}>{e.url ? <a href={e.url} target="_blank" rel="noreferrer">{e.title}</a> : e.title}</td>
              <td className="mut" title={e.detail}>{e.detail}</td></tr>
          ))}</tbody></table>
        )}
      </Panel>
    </div>
  );
}
