import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation } from "react-router-dom";
import { day, get, num, type Row } from "../lib/api";
import { Empty, ErrorBox, Kpi, Loading, Panel, Tabs, ReportLink } from "../components/ui";
import { Inferred, Plants, useShowInferred } from "../components/Linked";
import { trendsHref } from "./Trends";

const TIER_BADGE: Record<string, string> = { high: "b-down", elevated: "b-warn", typical: "b-mute" };
const yrs = (v: number) => (v >= 10 ? "none on record" : v < 1 ? `${Math.round(v * 12)} months ago` : `${v.toFixed(1)} years ago`);

// The plant risk score (site_risk): rank, tier, the hit rate the tier showed in testing, and the record behind it.
function RiskPanel({ r }: { r: Row }) {
  const f = r.facts ?? {};
  const rank = Math.max(1, Math.round(r.pct * r.scored));
  return (
    <Panel title="US FDA risk, next 12 months" sub={`model ${r.model}, scored ${r.asof}; retrained weekly on every known outcome`}>
      <div style={{ display: "flex", gap: 18, alignItems: "baseline", flexWrap: "wrap" }}>
        <span className={`badge ${TIER_BADGE[r.tier] ?? "b-mute"}`} style={{ fontSize: 12 }}>{String(r.tier).toUpperCase()}</span>
        <span>rank <b>{rank}</b> of {r.scored} Indian plants with an FDA record (top {Math.max(1, Math.round(r.pct * 100))}%)</span>
        <span className="muted">in testing (2022–2025), {r.tier_hit_rate} of plants in this tier got an OAI inspection or warning letter within a year; overall about 4%</span>
      </div>
      <div className="faint" style={{ marginTop: 6 }}>
        Based on: last OAI {yrs(f.yrs_since_oai)}, last compliance action {yrs(f.yrs_since_action)}, last inspection {yrs(f.yrs_since_insp)};
        {" "}{f.insp_5y} inspections in 5 years ({f.oai_5y} OAI, {f.vai_5y} VAI); {f.cites_3y} Form 483 citations and {f.refusals_3y} refused shipments in 3 years.
        {" "}A ranking from public records, not a prediction about any specific inspection.
      </div>
    </Panel>
  );
}

// One plant of one firm (plant stage 2): every record that carries its address.
export default function SiteDetail() {
  const key = decodeURIComponent(useLocation().pathname.replace(/^\/st\//, ""));
  const q = useQuery({ queryKey: ["site", key], queryFn: () => get(`/sites/${encodeURIComponent(key)}`) });
  const [tab, setTab] = useState("nsq");
  const { toggle, keep } = useShowInferred();
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox e={q.error} />;
  const s = q.data;
  const where = s.kind === "pin" ? `PIN ${s.pin}` : s.kind === "district" ? `${key.split("|")[1].replace(":", " · ")} (district-level: no PIN in the records)` : `${s.country}`;
  return (
    <div className="stack">
      <div className="detail-head">
        <span className="badge b-mute">SITE</span>
        <span className="detail-title">{s.maker_name}</span>
        <span className="amb">{where}</span>
        {s.state && <span className="muted">{s.state}</span>}
        {s.units && <span className="faint">{s.units}</span>}
        <Link to={`/mk/${encodeURIComponent(s.maker_key)}`}>firm profile ›</Link>
        <Link to={`/mk/${encodeURIComponent(s.maker_key)}#diligence`}>due diligence ›</Link>
        <ReportLink scope="site" k={key} />
        {s.company && <span>company <Link to={`/co/${s.company_slug}`}>{s.company}</Link></span>}
        {s.parent && <span>group <Link to={`/g/${s.parent_slug}`}>{s.parent}</Link></span>}
      </div>
      <div className="faint" title="the most frequent address text for this site">{s.address}</div>
      <div className="kpis">
        <Kpi label="Approvals naming this site" value={num(s.approvals.length)} />
        <Kpi label="NSQ / spurious batches" value={num(s.nsq.length)} tone={s.nsq.length ? "down" : undefined} />
        <Kpi label="US FDA actions" history={trendsHref("fda.actions", "site", [key], "All")} value={num(s.usfda.length)} tone={s.usfda.length ? "down" : undefined} />
        <Kpi label="Debarments" value={num(s.debarments.length)} tone={s.debarments.length ? "down" : undefined} />
        <Kpi label="US FDA inspections" history={trendsHref("fda.inspections", "site", [key], "All")} value={num(s.inspections?.length ?? 0)} sub={s.inspections?.[0] ? `last ${s.inspections[0].end_date}: ${s.inspections[0].classification}` : "none loaded"}
          tone={s.inspections?.some((i: Row) => /official/i.test(i.classification)) ? "down" : undefined} />
      </div>
      {s.risk && <RiskPanel r={s.risk} />}
      <Panel title="Records at this site" sub="matched on the address (PIN code); without a PIN, on the firm's locality words; hover ⓘ for the method"
        right={<div style={{ display: "flex", gap: 10 }}>{toggle}<Tabs value={tab} onChange={setTab} tabs={[["nsq", `NSQ ${s.nsq.length}`], ["fda", `US FDA ${s.usfda.length}`],
          ["appr", `approvals ${s.approvals.length}`], ["debar", `debarments ${s.debarments.length}`]]} /></div>}>
        {tab === "nsq" && (keep(s.nsq).length ? <table className="tt"><tbody>{keep(s.nsq).map((n: Row, i: number) => <tr key={i}><td>{n.alert_month}</td>
          <td><span className={`badge ${n.category === "SPURIOUS" ? "b-down" : "b-warn"}`}>{n.category}</span></td><td title={n.product_text}>{n.product_text}</td>
          <td className="amb">{n.batch_no}</td><td className="mut" title={n.reason}>{n.reason}</td><td><Inferred r={n} /></td></tr>)}</tbody></table> : <Empty>none</Empty>)}
        {tab === "fda" && (keep(s.usfda).length ? <table className="tt"><tbody>{keep(s.usfda).map((a: Row, i: number) => <tr key={i}><td>{day(a.issued_on)}</td>
          <td>{a.kind}</td><td className="mut" title={a.subject}>{a.subject}</td><td><Inferred r={a} /></td></tr>)}</tbody></table> : <Empty>none</Empty>)}
        {tab === "appr" && (keep(s.approvals).length ? <table className="tt"><tbody>{keep(s.approvals).map((a: Row, i: number) => <tr key={i}><td>{day(a.approved_on)}</td>
          <td title={a.drug_text}>{a.drug_text}</td><td className="mut">{a.applicant}</td><td><Inferred r={a} /></td></tr>)}</tbody></table> : <Empty>none</Empty>)}
        {tab === "debar" && (keep(s.debarments).length ? <table className="tt"><tbody>{keep(s.debarments).map((d: Row, i: number) => <tr key={i}><td>{d.state}</td>
          <td title={d.drug_text}>{d.drug_text}</td><td className="mut">{d.reason}</td><td>{day(d.ordered_on)}</td><td><Inferred r={d} /></td></tr>)}</tbody></table> : <Empty>none</Empty>)}
      </Panel>
      {s.inspections?.length > 0 && (
        <Panel title="US FDA inspections" sub="FDA Data Dashboard: classification of each inspection; citations are Form 483 observations">
          <table className="tt"><thead><tr><th>Ended</th><th>Classification</th><th>Project</th><th>FEI</th><th className="num">483 citations</th><th /></tr></thead><tbody>
            {s.inspections.map((i: Row) => <tr key={i.inspection_id}><td>{day(i.end_date)}</td>
              <td><span className={`badge ${/official/i.test(i.classification) ? "b-down" : /voluntary/i.test(i.classification) ? "b-warn" : "b-up"}`}>{i.classification}</span></td>
              <td className="mut">{i.project_area}</td><td className="faint">{i.fei}</td><td className="num">{i.citations || ""}</td><td><Inferred r={i} /></td></tr>)}</tbody></table>
          {s.citations?.length > 0 && <table className="tt" style={{ marginTop: 8 }}><tbody>{s.citations.map((c: Row, j: number) => <tr key={j}>
            <td>{day(c.end_date)}</td><td className="amb">{c.act_cfr}</td><td title={c.long_desc}>{c.short_desc}</td></tr>)}</tbody></table>}
        </Panel>
      )}
      {(s.compliance?.length > 0 || s.refusals?.length > 0) && (
        <Panel title="US FDA warning letters and import refusals" sub="FDA Data Dashboard: compliance actions against this plant's FEI or firm, and refused drug shipments from it; charges are FDA refusal codes">
          {keep(s.compliance ?? []).length > 0 && <table className="tt"><tbody>{keep(s.compliance).map((a: Row) => <tr key={a.case_id}><td>{day(a.action_date)}</td>
            <td><span className="badge b-down">{a.action_type}</span></td><td className="mut">{a.center}</td><td className="faint">{a.fei}</td><td><Inferred r={a} /></td></tr>)}</tbody></table>}
          {keep(s.refusals ?? []).length > 0 && <table className="tt" style={{ marginTop: 8 }}><thead><tr><th>Refused</th><th>Product</th><th>Charges</th><th>FDA sample</th><th /></tr></thead>
            <tbody>{keep(s.refusals).map((r: Row, j: number) => <tr key={j}><td>{day(r.refusal_date)}</td><td title={r.product_code}>{r.product}</td>
              <td className="amb">{r.charges}</td><td className="mut">{r.fda_sample}</td><td><Inferred r={r} /></td></tr>)}</tbody></table>}
        </Panel>
      )}
      <Plants rows={s.other_sites} title="Other sites of this firm" />
    </div>
  );
}
