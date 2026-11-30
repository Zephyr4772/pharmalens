import { useQuery } from "@tanstack/react-query";
import { get, type Row } from "../lib/api";
import { Csv, Loading, Panel } from "./ui";

// Supplier due diligence for one manufacturer: each check red / amber / green with its evidence, and the verdict.
const BADGE: Record<string, string> = { red: "b-down", amber: "b-warn", green: "b-up", info: "b-mute" };
const VERDICT: Record<string, string> = { red: "Adverse findings", amber: "Points to review", green: "Nothing adverse found" };

export function DiligencePanel({ maker }: { maker: string }) {
  const q = useQuery({ queryKey: ["diligence", maker], queryFn: () => get("/diligence", { maker }) });
  if (q.isLoading) return <Loading what="checking" />;
  if (q.error || !q.data?.checks) return null;
  const d = q.data;
  return (
    <Panel title="Supplier due diligence" sub={`${d.sites} plant(s) · as of ${d.asof} · ${d.note}`} className="diligence" style={{ scrollMarginTop: 10 }}
      right={<Csv href={`/api/v1/diligence?maker=${encodeURIComponent(maker)}&format=csv`} />}>
      <div id="diligence" style={{ marginBottom: 6 }}>
        <span className={`badge ${BADGE[d.verdict]}`} style={{ fontSize: 12 }}>{VERDICT[d.verdict] ?? d.verdict}</span>
      </div>
      <table className="tt"><tbody>{d.checks.map((c: Row, i: number) => (
        <tr key={i}><td>{c.area}</td><td><span className={`badge ${BADGE[c.level]}`}>{c.level === "info" ? "INFO" : c.level.toUpperCase()}</span></td>
          <td>{c.finding}</td><td className="mut">{c.evidence}</td></tr>
      ))}</tbody></table>
    </Panel>
  );
}
