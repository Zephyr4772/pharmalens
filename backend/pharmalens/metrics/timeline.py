"""One dated feed of everything that happened, built from the dated tables (the events table only starts in
2026-10). Each source query returns: d, kind, title, detail, severity, url, grp, co, site, mols."""
from datetime import date

import pandas as pd

from .defs import _placed

KINDS: dict[str, tuple[str, str]] = {
    # kind: (label, SQL)
    "fda_inspection": ("US FDA inspection", f"""
        SELECT i.end_date AS d, i.firm || ', ' || coalesce(i.city, '') AS title, i.classification AS detail,
               CASE WHEN i.classification ILIKE '%official action%' THEN 'high' WHEN i.classification ILIKE '%voluntary%' THEN 'medium' ELSE 'low' END AS severity,
               NULL AS url, ps.parent_id AS grp, NULL::INTEGER AS co, pl.site AS site, NULL AS mols
        FROM fda_inspections i {_placed('fda_inspections', 'i.inspection_id')} WHERE i.country = 'India'"""),
    "fda_action": ("US FDA warning letter / action", f"""
        SELECT a.action_date, a.firm || ', ' || coalesce(a.city, ''), a.action_type, 'high', NULL, ps.parent_id, NULL::INTEGER, pl.site, NULL
        FROM fda_compliance_actions a {_placed('fda_compliance_actions', 'a.case_id')} WHERE a.country = 'India'"""),
    "fda_refusal": ("US import refusal", f"""
        SELECT r.refusal_date, r.firm, coalesce(r.product, '') || ' · ' || coalesce(r.charges, ''), 'low', NULL, ps.parent_id, NULL::INTEGER, pl.site, NULL
        FROM fda_import_refusals r {_placed('fda_import_refusals', "r.shipment_id || '|' || r.product_code")}"""),
    "fda_alert_recall": ("US import alert / recall", """
        SELECT issued_on, firm, kind || ': ' || coalesce(subject, ''), CASE WHEN kind = 'import_alert' THEN 'high' ELSE 'medium' END, url,
               parent_id, NULL::INTEGER, NULL, NULL FROM usfda_actions"""),
    "nsq": ("Failed quality test (NSQ / spurious)", """
        SELECT try_strptime(n.alert_month || '-01', '%Y-%m-%d')::DATE, n.product_text, coalesce(n.manufacturer, '') || ' · batch ' || coalesce(n.batch_no, '')
               || ' · ' || coalesce(n.reason, ''), CASE WHEN n.category = 'SPURIOUS' THEN 'high' ELSE 'medium' END, n.source_url,
               c.parent_id, n.company_id, NULL, n.molecule_ids
        FROM reg_nsq n LEFT JOIN companies c ON c.id = n.company_id"""),
    "approval": ("CDSCO approval", """
        SELECT approved_on, drug_text, coalesce(approval_type, '') || ' · ' || coalesce(applicant, ''), 'low', source_url, NULL::INTEGER, NULL::INTEGER, NULL, molecule_ids
        FROM reg_approvals"""),
    "sec": ("Expert-committee decision", """
        SELECT meeting_date, drug_text, coalesce(outcome, '') || ' · ' || coalesce(firm, ''), CASE WHEN outcome = 'not_recommended' THEN 'medium' ELSE 'low' END,
               source_url, parent_id, company_id, NULL, molecule_ids FROM sec_items"""),
    "ban": ("Combination prohibited", """
        SELECT notified_on, combo_text, notification, 'high', source_url, NULL::INTEGER, NULL::INTEGER, NULL, NULL FROM reg_banned_fdc"""),
    "launch_price": ("NPPA launch price", """
        SELECT r.notified_on, r.formulation, coalesce(r.marketer, r.manufacturer, '') || ' · ₹' || coalesce(CAST(r.price AS VARCHAR), '?') || ' ' || coalesce(r.unit, ''),
               'low', r.doc_url, c.parent_id, r.company_id, NULL, r.molecule_ids
        FROM nppa_retail_prices r LEFT JOIN companies c ON c.id = r.company_id"""),
    "results": ("Quarterly results", """
        SELECT period_end, symbol || ' results', 'revenue ₹' || round(revenue, 0) || ' cr · net profit ₹' || round(net_profit, 0) || ' cr', 'low', source_url,
               parent_id, NULL::INTEGER, NULL, NULL FROM fin_results WHERE consolidated AND date_diff('day', period_start, period_end) < 100"""),
    "disclosure": ("Company disclosure", """
        SELECT announced_at::DATE, symbol || ': ' || replace(topic, '_', ' '), left(text, 300), CASE WHEN topic IN ('regulatory_action', 'credit') THEN 'medium' ELSE 'low' END,
               attachment, parent_id, NULL::INTEGER, NULL, NULL FROM corp_announcements
        WHERE topic IN ('regulatory_action', 'litigation', 'mgmt_exit', 'credit')"""),
    "debarment": ("Debarred by a state buyer", """
        SELECT ordered_on, firm, coalesce(state, '') || ' · ' || coalesce(reason, ''), 'medium', document_url, parent_id, company_id, NULL, molecule_ids
        FROM firm_debarments"""),
    "safety_alert": ("PvPI drug-safety alert", """
        SELECT issue_month, drug_text, reaction, 'medium', source_url, NULL::INTEGER, NULL::INTEGER, NULL, molecule_ids FROM pvpi_alerts"""),
    "us_approval": ("US approval (Orange Book)", """
        SELECT approval_date, brand || ' (' || coalesce(app_type, '') || ')', applicant || ' · ' || coalesce(ingredients, ''), 'low', NULL,
               parent_id, NULL::INTEGER, NULL, molecule_ids FROM us_orange_book WHERE parent_id IS NOT NULL"""),
}
DEFAULT_KINDS = [k for k in KINDS if k not in ("fda_refusal", "us_approval", "approval", "launch_price")]   # the busiest are opt-in


def events(cur, scope: str = "market", key: str | None = None, start: date | None = None, end: date | None = None,
           kinds: list[str] | None = None, limit: int = 500) -> pd.DataFrame:
    kinds = [k for k in (kinds or DEFAULT_KINDS) if k in KINDS]
    if not kinds:
        return pd.DataFrame()
    union = " UNION ALL ".join(f"SELECT '{k}' AS kind, * FROM ({KINDS[k][1]})" for k in kinds)
    sql = f"""SELECT * FROM (SELECT kind, d, title, detail, severity, url, grp, co, site, mols FROM (
                {union}) AS t(kind, d, title, detail, severity, url, grp, co, site, mols)) WHERE d IS NOT NULL"""
    args: list = []
    if scope == "group" and key:
        sql += " AND CAST(grp AS VARCHAR) = ?"; args.append(key)
    elif scope == "company" and key:
        sql += " AND CAST(co AS VARCHAR) = ?"; args.append(key)
    elif scope == "site" and key:
        sql += " AND site = ?"; args.append(key)
    elif scope == "molecule" and key:
        sql += " AND list_contains(string_split(coalesce(mols, ''), ','), ?)"; args.append(key)
    if start:
        sql += " AND d >= ?"; args.append(start)
    if end:
        sql += " AND d <= ?"; args.append(end)
    sql += f" ORDER BY d DESC LIMIT {int(limit)}"
    return cur.execute(sql, args).df()
