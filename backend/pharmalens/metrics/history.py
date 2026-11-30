"""Keep the history of everything PharmaLens otherwise overwrites (docs/plan-history-metrics.md, step 1).

- history_screener:       every listed group's screener row (values and red flags), daily
- history_site_risk:      each weekly plant risk score, kept instead of replaced
- history_segment_share:  each group's value share and rank per therapeutic class, monthly
- catalog_changes:        every change to a product's MRP, pack, stock, discontinued or ban status, with old and new value

The screener values also go into metric_value as screen.* snapshot metrics, so they chart like everything else.
"""
import json
from datetime import date

import pandas as pd

from .. import db
from .defs import SCREENER

DDL = """
CREATE TABLE IF NOT EXISTS history_screener (day DATE, parent_id INTEGER, row_json VARCHAR, PRIMARY KEY (day, parent_id));
CREATE TABLE IF NOT EXISTS history_site_risk (
    scored_on DATE, site_key VARCHAR, score DOUBLE, pct DOUBLE, tier VARCHAR, model VARCHAR, PRIMARY KEY (scored_on, site_key));
CREATE TABLE IF NOT EXISTS history_segment_share (
    month DATE, segment VARCHAR, parent_id INTEGER, value_share DOUBLE, breadth_share DOUBLE, skus BIGINT, rank BIGINT,
    PRIMARY KEY (month, segment, parent_id));
CREATE TABLE IF NOT EXISTS catalog_state (
    product_id INTEGER PRIMARY KEY, mrp DOUBLE, pack_size VARCHAR, in_stock BOOLEAN, is_discontinued BOOLEAN, ban_level VARCHAR);
CREATE TABLE IF NOT EXISTS catalog_changes (
    day DATE, product_id INTEGER, field VARCHAR, old_value VARCHAR, new_value VARCHAR);
"""
FIELDS = ["mrp", "pack_size", "in_stock", "is_discontinued", "ban_level"]


def ensure() -> None:
    with db.writer() as w:
        w.execute(DDL)


def screener(today: date) -> int:
    from ..api.routers.invest import companies_rows
    rows = companies_rows()
    vals = []
    with db.writer() as w:
        w.execute("DELETE FROM history_screener WHERE day = ?", [today])
        for r in rows:
            w.execute("INSERT INTO history_screener VALUES (?, ?, ?)", [today, r["id"], json.dumps(r, default=str)])
            for k in SCREENER:
                v = r.get(k)
                if isinstance(v, (int, float)) and v == v:
                    vals.append((today, f"screen.{k}", "group", str(r["id"]), float(v), "snapshot"))
        w.execute("DELETE FROM metric_value WHERE day = ? AND metric LIKE 'screen.%'", [today])
        if vals:
            w.executemany("INSERT INTO metric_value VALUES (?, ?, ?, ?, ?, ?)", vals)
    return len(rows)


def site_risk() -> int:
    with db.writer() as w:
        try:
            w.execute("""INSERT INTO history_site_risk SELECT scored_on, site_key, score, pct, tier, model FROM site_risk
                         ON CONFLICT DO NOTHING""")
        except Exception:  # noqa: BLE001 — the risk job has not run yet
            return 0
        return w.execute("SELECT count(*) FROM history_site_risk").fetchone()[0]


def segment_share(today: date) -> int:
    month = today.replace(day=1)
    with db.writer() as w:
        if w.execute("SELECT count(*) FROM history_segment_share WHERE month = ?", [month]).fetchone()[0]:
            return 0
        w.execute("""INSERT INTO history_segment_share
                     SELECT ?, segment, owner_id, value_share, breadth_share, skus, rank FROM segment_share
                     WHERE segment_type = 'class' AND owner_type = 'parent'""", [month])
        return w.execute("SELECT count(*) FROM history_segment_share WHERE month = ?", [month]).fetchone()[0]


def catalog(today: date) -> int:
    """Diff the catalog against yesterday's state. The first run only records the baseline."""
    cols = ", ".join(FIELDS)
    with db.writer() as w:
        first = w.execute("SELECT count(*) FROM catalog_state").fetchone()[0] == 0
        n = 0
        if not first:
            for f in FIELDS:
                w.execute(f"""INSERT INTO catalog_changes
                              SELECT ?, p.id, '{f}', CAST(s.{f} AS VARCHAR), CAST(p.{f} AS VARCHAR)
                              FROM products p JOIN catalog_state s ON s.product_id = p.id
                              WHERE p.{f} IS DISTINCT FROM s.{f}""", [today])
            w.execute("""INSERT INTO catalog_changes SELECT ?, p.id, 'listed', NULL, 'new product' FROM products p
                         WHERE NOT EXISTS (SELECT 1 FROM catalog_state s WHERE s.product_id = p.id)""", [today])
            n = w.execute("SELECT count(*) FROM catalog_changes WHERE day = ?", [today]).fetchone()[0]
        w.execute("DELETE FROM catalog_state")
        w.execute(f"INSERT INTO catalog_state SELECT id, {cols} FROM products")
    return n


def run(today: date | None = None) -> dict:
    today = today or date.today()
    ensure()
    out = {}
    for name, fn in (("screener", lambda: screener(today)), ("site_risk", site_risk), ("segment_share", lambda: segment_share(today)),
                     ("catalog_changes", lambda: catalog(today))):
        try:
            out[name] = fn()
        except Exception as e:  # noqa: BLE001
            out[name] = f"error: {type(e).__name__}: {str(e)[:150]}"
    return out


def changes(cur, start: date, end: date) -> pd.DataFrame:
    return cur.execute("""SELECT c.day, c.product_id, p.name, co.name AS company, c.field, c.old_value, c.new_value
                          FROM catalog_changes c LEFT JOIN products p ON p.id = c.product_id LEFT JOIN companies co ON co.id = p.company_id
                          WHERE c.day BETWEEN ? AND ? ORDER BY c.day DESC LIMIT 5000""", [start, end]).df()
