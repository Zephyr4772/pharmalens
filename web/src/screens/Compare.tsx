import { Fragment, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { get, type Row } from "../lib/api";
import { Csv, ErrorBox, Loading, Panel } from "../components/ui";
import { fmtNum } from "../components/TimeChart";
import { trendsHref } from "./Trends";

// Corporate groups side by side: market, portfolio, quality, US FDA, pipeline and news. Green = best, red = worst
// where a direction is clearly better. Defaults to the five largest listed groups.
export default function Compare() {
  const [sp, setSp] = useSearchParams();
  const groups = (sp.get("groups") || "").split(",").filter(Boolean);
  const q = useQuery({ queryKey: ["compare", groups.join(",")], queryFn: () => get("/compare", { groups: groups.join(",") }) });
  const [find, setFind] = useState("");
  const pick = useQuery({ queryKey: ["metric-keys", "groups-all", find], queryFn: () => get("/metrics/keys", { metric: "catalog.active_skus", scope: "group", q: find, limit: 10 }),
    enabled: !!find });
  const shown: Row[] = q.data?.groups ?? [];
  const keys = shown.map((g) => g.key);
  const setGroups = (ks: string[]) => { const n = new URLSearchParams(sp); ks.length ? n.set("groups", ks.join(",")) : n.delete("groups"); setSp(n, { replace: true }); };

  return (
    <div className="stack">
      <div className="filterbar">
        <label>groups</label>
        {shown.map((g) => <button key={g.key} className="active" onClick={() => setGroups(keys.filter((k) => k !== g.key))}>{g.name} ✕</button>)}
        <input value={find} onChange={(e) => setFind(e.target.value)} placeholder="add a group (up to 6)" />
        {find && pick.data?.data.map((g: Row) => (
          <button key={g.key} disabled={keys.includes(g.key) || keys.length >= 6} onClick={() => { setGroups([...keys, g.key]); setFind(""); }}>+ {g.label}</button>
        ))}
        <span className="spacer" />
        <Csv href={`/api/v1/compare?groups=${keys.join(",")}&format=csv`} />
      </div>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox e={q.error} /> : (
        <Panel title="Peer comparison" sub={`as of ${q.data.asof}; green = best, red = worst where one direction is clearly better`}>
          <table className="tt compare">
            <thead><tr><th>Indicator</th>{shown.map((g) => <th key={g.key} className="num">{g.name}</th>)}<th /></tr></thead>
            <tbody>{q.data.rows.map((r: Row, i: number) => (
              <Fragment key={r.metric + r.months}>
                {(i === 0 || q.data.rows[i - 1].section !== r.section) && <tr key={`s-${r.section}`} className="compare-section"><td colSpan={shown.length + 2}>{r.section}</td></tr>}
                <tr>
                  <td title={r.unit}>{r.label}</td>
                  {shown.map((g) => {
                    const v = r.values[g.key];
                    const cls = v != null && r.best != null && v === r.best ? "pos" : v != null && r.worst != null && v === r.worst ? "neg" : "";
                    return <td key={g.key} className={`num ${cls}`}>{fmtNum(v, r.unit)}</td>;
                  })}
                  <td><Link to={trendsHref(r.metric, "group", keys, r.months ? "5Y" : "1Y")}>chart ›</Link></td>
                </tr>
              </Fragment>
            ))}</tbody>
          </table>
        </Panel>
      )}
    </div>
  );
}
