"""Metric definitions. Each base query returns one row per record (or per state, for snapshots) with:

    d     DATE     the day it belongs to
    v     DOUBLE   the value (1 for a record to be counted)
    and any of these dimensions, which decide the scopes it can be broken down by:
    grp   INTEGER  corporate group (parents.id)        -> scope "group"
    co    INTEGER  marketer company (companies.id)     -> scope "company"
    site  VARCHAR  manufacturing site (sites.site_key) -> scope "site"
    mols  VARCHAR  comma-separated molecule ids        -> scope "molecule"
    cat   VARCHAR  a category (classification, topic)  -> scope "category"
    st    VARCHAR  Indian state                        -> scope "state"
    seg   VARCHAR  therapeutic class                   -> scope "segment"
    uid   any      record id: counted once per day and key even when a row is repeated (several groups or molecules)

Every metric also gets the "market" scope (India as a whole, key "IN") unless market=False.

kind  "event":    dated records, recomputed in full every night (so a better link improves the whole history)
      "snapshot": today's state only, appended every night; history starts the day it was first recorded
day   how rows combine into one day's value: sum | avg | median | max | count_distinct (needs uid)
roll  how days combine into a week, month, quarter or year: sum (flows) | last (levels) | avg
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Metric:
    id: str
    label: str
    area: str
    unit: str
    sql: str
    sources: tuple[str, ...]           # tables read, for the licence class
    kind: str = "event"
    day: str = "sum"
    roll: str = "sum"
    market: bool = True
    note: str = ""
    dims: tuple[str, ...] = field(default=())    # filled in by the engine from the SQL


@dataclass(frozen=True)
class Derived:
    id: str
    label: str
    area: str
    unit: str
    num: str
    den: str
    scale: float = 100.0
    note: str = ""


# a US FDA record's site and group, through the linker's confident placements
def _placed(table: str, key: str) -> str:
    return f"""LEFT JOIN (SELECT src_key, arg_max(dst_id, confidence) AS site FROM entity_links
                          WHERE linker = 'site:records' AND src_table = '{table}' AND confidence >= 0.85 GROUP BY 1) pl ON pl.src_key = {key}
               LEFT JOIN sites ps ON ps.site_key = pl.site"""


INSP = f"""SELECT i.end_date AS d, 1.0 AS v, ps.parent_id AS grp, pl.site AS site, ps.state AS st,
                  CASE WHEN i.classification ILIKE '%official action%' THEN 'OAI' WHEN i.classification ILIKE '%voluntary action%' THEN 'VAI'
                       WHEN i.classification ILIKE '%no action%' THEN 'NAI' ELSE 'other' END AS cat
           FROM fda_inspections i {_placed('fda_inspections', 'i.inspection_id')} WHERE i.country = 'India'"""

NSQ = """SELECT try_strptime(n.alert_month || '-01', '%Y-%m-%d')::DATE AS d, 1.0 AS v, c.parent_id AS grp, n.company_id AS co,
                n.molecule_ids AS mols, n.category AS cat, n.id AS uid
         FROM reg_nsq n LEFT JOIN companies c ON c.id = n.company_id"""

ACTIVE = """FROM products p LEFT JOIN companies c ON c.id = p.company_id WHERE NOT coalesce(p.is_discontinued, false)"""

METRICS: list[Metric] = [
    # ---- US FDA
    Metric("fda.inspections", "US FDA inspections of Indian sites", "US FDA", "inspections", INSP, ("fda_inspections",),
           note="by end date; category = classification (OAI, VAI, NAI)"),
    Metric("fda.oai", "OAI inspections (Official Action Indicated)", "US FDA", "inspections",
           f"SELECT * FROM ({INSP}) WHERE cat = 'OAI'", ("fda_inspections",)),
    Metric("fda.citations", "Form 483 citations at Indian sites", "US FDA", "citations",
           f"""SELECT c.end_date AS d, 1.0 AS v, ps.parent_id AS grp, pl.site AS site, regexp_extract(c.act_cfr, '21 CFR (\\d+)', 1) AS cat
               FROM fda_citations c JOIN fda_inspections i ON i.inspection_id = c.inspection_id {_placed('fda_inspections', 'i.inspection_id')}
               WHERE i.country = 'India'""", ("fda_citations", "fda_inspections"), note="category = CFR part (211 = drug GMP)"),
    Metric("fda.actions", "US FDA warning letters and other compliance actions (India)", "US FDA", "actions",
           f"""SELECT a.action_date AS d, 1.0 AS v, ps.parent_id AS grp, pl.site AS site, a.action_type AS cat
               FROM fda_compliance_actions a {_placed('fda_compliance_actions', 'a.case_id')} WHERE a.country = 'India'""", ("fda_compliance_actions",)),
    Metric("fda.refusals", "US import refusals of Indian drug shipments", "US FDA", "shipments",
           f"""SELECT r.refusal_date AS d, 1.0 AS v, ps.parent_id AS grp, pl.site AS site, trim(split_part(r.charges, ',', 1)) AS cat
               FROM fda_import_refusals r {_placed('fda_import_refusals', "r.shipment_id || '|' || r.product_code")}""",
           ("fda_import_refusals",), note="category = first refusal charge code"),
    Metric("fda.import_alerts", "US FDA import alerts on Indian firms", "US FDA", "alerts",
           "SELECT issued_on AS d, 1.0 AS v, parent_id AS grp FROM usfda_actions WHERE kind = 'import_alert'", ("usfda_actions",)),
    Metric("fda.recalls", "US FDA recalls by Indian firms", "US FDA", "recalls",
           "SELECT issued_on AS d, 1.0 AS v, parent_id AS grp FROM usfda_actions WHERE kind = 'recall'", ("usfda_actions",)),
    # ---- Quality (India)
    Metric("nsq.failures", "Drug batches failing quality tests (NSQ and spurious)", "Quality", "batches", NSQ, ("reg_nsq",),
           day="count_distinct", note="monthly lists, dated to the 1st; category = NSQ or SPURIOUS"),
    Metric("nsq.spurious", "Spurious (counterfeit) batches", "Quality", "batches", f"SELECT * FROM ({NSQ}) WHERE cat = 'SPURIOUS'", ("reg_nsq",),
           day="count_distinct"),
    Metric("quality.debarments", "Firms debarred by state drug buyers", "Quality", "orders",
           "SELECT ordered_on AS d, 1.0 AS v, parent_id AS grp, company_id AS co, state AS st, molecule_ids AS mols FROM firm_debarments",
           ("firm_debarments",)),
    Metric("safety.pvpi_alerts", "PvPI drug-safety alerts", "Quality", "alerts",
           "SELECT issue_month AS d, 1.0 AS v, molecule_ids AS mols, sno AS uid FROM pvpi_alerts", ("pvpi_alerts",), day="count_distinct"),
    # ---- Regulators and pipeline
    Metric("cdsco.approvals", "CDSCO drug approvals", "Pipeline", "approvals",
           "SELECT approved_on AS d, 1.0 AS v, molecule_ids AS mols, approval_type AS cat, id AS uid FROM reg_approvals", ("reg_approvals",),
           day="count_distinct", note="category = approval type"),
    Metric("cdsco.sec_decisions", "Expert-committee (SEC) decisions", "Pipeline", "items",
           "SELECT meeting_date AS d, 1.0 AS v, parent_id AS grp, company_id AS co, molecule_ids AS mols, outcome AS cat, id AS uid FROM sec_items",
           ("sec_items",), day="count_distinct", note="category = outcome"),
    Metric("cdsco.bans", "Combinations prohibited (Gazette notifications)", "Pipeline", "combinations",
           "SELECT notified_on AS d, 1.0 AS v FROM reg_banned_fdc", ("reg_banned_fdc",)),
    Metric("cdsco.documents", "Regulator documents published", "Pipeline", "documents",
           "SELECT published_on AS d, 1.0 AS v, doc_type AS cat FROM reg_documents", ("reg_documents",), note="category = document type"),
    Metric("brands.new", "New brands registered (Rule 84AB registry)", "Pipeline", "brands",
           """SELECT b.first_seen AS d, 1.0 AS v, b.company_id AS co, c.parent_id AS grp FROM brand_first_seen b
              LEFT JOIN companies c ON c.id = b.company_id WHERE NOT b.baseline""", ("brand_first_seen",),
           note="since the registry was first captured (2026-10)"),
    Metric("launches.signals", "Launch signals (launch prices, new registrations)", "Pipeline", "signals",
           """SELECT l.dated_on AS d, 1.0 AS v, l.company_id AS co, c.parent_id AS grp, l.kind AS cat FROM launch_signals l
              LEFT JOIN companies c ON c.id = l.company_id WHERE l.confidence >= 0.85 AND l.kind <> 'cdci_record_date'""", ("launch_signals",)),
    Metric("trials.started", "Clinical trials with Indian sites, by start date", "Pipeline", "trials",
           "SELECT try_cast(start_date AS DATE) AS d, 1.0 AS v, parent_id AS grp, molecule_ids AS mols, phase AS cat, nct_id AS uid FROM trials",
           ("trials",), day="count_distinct", note="category = phase"),
    # ---- Prices
    Metric("nppa.launch_prices", "NPPA retail (launch) prices notified", "Prices", "prices",
           """SELECT r.notified_on AS d, 1.0 AS v, r.company_id AS co, c.parent_id AS grp, r.molecule_ids AS mols, r.kind AS cat, r.key AS uid
              FROM nppa_retail_prices r LEFT JOIN companies c ON c.id = r.company_id""", ("nppa_retail_prices",), day="count_distinct"),
    Metric("nppa.ceiling_entries", "NPPA ceiling prices in force, by year", "Prices", "entries",
           "SELECT make_date(year, 1, 1) AS d, 1.0 AS v, CAST(molecule_id AS VARCHAR) AS mols FROM nppa_ceiling_history WHERE year IS NOT NULL",
           ("nppa_ceiling_history",), note="yearly"),
    Metric("nppa.ceiling_price", "NPPA ceiling price (average per unit)", "Prices", "₹ per unit",
           "SELECT make_date(year, 1, 1) AS d, ceiling_price AS v, CAST(molecule_id AS VARCHAR) AS mols FROM nppa_ceiling_history WHERE year IS NOT NULL",
           ("nppa_ceiling_history",), day="avg", roll="avg", market=False, note="yearly; per molecule"),
    Metric("mfr.price_list_rows", "Manufacturer price-list entries, by effective date", "Prices", "entries",
           "SELECT effective_on AS d, 1.0 AS v, parent_id AS grp, company_id AS co FROM mfr_prices", ("mfr_prices",)),
    Metric("prices.median_mrp", "Median MRP observed", "Prices", "₹",
           """SELECT o.observed_on AS d, o.mrp AS v, p.therapeutic_class AS seg, c.parent_id AS grp,
                     (SELECT string_agg(molecule_id::VARCHAR, ',') FROM product_molecules pm WHERE pm.product_id = p.id) AS mols
              FROM price_observations o JOIN products p ON p.id = o.product_id LEFT JOIN companies c ON c.id = p.company_id
              WHERE o.mrp > 0""", ("price_observations", "products"), day="median", roll="avg",
           note="on the dates price sources were captured (catalog 2024-08, 1mg 2025-06, manufacturer lists)"),
    Metric("procurement.rates", "State tender rates in force, by start date", "Procurement", "rates",
           """SELECT r.valid_from AS d, 1.0 AS v, r.company_id AS co, c.parent_id AS grp, r.state AS st, r.molecule_ids AS mols, r.buyer AS cat
              FROM procurement_rates r LEFT JOIN companies c ON c.id = r.company_id""", ("procurement_rates",)),
    # ---- Global
    Metric("us.approvals", "US approvals for Indian groups (Orange Book products)", "Global", "products",
           """SELECT approval_date AS d, 1.0 AS v, parent_id AS grp, molecule_ids AS mols, app_type AS cat
              FROM us_orange_book WHERE parent_id IS NOT NULL""", ("us_orange_book",), note="category = application type (ANDA, NDA)"),
    Metric("us.patents_expiring", "US patents expiring (Orange Book)", "Global", "patents",
           "SELECT expires_on AS d, 1.0 AS v, molecule_ids AS mols FROM us_patents", ("us_patents",), note="includes future dates"),
    Metric("who.prequalified", "WHO prequalifications for Indian groups", "Global", "products",
           "SELECT prequalified_on AS d, 1.0 AS v, parent_id AS grp, molecule_ids AS mols, product_type AS cat FROM who_pq", ("who_pq",)),
    Metric("ema.authorisations", "EMA marketing authorisations", "Global", "medicines",
           """SELECT try_strptime(marketing_authorisation_date, '%d/%m/%Y')::DATE AS d, 1.0 AS v, CAST(parent_id AS INTEGER) AS grp,
                     molecule_ids AS mols, category AS cat FROM ema_medicines""", ("ema_medicines",)),
    # ---- Markets and results
    Metric("mkt.close", "Share price (close)", "Markets", "₹",
           "SELECT q.d, q.close AS v, p.id AS grp FROM quote_history q JOIN parents p ON p.ticker || '.NS' = q.ticker",
           ("quote_history",), day="avg", roll="last", market=False),
    Metric("mkt.cap", "Listed pharma market cap (at today's share counts)", "Markets", "₹ crore",
           """SELECT q.d, q.close * (t.market_cap / nullif(t.price, 0)) / 1e7 AS v, p.id AS grp
              FROM quote_history q JOIN quotes t ON t.ticker = q.ticker JOIN parents p ON p.ticker || '.NS' = q.ticker""",
           ("quote_history", "quotes"), roll="last", note="past values use today's share count, so splits and issues are approximate"),
    Metric("results.revenue", "Quarterly revenue (consolidated)", "Markets", "₹ crore",
           """SELECT period_end AS d, revenue AS v, parent_id AS grp FROM fin_results
              WHERE consolidated AND date_diff('day', period_start, period_end) < 100""", ("fin_results",), roll="sum"),
    Metric("results.net_profit", "Quarterly net profit (consolidated)", "Markets", "₹ crore",
           """SELECT period_end AS d, net_profit AS v, parent_id AS grp FROM fin_results
              WHERE consolidated AND date_diff('day', period_start, period_end) < 100""", ("fin_results",), roll="sum"),
    # ---- News and disclosures
    Metric("news.articles", "News articles", "News", "articles",
           """SELECT n.published_at::DATE AS d, 1.0 AS v, n.topic AS cat, n.molecule_ids AS mols, n.id AS uid,
                     TRY_CAST(nullif(trim(g.x), '') AS INTEGER) AS grp
              FROM news n LEFT JOIN LATERAL (SELECT unnest(string_split(coalesce(n.parent_ids, ''), ',')) AS x) g ON TRUE""",
           ("news",), day="count_distinct", note="category = topic"),
    Metric("corp.announcements", "NSE company announcements", "News", "announcements",
           "SELECT announced_at::DATE AS d, 1.0 AS v, parent_id AS grp, topic AS cat, seq_id AS uid FROM corp_announcements",
           ("corp_announcements",), day="count_distinct", note="category = topic"),
    Metric("signals.events", "Events raised on the tape", "News", "events",
           "SELECT ts::DATE AS d, 1.0 AS v, kind AS cat, id AS uid FROM events", ("events",), day="count_distinct", note="category = kind"),
    # ---- The system
    Metric("sys.rows_new", "New rows collected", "System", "rows",
           "SELECT finished_at::DATE AS d, coalesce(rows_new, 0) AS v, connector AS cat FROM connector_runs", ("connector_runs",),
           note="category = job"),
    Metric("sys.runs", "Job runs", "System", "runs", "SELECT finished_at::DATE AS d, 1.0 AS v, connector AS cat FROM connector_runs", ("connector_runs",)),
    Metric("sys.failures", "Failed job runs", "System", "runs",
           "SELECT finished_at::DATE AS d, 1.0 AS v, connector AS cat FROM connector_runs WHERE status <> 'ok'", ("connector_runs",)),
    Metric("sys.links", "Entity links held, by linker", "System", "links",
           "SELECT finished_at::DATE AS d, links AS v, linker AS cat FROM linker_runs", ("linker_runs",), day="max", roll="last",
           market=False, note="category = linker"),
    # ---- Snapshots: today's state, appended nightly
    Metric("catalog.active_skus", "Active SKUs in the catalog", "Market structure", "SKUs",
           f"SELECT current_date AS d, 1.0 AS v, c.parent_id AS grp, p.company_id AS co, p.therapeutic_class AS seg {ACTIVE}",
           ("products",), kind="snapshot", roll="last"),
    Metric("catalog.banned_skus", "Active SKUs matching a prohibited combination", "Market structure", "SKUs",
           f"SELECT current_date AS d, 1.0 AS v, c.parent_id AS grp, p.company_id AS co, p.therapeutic_class AS seg {ACTIVE} AND p.ban_level = 'exact'",
           ("products",), kind="snapshot", roll="last"),
    Metric("catalog.median_mrp", "Median MRP of active SKUs", "Market structure", "₹",
           f"SELECT current_date AS d, p.mrp AS v, c.parent_id AS grp, p.therapeutic_class AS seg {ACTIVE} AND p.mrp > 0",
           ("products",), kind="snapshot", day="median", roll="avg"),
    Metric("catalog.marketers", "Marketers with active SKUs", "Market structure", "companies",
           f"SELECT current_date AS d, 1.0 AS v, p.therapeutic_class AS seg, p.company_id AS uid {ACTIVE}",
           ("products",), kind="snapshot", day="count_distinct", roll="last"),
    Metric("share.value", "Estimated value share of the market", "Market structure", "%",
           """SELECT current_date AS d, 100 * sum(w) / sum(sum(w)) OVER () AS v, owner_id AS grp FROM segment_share
              WHERE segment_type = 'class' AND owner_type = 'parent' GROUP BY owner_id""", ("segment_share",),
           kind="snapshot", roll="last", market=False, note="weighted by price and availability (METHODOLOGY.md)"),
    Metric("share.hhi", "Concentration (HHI) by therapeutic class", "Market structure", "HHI",
           "SELECT current_date AS d, hhi AS v, segment AS seg FROM segment_stats WHERE segment_type = 'class'", ("segment_stats",),
           kind="snapshot", day="avg", roll="last", market=False),
    Metric("risk.high_plants", "Plants rated high risk (US FDA, next 12 months)", "US FDA", "plants",
           "SELECT current_date AS d, 1.0 AS v, s.parent_id AS grp, s.state AS st FROM site_risk r JOIN sites s ON s.site_key = r.site_key WHERE r.tier = 'high'",
           ("site_risk",), kind="snapshot", roll="last"),
    Metric("risk.score", "Plant risk score (chance of OAI or action in 12 months)", "US FDA", "%",
           "SELECT current_date AS d, 100 * r.score AS v, s.parent_id AS grp, r.site_key AS site FROM site_risk r JOIN sites s ON s.site_key = r.site_key",
           ("site_risk",), kind="snapshot", day="avg", roll="last"),
    Metric("sys.table_rows", "Rows held, by table", "System", "rows",
           """SELECT current_date AS d, estimated_size::DOUBLE AS v, table_name AS cat FROM duckdb_tables()
              WHERE database_name = current_database() AND NOT temporary""", (), kind="snapshot", roll="last", note="category = table"),
]

DERIVED: list[Derived] = [
    Derived("fda.oai_rate", "OAI rate (share of inspections classified OAI)", "US FDA", "%", "fda.oai", "fda.inspections"),
    Derived("nsq.spurious_share", "Spurious share of failed batches", "Quality", "%", "nsq.spurious", "nsq.failures"),
    Derived("results.margin", "Net margin", "Markets", "%", "results.net_profit", "results.revenue"),
    Derived("sys.failure_rate", "Job failure rate", "System", "%", "sys.failures", "sys.runs"),
]

# screener values, written by history.py from the live screener rows (one snapshot metric per column, scope group)
SCREENER = {"price": ("Share price", "₹"), "market_cap": ("Market cap", "₹"), "pe": ("P/E", "x"), "chg_1y": ("1-year return", "%"),
            "nsq_12m": ("Failed batches, last 12 months", "batches"), "fda_alerts_2y": ("US import alerts, last 2 years", "alerts"),
            "plant_oai_2y": ("Plant OAI inspections, last 2 years", "inspections"), "plant_wl_2y": ("Plant warning letters, last 2 years", "letters"),
            "plant_refusals_1y": ("Plant import refusals, last 12 months", "shipments"), "risk": ("Red-flag score", "points"),
            "dpco_share": ("Share of SKUs under price control", "%")}
