import { Fragment, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { get, type Row } from "../lib/api";
import { Csv, ErrorBox, Loading, Panel } from "../components/ui";
import { fmtNum } from "../components/TimeChart";
import { scaleLinear } from "d3-scale";
import { trendsHref } from "./Trends";

// Corporate groups side by side: market, portfolio, quality, US FDA, pipeline and news, as a heatmap. Where one
// direction is clearly better, each cell is tinted on a diverging scale by where it sits between the worst (red) and the
// best (green) of the groups shown; neutral indicators get a thin magnitude bar instead. A scorecard above counts each
// group's bests and worsts. Defaults to the five largest listed groups.
const tint = scaleLinear<string>().domain([0, 0.5, 1]).range(["rgba(255,77,77,0.34)", "rgba(42,51,62,0)", "rgba(47,213,117,0.30)"]).clamp(true);

function position(r: Row, v: number | null | undefined) {
  if (v == null || r.best == null || r.worst == null || r.best === r.worst) return null;
  return (v - r.worst) / (r.best - r.worst);
}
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
        <>
        <Scorecard groups={shown} rows={q.data.rows} />
        <Panel title="Peer comparison" sub={`as of ${q.data.asof}; tint: red = worst of these groups, green = best, where one direction is clearly better; bar = size where neither is`}>
          <table className="tt compare heat">
            <thead><tr><th>Indicator</th>{shown.map((g) => <th key={g.key} className="num">{g.name}</th>)}<th /></tr></thead>
            <tbody>{q.data.rows.map((r: Row, i: number) => (
              <Fragment key={r.metric + r.months}>
                {(i === 0 || q.data.rows[i - 1].section !== r.section) && <tr key={`s-${r.section}`} className="compare-section"><td colSpan={shown.length + 2}>{r.section}</td></tr>}
                <tr>
                  <td title={r.unit}>{r.label}</td>
                  {shown.map((g) => {
                    const v = r.values[g.key];
                    const t = position(r, v);
                    const mark = v != null && r.best != null && v === r.best ? " ▲" : v != null && r.worst != null && v === r.worst ? " ▼" : "";
                    const vals = Object.values(r.values).filter((x): x is number => typeof x === "number");
                    const max = Math.max(...vals.map(Math.abs), 0);
                    return <td key={g.key} className="num heat-cell" style={t != null ? { background: tint(t) } : undefined}
                      title={t != null ? `${g.name}: ${fmtNum(v, r.unit)} (${Math.round(t * 100)}% of the way from worst to best)` : undefined}>
                      {fmtNum(v, r.unit)}<span className={mark === " ▲" ? "pos" : "neg"}>{mark}</span>
                      {t == null && v != null && max > 0 && <span className="heat-bar" style={{ width: `${(Math.abs(v) / max) * 100}%` }} />}
                    </td>;
                  })}
                  <td><Link to={trendsHref(r.metric, "group", keys, r.months ? "5Y" : "1Y")}>chart ›</Link></td>
                </tr>
              </Fragment>
            ))}</tbody>
          </table>
        </Panel>
        </>
      )}
    </div>
  );
}

// Per group: how many indicators it leads (green) and trails (red) among those with a clear better direction.
function Scorecard({ groups, rows }: { groups: Row[]; rows: Row[] }) {
  const scored = rows.filter((r) => r.best != null && r.worst != null && r.best !== r.worst);
  const stats = groups.map((g) => {
    const ts = scored.map((r) => position(r, r.values[g.key])).filter((t): t is number => t != null);
    return {
      g, best: scored.filter((r) => r.values[g.key] === r.best).length, worst: scored.filter((r) => r.values[g.key] === r.worst).length,
      avg: ts.length ? ts.reduce((a, t) => a + t, 0) / ts.length : null,
    };
  });
  const n = scored.length || 1;
  return (
    <div className="scorecard">
      {stats.map(({ g, best, worst, avg }) => (
        <div key={g.key} className="sc-card">
          <div className="sc-name" title={g.name}>{g.name}</div>
          <div className="sc-avg" style={{ color: avg == null ? "var(--faint)" : avg >= 0.5 ? "var(--up)" : "var(--down)" }}>
            {avg == null ? "—" : `${Math.round(avg * 100)}`}<span className="faint"> / 100</span>
          </div>
          <div className="sc-bar" title={`best on ${best}, worst on ${worst} of ${scored.length} directional indicators`}>
            <span style={{ width: `${(best / n) * 100}%`, background: "var(--up)" }} />
            <span style={{ flex: 1 }} />
            <span style={{ width: `${(worst / n) * 100}%`, background: "var(--down)" }} />
          </div>
          <div className="sc-lab"><span className="pos">▲ best {best}</span><span className="neg">worst {worst} ▼</span></div>
        </div>
      ))}
      <div className="sc-note faint">score: average position between the worst (0) and best (100) of these groups, over {scored.length} indicators with a clear better direction</div>
    </div>
  );
}
