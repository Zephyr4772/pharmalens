import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { get, num, type Row } from "../lib/api";
import { Csv, Empty, ErrorBox, Kpi, Loading, Panel } from "../components/ui";
import { MonthSwarm } from "../components/charts/Swarm";

// US patent cliff: originator products whose last listed US patent expires soon, and which Indian groups already hold
// US generic approvals (ANDAs) for the same ingredients. A screening list: exclusivities and litigation move real entry dates.
export default function Cliff() {
  const [sp, setSp] = useSearchParams();
  const years = Number(sp.get("years") || 5);
  const indian = sp.get("indian") === "1";
  const month = sp.get("month");
  const q = useQuery({ queryKey: ["cliff", years, indian], queryFn: () => get("/cliff", { years, indian }) });
  const set = (k: string, v: string | null) => { const n = new URLSearchParams(sp); v ? n.set(k, v) : n.delete(k); setSp(n, { replace: true }); };
  return (
    <div className="stack">
      <div className="filterbar">
        <label>expiring within</label>
        {[2, 3, 5, 10].map((y) => <button key={y} className={years === y ? "active" : ""} onClick={() => set("years", String(y))}>{y} YEARS</button>)}
        <button className={indian ? "active" : ""} onClick={() => set("indian", indian ? null : "1")}>ONLY WITH INDIAN ANDA HOLDERS</button>
        <span className="spacer" />
        <Csv href={`/api/v1/cliff?years=${years}&indian=${indian}&format=csv`} />
      </div>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox e={q.error} /> : <>
        <div className="kpis">
          <Kpi label="Originator products" value={num(q.data.products)} sub={`last US patent expiring within ${years} years`} tone="amber" />
          <Kpi label="With Indian ANDA holders" value={num(q.data.with_indian)} sub="Indian groups already approved for a US generic" tone="up" />
        </div>
        <Panel title="When the patents run out" sub="each dot is an originator product, stacked in the month its last listed US patent expires">
          <MonthSwarm years={years} picked={month} onPick={(m) => set("month", m)}
            hotLabel="Indian groups already hold a US generic approval" coldLabel="no Indian ANDA holder yet"
            items={q.data.data.map((r: Row, i: number) => ({
              key: `${i}-${r.ingredients}`, date: String(r.cliff).slice(0, 10), hot: (r.indian_groups ?? 0) > 0,
              label: `${r.ingredients}${r.brands ? ` (${r.brands})` : ""}`,
              sub: `${r.originators ?? ""}${r.india_skus ? ` · ${num(r.india_skus)} India SKUs` : ""}`,
              detail: r.indian_holders ? `Indian ANDA holders: ${r.indian_holders}` : undefined,
            }))} />
        </Panel>
        <Panel title="US patent cliff" sub="Orange Book (openFDA): the latest patent listed for each originator product; exclusivities and court cases can shift real generic entry"
          right={month ? <button onClick={() => set("month", null)}>{month} ✕</button> : undefined}>
          {!q.data.data.length ? <Empty>Nothing in this window.</Empty> : (
            <table className="tt"><thead><tr><th>Last patent expires</th><th>Ingredients</th><th>Brand(s)</th><th>Originator</th><th>Form</th>
              <th className="num">Indian groups</th><th>Indian ANDA holders</th><th className="num">India SKUs</th></tr></thead>
              <tbody>{q.data.data.filter((r: Row) => !month || String(r.cliff).startsWith(month)).map((r: Row, i: number) => (
                <tr key={i}><td className="amb">{String(r.cliff).slice(0, 10)}</td><td>{r.ingredients}</td><td className="mut">{r.brands}</td>
                  <td className="mut" title={r.originators}>{r.originators}</td><td className="mut">{r.forms}</td>
                  <td className={`num ${r.indian_groups ? "pos" : "faint"}`}>{r.indian_groups || "—"}</td>
                  <td className="mut" title={r.indian_holders ?? ""}>{r.indian_holders ?? ""}</td>
                  <td className="num">{r.india_skus ? num(r.india_skus) : "—"}</td></tr>
              ))}</tbody></table>
          )}
        </Panel>
      </>}
    </div>
  );
}
