"""Supplier due diligence for a manufacturer (makers.maker_key): checks a buyer or quality team runs before qualifying
a supplier, each red / amber / green with its evidence, and an overall verdict (the worst check).

Only high-confidence links (>= 0.85) count. "info" checks say what is known but do not change the verdict.
A clean scorecard means nothing adverse was found in these public records, not that the supplier is good.
"""
from datetime import date

from . import db
from .linking.store import HIGH

ORDER = {"red": 3, "amber": 2, "green": 1, "info": 0}


def _one(cur, sql: str, args: list):
    try:
        return cur.execute(sql, args).fetchone()
    except Exception:  # noqa: BLE001 — a feed not loaded yet
        return None


def check(cur, key: str, today: date | None = None) -> dict:
    today = today or date.today()
    maker = db.one(cur, "SELECT maker_key, name, country, company_id, parent_id FROM makers WHERE maker_key = ?", [key])
    if not maker:
        return {}
    sites = [r[0] for r in cur.execute("SELECT site_key FROM sites WHERE maker_key = ?", [key]).fetchall()]
    sph = ",".join("?" * len(sites)) or "NULL"
    out = []

    def add(area, level, finding, evidence=""):
        out.append({"area": area, "level": level, "finding": finding, "evidence": evidence})

    # Indian quality: failed and spurious batches attributed to this maker, last 24 months
    r = _one(cur, f"""SELECT count(*) FILTER (WHERE n.category = 'NSQ'), count(*) FILTER (WHERE n.category = 'SPURIOUS'), max(n.alert_month)
                      FROM entity_links l JOIN reg_nsq n ON CAST(n.id AS VARCHAR) = l.src_key
                      WHERE l.linker LIKE 'maker:%' AND l.src_table = 'reg_nsq' AND l.dst_id = ? AND l.confidence >= {HIGH}
                        AND n.alert_month >= strftime(? - INTERVAL 2 YEAR, '%Y-%m')""", [key, today]) or (0, 0, None)
    nsq, spur, last = r
    if spur:
        add("Quality (India)", "red", f"{spur} spurious batch(es) bearing its name in 24 months", f"last listing {last}")
    elif nsq >= 5:
        add("Quality (India)", "red", f"{nsq} batches failed quality tests in 24 months", f"last listing {last}")
    elif nsq:
        add("Quality (India)", "amber", f"{nsq} batch(es) failed quality tests in 24 months", f"last listing {last}")
    else:
        add("Quality (India)", "green", "No failed or spurious batches in 24 months", "CDSCO monthly lists")

    # state debarments
    r = _one(cur, f"""SELECT count(*), max(d.ordered_on), max(d.ordered_on + to_days(CAST(coalesce(d.years, 3) * 365 AS INTEGER)))
                      FROM entity_links l JOIN firm_debarments d ON d.dedupe_key = l.src_key
                      WHERE l.linker LIKE 'maker:%' AND l.src_table = 'firm_debarments' AND l.dst_id = ? AND l.confidence >= {HIGH}""", [key]) or (0, None, None)
    n, last, until = r
    if n and until and until >= today:
        add("Debarment", "red", f"Debarred by a state drug buyer ({n} order(s)), in force until about {until}", f"last order {last}")
    elif n:
        add("Debarment", "amber", f"{n} past debarment order(s) by state drug buyers", f"last order {last}")
    else:
        add("Debarment", "green", "No debarment by state drug buyers on record", "Rajasthan, Tamil Nadu, Haryana, Uttar Pradesh")

    # US FDA at its plants
    if sites:
        r = _one(cur, f"""SELECT count(*), count(*) FILTER (WHERE i.classification ILIKE '%official action%' AND i.end_date >= ? - INTERVAL 2 YEAR),
                                 count(*) FILTER (WHERE i.classification ILIKE '%voluntary action%' AND i.end_date >= ? - INTERVAL 2 YEAR),
                                 max(i.end_date), arg_max(i.classification, i.end_date)
                          FROM entity_links l JOIN fda_inspections i ON i.inspection_id = l.src_key
                          WHERE l.linker = 'site:records' AND l.src_table = 'fda_inspections' AND l.confidence >= {HIGH} AND l.dst_id IN ({sph})""",
                 [today, today, *sites]) or (0, 0, 0, None, None)
        total, oai, vai, last, last_cls = r
        if oai:
            add("US FDA inspections", "red", f"{oai} OAI (Official Action Indicated) inspection(s) in 24 months", f"last {last}: {last_cls}")
        elif vai:
            add("US FDA inspections", "amber", f"{vai} VAI inspection(s) in 24 months (observations, no official action)", f"last {last}: {last_cls}")
        elif total:
            add("US FDA inspections", "green", f"{total} inspection(s) on record, none OAI or VAI in 24 months", f"last {last}: {last_cls}")
        else:
            add("US FDA inspections", "info", "No US FDA inspection on record for its plants", "")
        r = _one(cur, f"""SELECT count(*), max(a.action_date) FROM entity_links l JOIN fda_compliance_actions a ON a.case_id = l.src_key
                          WHERE l.linker = 'site:records' AND l.src_table = 'fda_compliance_actions' AND l.confidence >= {HIGH}
                            AND l.dst_id IN ({sph}) AND a.action_date >= ? - INTERVAL 3 YEAR""", [*sites, today]) or (0, None)
        add("US FDA warning letters", "red" if r[0] else "green",
            f"{r[0]} warning letter(s) or other compliance action(s) in 3 years" if r[0] else "No warning letter or compliance action in 3 years",
            f"last {r[1]}" if r[1] else "")
        r = _one(cur, f"""SELECT count(*) FROM entity_links l JOIN fda_import_refusals f ON f.shipment_id || '|' || f.product_code = l.src_key
                          WHERE l.linker = 'site:records' AND l.src_table = 'fda_import_refusals' AND l.confidence >= {HIGH}
                            AND l.dst_id IN ({sph}) AND f.refusal_date >= ? - INTERVAL 1 YEAR""", [*sites, today]) or (0,)
        add("US import refusals", "amber" if r[0] >= 10 else "green" if r[0] == 0 else "info",
            f"{r[0]} shipment(s) refused at the US border in 12 months", "")
        r = _one(cur, f"SELECT count(*) FILTER (WHERE tier = 'high'), count(*) FILTER (WHERE tier = 'elevated'), max(score) FROM site_risk WHERE site_key IN ({sph})", sites)
        if r and (r[0] or r[1]):
            add("Plant risk score", "red" if r[0] else "amber",
                f"{r[0]} plant(s) rated high and {r[1]} elevated for an OAI or warning letter in 12 months", f"highest modelled chance {round(100 * (r[2] or 0))}%")
        elif r and r[2] is not None:
            add("Plant risk score", "green", "Its plants are in the typical risk tier", "")
    else:
        add("Plants", "info", "No manufacturing site identified for this firm", "")

    # US import alert (firm level)
    r = _one(cur, f"""SELECT count(*), max(u.issued_on) FROM entity_links l JOIN usfda_actions u ON CAST(u.id AS VARCHAR) = l.src_key
                      WHERE l.linker LIKE 'maker:%' AND l.src_table = 'usfda_actions' AND l.dst_id = ? AND l.confidence >= {HIGH}
                        AND u.kind = 'import_alert'""", [key]) or (0, None)
    add("US import alert", "red" if r[0] else "green", f"On US FDA import alert ({r[0]} listing(s))" if r[0] else "Not on a US FDA import alert",
        f"last {r[1]}" if r[1] else "Import Alert 66-40")

    # reassurance and coverage (information only)
    r = _one(cur, f"""SELECT count(*) FILTER (WHERE l.src_table = 'reg_approvals'), count(*) FILTER (WHERE l.src_table = 'procurement_rates')
                      FROM entity_links l WHERE l.linker LIKE 'maker:%' AND l.dst_id = ? AND l.confidence >= {HIGH}""", [key]) or (0, 0)
    add("Track record", "info", f"{r[0]} CDSCO approval(s) and {r[1]} state tender rate(s) linked to this firm", "")
    total_links = _one(cur, f"SELECT count(*) FROM entity_links WHERE dst_id = ? AND confidence >= {HIGH}", [key])[0]
    if total_links < 5:
        add("Coverage", "info", f"Only {total_links} public record(s) linked to this firm: little to go on", "")

    verdict = max((c["level"] for c in out), key=ORDER.__getitem__)
    return {"maker": maker, "verdict": verdict if verdict != "info" else "green", "checks": out, "sites": len(sites), "asof": str(today),
            "note": "Built from public records only. A clean result means nothing adverse was found, not that the supplier is qualified."}
