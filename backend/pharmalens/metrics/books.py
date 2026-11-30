"""Monthly Excel books (owner only): one for the sector and one per tracked corporate group, built on the 1st for the
month just ended, in data/books/YYYY-MM/.

Each book:
- Cover: what it is and where the data comes from.
- Summary: every metric's value for the month, the month before, the same month a year earlier, and the last 12 months.
- One sheet per area: monthly values (five years) with a chart.
- The month's timeline and catalog changes, and the definitions.
- Company books also list the group's plants (with the risk score) and the screener rows recorded during the month.
"""
import io
import json
import re
from datetime import date

from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from .. import db
from ..config import DATA_DIR
from . import DERIVED_BY_ID, catalogue, labels, series, timeline
from .excel import HEAD, HFONT, _cover, _table
from .history import changes

BOOKS_DIR = DATA_DIR / "books"
MONTH = re.compile(r"^\d{4}-\d{2}$")
FILE = re.compile(r"^[a-z0-9-]+\.xlsx$")


def _months_back(m: date, n: int) -> date:
    y, mo = divmod(m.year * 12 + m.month - 1 - n, 12)
    return date(y, mo + 1, 1)


def _summary_rows(cur, metrics: list[dict], scope: str, key: str, month: date) -> list[list]:
    """value this month, previous month, same month last year, last 12 months (total for flows, latest for levels)."""
    start = _months_back(month, 13)
    rows = []
    for m in metrics:
        if scope not in m["scopes"]:
            continue
        df = series(cur, m["id"], scope, [key], start, _months_back(month, -1), "month")
        val = {str(b)[:7]: (None if v != v else float(v)) for b, v in zip(df["bucket"], df["value"])} if len(df) else {}
        ym = lambda d: d.strftime("%Y-%m")   # noqa: E731
        cur_v, prev_v, ly_v = val.get(ym(month)), val.get(ym(_months_back(month, 1))), val.get(ym(_months_back(month, 12)))
        last12 = [v for v in (val.get(ym(_months_back(month, i))) for i in range(12)) if v is not None]
        if m["kind"] == "derived":     # a ratio over 12 months is the ratio of the two 12-month totals, not a sum of ratios
            d = DERIVED_BY_ID[m["id"]]
            num, den = (series(cur, x, scope, [key], _months_back(month, 11), _months_back(month, -1), "year")["value"].sum() for x in (d.num, d.den))
            twelve = num / den * d.scale if den else None
        else:
            twelve = (sum(last12) if m["roll"] == "sum" else last12[0]) if last12 else None
        if cur_v is None and prev_v is None and ly_v is None and twelve in (None, 0):
            continue
        chg = (cur_v - ly_v) / abs(ly_v) * 100 if (cur_v is not None and ly_v) else None
        rows.append([m["area"], m["label"], m["unit"], cur_v, prev_v, ly_v, None if chg is None else round(chg, 1), twelve, m["licence"]])
    return rows


def _area_sheets(wb, cur, metrics: list[dict], scope: str, key: str, month: date):
    start = _months_back(month, 60)
    by_area: dict[str, list[dict]] = {}
    for m in metrics:
        if scope in m["scopes"]:
            by_area.setdefault(m["area"], []).append(m)
    for area, ms in by_area.items():
        cols, data = [], {}
        for m in ms:
            df = series(cur, m["id"], scope, [key], start, _months_back(month, -1), "month")
            if not len(df) or df["value"].fillna(0).abs().sum() == 0:
                continue
            cols.append(f"{m['label']} ({m['unit']})")
            for b, v in zip(df["bucket"], df["value"]):
                data.setdefault(str(b)[:10], {})[cols[-1]] = None if v != v else round(float(v), 4)
        if not cols:
            continue
        ws = wb.create_sheet(re.sub(r"[^A-Za-z ]", "", area)[:28] or "Area")
        ws.append(["Month"] + cols)
        for c in ws[1]:
            c.fill, c.font = HEAD, HFONT
        for d in sorted(data):
            ws.append([date.fromisoformat(d)] + [data[d].get(c) for c in cols])
        ws.freeze_panes = "B2"
        ws.column_dimensions["A"].width = 11
        for j in range(2, 2 + len(cols)):
            ws.column_dimensions[get_column_letter(j)].width = 24
        flows = [j for j, c in enumerate(cols, 2) if not any(u in c for u in ("₹", "%", "x)", "HHI"))]   # chart the counts together
        if flows:
            ch = LineChart()
            ch.title, ch.height, ch.width = f"{area}: counts per month", 10, 24
            ch.x_axis.delete = ch.y_axis.delete = False
            ch.x_axis.number_format, ch.legend.position = "yyyy-mm", "b"
            for j in flows[:8]:
                ch.add_data(Reference(ws, min_col=j, min_row=1, max_row=1 + len(data)), titles_from_data=True)
            ch.set_categories(Reference(ws, min_col=1, min_row=2, max_row=1 + len(data)))
            ws.add_chart(ch, f"{get_column_letter(len(cols) + 3)}2")


def build(cur, month: date, scope: str = "market", key: str = "IN", title: str = "Indian pharma: sector book") -> bytes:
    metrics = [m for m in catalogue() if not m["id"].startswith("screen.") or scope == "group"]
    end = _months_back(month, -1)
    wb = Workbook()
    cover = wb.active
    cover.title = "Cover"
    _cover(cover, title, [("Month", month.strftime("%B %Y")), ("Covers", "India as a whole" if scope == "market" else labels(cur, scope, [key]).get(key, key)),
                          ("Sheets", "Summary, one sheet per area (5 years, monthly), Timeline, Catalog changes, Definitions")], [])
    s = wb.create_sheet("Summary")
    _table(s, ["Area", "Metric", "Unit", month.strftime("%b %Y"), "Month before", "Same month last year", "Change vs last year %",
               "Last 12 months", "Licence"], _summary_rows(cur, metrics, scope, key, month), {1: 16, 2: 52, 3: 14, 4: 12, 5: 13, 6: 14, 7: 14, 8: 15, 9: 12})
    _area_sheets(wb, cur, metrics, scope, key, month)
    if scope == "group":
        plants = cur.execute("""SELECT s.maker_name, s.pin, s.state, r.tier AS risk_tier, round(100 * r.score, 1) AS risk_pct, s.records
                                FROM sites s LEFT JOIN site_risk r ON r.site_key = s.site_key WHERE CAST(s.parent_id AS VARCHAR) = ?
                                ORDER BY r.score DESC NULLS LAST, s.records DESC""", [key]).fetchall() if _has(cur, "site_risk") else []
        if plants:
            _table(wb.create_sheet("Plants"), ["Firm", "PIN", "State", "Risk tier", "Risk score %", "Records"], [list(p) for p in plants], {1: 40})
        if _has(cur, "history_screener"):
            hs = cur.execute("SELECT day, row_json FROM history_screener WHERE CAST(parent_id AS VARCHAR) = ? AND day >= ? AND day < ? ORDER BY day",
                             [key, month, end]).fetchall()
            if hs:
                keys = ["price", "market_cap", "pe", "chg_1y", "nsq_12m", "fda_alerts_2y", "plant_oai_2y", "plant_wl_2y", "plant_refusals_1y", "risk"]
                _table(wb.create_sheet("Screener (daily)"), ["Day"] + keys + ["Flags"],
                       [[d] + [json.loads(j).get(k) for k in keys] + [" ".join(f["label"] for f in json.loads(j).get("flags") or [])] for d, j in hs])
    tl = timeline.events(cur, scope if scope in ("group", "company", "site", "molecule") else "market", None if scope == "market" else key,
                         month, _months_back(month, -1), list(timeline.KINDS), 2000)
    _table(wb.create_sheet("Timeline"), ["Date", "Kind", "Title", "Detail", "Severity", "Link"],
           [[r.d, timeline.KINDS[r.kind][0], r.title, r.detail, r.severity, r.url] for r in tl.itertuples()] if len(tl) else [],
           {1: 12, 2: 26, 3: 50, 4: 70, 5: 9, 6: 40})
    if scope == "market" and _has(cur, "catalog_changes"):
        ch = changes(cur, month, _months_back(month, -1))
        _table(wb.create_sheet("Catalog changes"), ["Day", "Product id", "Product", "Company", "Field", "Old", "New"],
               [list(r) for r in ch.itertuples(index=False)], {3: 40, 4: 30})
    d = wb.create_sheet("Definitions")
    _table(d, ["Area", "Metric", "Id", "Unit", "How it adds up", "Breakdowns", "Licence", "Notes"],
           [[m["area"], m["label"], m["id"], m["unit"], m["roll"], ", ".join(m["scopes"]), m["licence"], m["note"]] for m in metrics],
           {1: 16, 2: 52, 3: 24, 8: 70})
    cover["A30"], cover["A30"].font = "Excel books are built on the 1st of each month; values for the latest days can still change as late records arrive.", Font(italic=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _has(cur, table: str) -> bool:
    return bool(cur.execute("SELECT count(*) FROM duckdb_tables() WHERE table_name = ?", [table]).fetchone()[0])


def build_month(month: date | None = None) -> dict:
    """Write the sector book and one book per tracked group for `month` (default: the month just ended)."""
    month = month or _months_back(date.today().replace(day=1), 1)
    out_dir = BOOKS_DIR / month.strftime("%Y-%m")
    out_dir.mkdir(parents=True, exist_ok=True)
    cur = db.cursor()
    (out_dir / "sector.xlsx").write_bytes(build(cur, month))
    n = 1
    for pid, slug, name in cur.execute("SELECT id, slug, name FROM parents ORDER BY name").fetchall():
        (out_dir / f"group-{slug}.xlsx").write_bytes(build(cur, month, "group", str(pid), f"{name}: company book"))
        n += 1
    return {"month": month.strftime("%Y-%m"), "books": n, "dir": str(out_dir)}


def listing() -> list[dict]:
    if not BOOKS_DIR.exists():
        return []
    out = []
    for d in sorted((p for p in BOOKS_DIR.iterdir() if p.is_dir() and MONTH.match(p.name)), reverse=True):
        files = sorted(d.glob("*.xlsx"), key=lambda f: (f.name != "sector.xlsx", f.name))
        out.append({"month": d.name, "files": [{"name": f.name, "bytes": f.stat().st_size} for f in files]})
    return out
