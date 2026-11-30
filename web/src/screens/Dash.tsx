import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { get, send, type Row } from "../lib/api";
import { Empty, Loading } from "../components/ui";
import { Legend, TimeChart } from "../components/TimeChart";

// Your dashboard: the TRENDS views you pinned, each as a live chart.
function yearsAgo(y: number) { const d = new Date(); d.setFullYear(d.getFullYear() - y); return d.toISOString().slice(0, 10); }
const PERIOD_YEARS: Record<string, number> = { "1Y": 1, "3Y": 3, "5Y": 5, "10Y": 10 };

function Card({ item, onRemove }: { item: Row; onRemove: () => void }) {
  const p = new URLSearchParams(item.params);
  const period = p.get("period") || "5Y";
  const from = p.get("from") || (PERIOD_YEARS[period] ? yearsAgo(PERIOD_YEARS[period]) : "");
  const rollup = p.get("rollup") || (period === "1Y" ? "month" : period === "All" || period === "10Y" ? "year" : "quarter");
  const q = useQuery({
    queryKey: ["series", p.get("metric"), p.get("scope") || "market", p.get("keys") || "", from, p.get("to") || "", rollup],
    queryFn: () => get("/metrics/series", { metric: p.get("metric"), scope: p.get("scope") || "market", keys: p.get("keys") || "", from, to: p.get("to") || "", rollup }),
  });
  const m = q.data?.metric;
  const kind = (p.get("chart") as "line" | "bar") || (m?.roll === "sum" ? "bar" : "line");
  return (
    <section className="panel dash-card">
      <div className="panel-head"><span>{item.title}</span>
        <span className="panel-right"><Link to={`/trends?${item.params}`}>open ›</Link> <button onClick={onRemove} title="unpin">✕</button></span></div>
      <div className="panel-body">
        {q.isLoading ? <Loading /> : q.error ? <div className="err">⚠ {String((q.error as Error).message).slice(0, 120)}</div> : <>
          <TimeChart series={q.data.series} kind={kind} unit={m?.unit} rollup={rollup} height={170} />
          <Legend series={q.data.series} />
        </>}
      </div>
    </section>
  );
}

export default function Dash() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["dashboard"], queryFn: () => get<{ data: Row[]; signed_in: boolean }>("/dashboard") });
  const rm = useMutation({ mutationFn: (id: number) => send("DELETE", `/dashboard/${id}`), onSettled: () => qc.invalidateQueries({ queryKey: ["dashboard"] }) });
  if (q.isLoading) return <Loading />;
  if (!q.data?.signed_in) return <Empty>Sign in through Tailscale to keep a dashboard.</Empty>;
  if (!q.data.data.length) return <Empty>Nothing pinned yet. Open <Link to="/trends">TRENDS</Link>, set up a chart and press PIN.</Empty>;
  return <div className="dash-grid">{q.data.data.map((it: Row) => <Card key={it.id} item={it} onRemove={() => rm.mutate(it.id)} />)}</div>;
}
