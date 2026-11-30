"""Excel workbooks (owner only): a cover sheet with what the file is and where the data comes from, tidy data, a pivot
(dates down, entities across), native Excel charts, the timeline and the definitions. Used by the export endpoint
and the monthly books."""
import io
from datetime import date, datetime

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .. import licensing

HEAD = PatternFill("solid", fgColor="1F2933")
HFONT = Font(bold=True, color="FFB000")
TITLE = Font(bold=True, size=14)
NOTE = "Internal PharmaLens export. Several sources do not allow redistribution; check the licence column before sharing."


def _cell(v):
    if isinstance(v, (date, datetime)):
        return v
    if hasattr(v, "item"):      # numpy scalars
        return v.item()
    return v


def _number(v):
    """NaN and infinities become empty cells; Excel has no way to show them."""
    return None if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))) else v


def _table(ws, header: list[str], rows: list[list], widths: dict[int, int] | None = None):
    ws.append(header)
    for c in ws[1]:
        c.fill, c.font = HEAD, HFONT
    for r in rows:
        ws.append([_number(_cell(v)) for v in r])
        for c in ws[ws.max_row]:
            if isinstance(c.value, float):
                c.number_format = "#,##0" if c.value.is_integer() or abs(c.value) >= 1000 else "#,##0.0#"
            elif isinstance(c.value, (date, datetime)):
                c.number_format = "yyyy-mm-dd"
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(header))}{1 + len(rows)}"
    for j, h in enumerate(header, 1):
        ws.column_dimensions[get_column_letter(j)].width = (widths or {}).get(j, max(10, min(60, len(str(h)) + 4)))


def _cover(ws, title: str, lines: list[tuple[str, str]], metrics: list[dict]):
    ws["A1"], ws["A1"].font = title, TITLE
    ws["A2"] = f"Generated {datetime.now():%Y-%m-%d %H:%M} IST by PharmaLens"
    r = 4
    for k, v in lines:
        ws.cell(row=r, column=1, value=k).font = Font(bold=True)
        ws.cell(row=r, column=2, value=v)
        r += 1
    r += 1
    ws.cell(row=r, column=1, value=NOTE).font = Font(italic=True, color="AA5500")
    r += 2
    if metrics:
        for j, h in enumerate(["Metric", "Unit", "How it adds up", "Licence class", "Shareable?", "Notes"], 1):
            c = ws.cell(row=r, column=j, value=h)
            c.fill, c.font = HEAD, HFONT
        for m in metrics:
            r += 1
            lic = m.get("licence", "")
            for j, v in enumerate([m["label"], m.get("unit", ""), {"sum": "total per period", "last": "level at period end", "avg": "average",
                                   "ratio": "ratio per period"}.get(m.get("roll", ""), m.get("roll", "")), lic,
                                   "yes, with credit" if lic in licensing.SELLABLE else "no (internal use)", m.get("note", "")], 1):
                ws.cell(row=r, column=j, value=v).alignment = Alignment(wrap_text=j == 6, vertical="top")
    for col, wdt in zip("ABCDEF", (44, 14, 20, 14, 18, 60)):
        ws.column_dimensions[col].width = wdt


def _chart(ws_chart, ws_pivot, n_rows: int, n_series: int, title: str, unit: str, kind: str, anchor: str = "A1"):
    if n_rows < 1 or n_series < 1:
        return
    ch = BarChart() if kind == "bar" else LineChart()
    ch.title, ch.y_axis.title, ch.height, ch.width = title, unit, 11, 26
    ch.x_axis.delete = ch.y_axis.delete = False      # recent Excel hides openpyxl's axes unless told otherwise
    ch.x_axis.number_format, ch.legend.position = "yyyy-mm", "b"
    data = Reference(ws_pivot, min_col=2, max_col=1 + n_series, min_row=1, max_row=1 + n_rows)
    cats = Reference(ws_pivot, min_col=1, min_row=2, max_row=1 + n_rows)
    ch.add_data(data, titles_from_data=True)
    ch.set_categories(cats)
    ws_chart.add_chart(ch, anchor)


def series_workbook(payloads: list[dict], title: str, period: str, timeline_rows: list[dict] | None = None) -> bytes:
    """payloads: the /metrics/series responses (one per metric)."""
    wb = Workbook()
    cover = wb.active
    cover.title = "Cover"
    first = payloads[0] if payloads else {}
    _cover(cover, title, [("Period", period), ("Roll-up", first.get("rollup", "")), ("Breakdown", first.get("scope", "")),
                          ("Entities", ", ".join(s["label"] for s in first.get("series", [])))], [p["metric"] for p in payloads])
    data = wb.create_sheet("Data")
    rows = [[p["metric"]["label"], p["scope"], s["label"], s["key"], date.fromisoformat(d), v]
            for p in payloads for s in p["series"] for d, v in s["points"]]
    _table(data, ["Metric", "Breakdown", "Entity", "Key", "Date", "Value"], rows, {1: 44, 3: 34, 5: 12})
    charts = wb.create_sheet("Charts")
    for i, p in enumerate(payloads):
        name = f"Pivot {i + 1}" if len(payloads) > 1 else "Pivot"
        pv = wb.create_sheet(name)
        dates = sorted({d for s in p["series"] for d, _ in s["points"]})
        val = {(s["key"], d): v for s in p["series"] for d, v in s["points"]}
        pv.append(["Date"] + [s["label"] for s in p["series"]])
        for c in pv[1]:
            c.fill, c.font = HEAD, HFONT
        for d in dates:
            pv.append([date.fromisoformat(d)] + [val.get((s["key"], d)) for s in p["series"]])
        pv.column_dimensions["A"].width = 12
        for j in range(2, 2 + len(p["series"])):
            pv.column_dimensions[get_column_letter(j)].width = 22
        pv.freeze_panes = "B2"
        m = p["metric"]
        _chart(charts, pv, len(dates), len(p["series"]), m["label"], m.get("unit", ""), "bar" if m.get("roll") == "sum" else "line",
               f"A{1 + i * 24}")
    if timeline_rows is not None:
        tl = wb.create_sheet("Timeline")
        _table(tl, ["Date", "Kind", "Title", "Detail", "Severity", "Link"],
               [[r.get("d"), r.get("kind"), r.get("title"), r.get("detail"), r.get("severity"), r.get("url")] for r in timeline_rows],
               {1: 12, 2: 18, 3: 50, 4: 70, 5: 9, 6: 40})
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def table_workbook(rows: list[dict], name: str, licence_tables: list[str] | None = None) -> bytes:
    """Any table the terminal shows, as a workbook: a cover sheet and the rows."""
    wb = Workbook()
    cover = wb.active
    cover.title = "Cover"
    lic = max((licensing.table_class(t) for t in (licence_tables or [])), key=licensing.RANK.__getitem__, default="see LICENSING.md")
    _cover(cover, name.replace("_", " ").title(), [("Rows", f"{len(rows):,}"), ("Licence class", lic)], [])
    ws = wb.create_sheet("Data")
    header = list(rows[0].keys()) if rows else ["(no rows)"]
    _table(ws, header, [[r.get(h) for h in header] for r in rows])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
