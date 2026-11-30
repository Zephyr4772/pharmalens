"""Peer comparison: corporate groups side by side on the indicators investors, strategy teams and buyers ask about.

Each indicator is a metric over a window: a total over the last N months (flows), the latest value (levels, N = 0),
or a ratio of two totals. `better` says which direction is good, for highlighting.
"""
from datetime import date

from . import DERIVED_BY_ID, labels

# (section, label, metric, months, better, unit)
INDICATORS = [
    ("Market", "Market cap", "screen.market_cap", 0, None, "₹"),
    ("Market", "P/E (trailing)", "screen.pe", 0, None, "x"),
    ("Market", "1-year share return", "screen.chg_1y", 0, "high", "%"),
    ("Market", "Revenue, last 12 months", "results.revenue", 12, "high", "₹ crore"),
    ("Market", "Net margin, last 12 months", "results.margin", 12, "high", "%"),
    ("Market", "Estimated value share of the Indian market", "share.value", 0, "high", "%"),
    ("Portfolio", "Active SKUs in India", "catalog.active_skus", 0, None, "SKUs"),
    ("Portfolio", "SKUs matching a banned combination", "catalog.banned_skus", 0, "low", "SKUs"),
    ("Quality (India)", "Failed quality tests, last 12 months", "nsq.failures", 12, "low", "batches"),
    ("Quality (India)", "Spurious batches, last 12 months", "nsq.spurious", 12, "low", "batches"),
    ("US FDA", "Inspections, last 24 months", "fda.inspections", 24, None, "inspections"),
    ("US FDA", "OAI inspections, last 24 months", "fda.oai", 24, "low", "inspections"),
    ("US FDA", "OAI rate, last 24 months", "fda.oai_rate", 24, "low", "%"),
    ("US FDA", "Warning letters and actions, last 24 months", "fda.actions", 24, "low", "actions"),
    ("US FDA", "Import refusals, last 12 months", "fda.refusals", 12, "low", "shipments"),
    ("US FDA", "Import alerts, last 24 months", "fda.import_alerts", 24, "low", "alerts"),
    ("US FDA", "Plants rated high risk", "risk.high_plants", 0, "low", "plants"),
    ("US FDA", "Average plant risk score", "risk.score", 0, "low", "%"),
    ("Pipeline", "US approvals (Orange Book), last 12 months", "us.approvals", 12, "high", "products"),
    ("Pipeline", "Expert-committee decisions, last 12 months", "cdsco.sec_decisions", 12, None, "items"),
    ("Pipeline", "Launch signals, last 12 months", "launches.signals", 12, None, "signals"),
    ("Pipeline", "Trials started in India, last 24 months", "trials.started", 24, None, "trials"),
    ("Pipeline", "WHO prequalifications, last 24 months", "who.prequalified", 24, "high", "products"),
    ("News", "News articles, last 12 months", "news.articles", 12, None, "articles"),
    ("News", "NSE announcements, last 12 months", "corp.announcements", 12, None, "announcements"),
]


def _months_ago(d: date, n: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 - n, 12)
    return date(y, m + 1, min(d.day, 28))


def _value(cur, metric: str, groups: list[str], months: int, today: date) -> dict[str, float | None]:
    if metric in DERIVED_BY_ID:
        d = DERIVED_BY_ID[metric]
        a, b = _value(cur, d.num, groups, months, today), _value(cur, d.den, groups, months, today)
        return {g: ((a.get(g) or 0) / b[g] * d.scale if b.get(g) else None) for g in groups}
    ph = ",".join("?" * len(groups))
    if months:
        sql = f"SELECT key, sum(value) FROM metric_value WHERE metric = ? AND scope = 'group' AND key IN ({ph}) AND day > ? AND day <= ? GROUP BY 1"
        args = [metric, *groups, _months_ago(today, months), today]
    else:
        sql = f"SELECT key, arg_max(value, day) FROM metric_value WHERE metric = ? AND scope = 'group' AND key IN ({ph}) GROUP BY 1"
        args = [metric, *groups]
    got = dict(cur.execute(sql, args).fetchall())
    return {g: got.get(g, 0.0 if months else None) for g in groups}


def compare(cur, groups: list[str], today: date | None = None) -> dict:
    today = today or date.today()
    names = labels(cur, "group", groups)
    rows = []
    for section, label, metric, months, better, unit in INDICATORS:
        vals = _value(cur, metric, groups, months, today)
        present = [v for v in vals.values() if v is not None]
        best = worst = None
        if better and len(present) > 1 and max(present) != min(present):
            hi, lo = max(present), min(present)
            best, worst = (hi, lo) if better == "high" else (lo, hi)
        rows.append({"section": section, "label": label, "metric": metric, "months": months, "unit": unit, "better": better,
                     "values": vals, "best": best, "worst": worst})
    return {"groups": [{"key": g, "name": names.get(g, g)} for g in groups], "rows": rows, "asof": str(today)}


def default_groups(cur, n: int = 5) -> list[str]:
    """The largest listed groups by the latest recorded market cap."""
    rows = cur.execute("""SELECT key FROM metric_value WHERE metric = 'screen.market_cap' AND scope = 'group'
                          GROUP BY key ORDER BY arg_max(value, day) DESC NULLS LAST LIMIT ?""", [n]).fetchall()
    return [r[0] for r in rows]
