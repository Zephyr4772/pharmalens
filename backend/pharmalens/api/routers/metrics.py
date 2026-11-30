"""Metrics over time, the timeline, catalog changes, and the owner's Excel exports and monthly books."""
import re
from datetime import date

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, Response

from ... import db, metrics
from ...metrics import history, timeline
from ..common import cleanrows

router = APIRouter(tags=["metrics"])


def _d(s: str | None) -> date | None:
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        raise HTTPException(400, f"bad date: {s}")


@router.get("/metrics/catalog")
def catalog():
    return {"data": metrics.catalogue(), "scopes": list(metrics.SCOPE_COL) + ["market"], "rollups": list(metrics.ROLLUPS)}


def _known(metric: str) -> dict:
    m = next((x for x in metrics.catalogue() if x["id"] == metric), None)
    if not m:
        raise HTTPException(404, f"unknown metric: {metric}")
    return m


def series_payload(metric: str, scope: str, keys: list[str], start, end, rollup: str, top: int = 5) -> dict:
    m = _known(metric)
    if scope not in m["scopes"]:
        raise HTTPException(400, f"{metric} has no {scope} breakdown; try {', '.join(m['scopes'])}")
    cur = db.cursor()
    if scope == "market":
        keys = ["IN"]
    elif not keys:
        keys = [k["key"] for k in metrics.top_keys(cur, metric, scope, top)]
    df = metrics.series(cur, metric, scope, keys, start, end, rollup)
    names = metrics.labels(cur, scope, keys)
    out = []
    for k in keys:
        pts = df[df["key"] == k].sort_values("bucket")
        out.append({"key": k, "label": names.get(k, k),
                    "points": [[str(b)[:10], (None if v != v else round(float(v), 4))] for b, v in zip(pts["bucket"], pts["value"])]})
    return {"metric": {**m, **metrics.provenance(cur, metric)}, "scope": scope, "rollup": rollup, "series": out}


@router.get("/metrics/series")
def series(metric: str, scope: str = "market", keys: str = "", start: str | None = Query(None, alias="from"),
           end: str | None = Query(None, alias="to"), rollup: str = "month", top: int = Query(5, le=12)):
    return series_payload(metric, scope, [k for k in keys.split(",") if k], _d(start), _d(end), rollup, top)


@router.get("/metrics/keys")
def keys(metric: str, scope: str, q: str | None = None, limit: int = Query(30, le=200)):
    _known(metric)
    return {"data": metrics.top_keys(db.cursor(), metric, scope, limit, q)}


@router.get("/timeline")
def get_timeline(scope: str = "market", key: str | None = None, start: str | None = Query(None, alias="from"),
                 end: str | None = Query(None, alias="to"), kinds: str = "", limit: int = Query(300, le=500)):
    df = timeline.events(db.cursor(), scope, key, _d(start), _d(end), [k for k in kinds.split(",") if k] or None, limit)
    return {"data": cleanrows(df.to_dict("records")) if len(df) else [],
            "kinds": {k: v[0] for k, v in timeline.KINDS.items()}, "default_kinds": timeline.DEFAULT_KINDS}


@router.get("/changes")
def changes(scope: str = "market", key: str = "IN", start: str | None = Query(None, alias="from"), end: str | None = Query(None, alias="to")):
    """Every metric for one entity, this period against the one before it, and what happened in the period."""
    from datetime import timedelta
    e = _d(end) or date.today()
    s = _d(start) or e - timedelta(days=29)
    cur = db.cursor()
    rows = metrics.compare(cur, scope, key, s, e)
    tl_scope = scope if scope in ("group", "company", "site", "molecule") else "market"
    tl = timeline.events(cur, tl_scope, None if tl_scope == "market" else key, s, e, None, 300)
    return {"from": str(s), "to": str(e), "previous": [str(s - timedelta(days=(e - s).days + 1)), str(s - timedelta(days=1))],
            "label": metrics.labels(cur, scope, [key]).get(key, key), "data": cleanrows(rows),
            "events": cleanrows(tl.to_dict("records")) if len(tl) else [], "kinds": {k: v[0] for k, v in timeline.KINDS.items()}}


@router.get("/changes/catalog")
def catalog_changes(start: str | None = Query(None, alias="from"), end: str | None = Query(None, alias="to")):
    s, e = _d(start) or date.today().replace(day=1), _d(end) or date.today()
    try:
        df = history.changes(db.cursor(), s, e)
    except Exception:  # noqa: BLE001 — history not recorded yet
        return {"data": [], "summary": {}}
    return {"data": cleanrows(df.head(500).to_dict("records")), "summary": df.groupby("field").size().to_dict() if len(df) else {}}


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/export/xlsx")
def export_xlsx(metric: str, scope: str = "market", keys: str = "", start: str | None = Query(None, alias="from"),
                end: str | None = Query(None, alias="to"), rollup: str = "month", also: str = ""):
    """One or more metrics (metric, plus any in `also`) as an Excel workbook, with the timeline for the first entity.
    Owner only (api/main.py)."""
    from ...metrics.excel import series_workbook
    ks, s, e = [k for k in keys.split(",") if k], _d(start), _d(end)
    payloads = [series_payload(x, scope, ks, s, e, rollup) for x in [metric] + [a for a in also.split(",") if a]]
    first = payloads[0]["series"][0]["key"] if payloads[0]["series"] else None
    tl_scope = scope if scope in ("group", "company", "site", "molecule") else "market"
    tl = timeline.events(db.cursor(), tl_scope, None if tl_scope == "market" else first, s, e, None, 500)
    period = f"{s or 'start'} to {e or date.today()}"
    body = series_workbook(payloads, payloads[0]["metric"]["label"], period, cleanrows(tl.to_dict("records")) if len(tl) else [])
    name = f"pharmalens-{metric.replace('.', '-')}-{scope}-{date.today()}.xlsx"
    return Response(body, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/books")
def books():
    """The monthly Excel books (owner only, api/main.py)."""
    from ...metrics.books import listing
    return {"data": listing()}


@router.get("/books/{month}/{name}")
def book(month: str, name: str):
    from ...metrics.books import BOOKS_DIR, FILE, MONTH
    if not MONTH.match(month) or not FILE.match(name):
        raise HTTPException(400, "bad book name")
    path = BOOKS_DIR / month / name
    if not path.is_file():
        raise HTTPException(404, "no such book")
    return FileResponse(path, media_type=XLSX, filename=f"pharmalens-{month}-{name}")


@router.get("/export/report")
def report(scope: str, key: str, month: str | None = None):
    """A book for any molecule, plant, company or group, on demand: the summary for `month` (default this month so
    far), five years by area, the timeline and definitions. Owner only (api/main.py)."""
    from ...metrics.books import build
    if scope not in ("group", "company", "molecule", "site", "market"):
        raise HTTPException(400, "scope must be market, group, company, molecule or site")
    m = _d(f"{month}-01") if month else date.today().replace(day=1)
    cur = db.cursor()
    name = metrics.labels(cur, scope, [key]).get(key, key) if scope != "market" else "India"
    body = build(cur, m, scope, key, f"{name}: report")
    safe = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "report"
    return Response(body, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="pharmalens-{scope}-{safe}-{date.today()}.xlsx"'})


@router.get("/compare")
def compare_groups(groups: str = "", format: str | None = None):
    """Corporate groups side by side (pharmalens/metrics/peers.py); up to six. `format=xlsx` is the owner's export."""
    from ...metrics import peers
    cur = db.cursor()
    keys = [g for g in groups.split(",") if g][:6] or peers.default_groups(cur)
    out = peers.compare(cur, keys)
    if format == "xlsx":
        from ..common import csv_response
        flat = [{"Section": r["section"], "Indicator": r["label"], "Unit": r["unit"], "Better": r["better"] or "",
                 **{g["name"]: r["values"].get(g["key"]) for g in out["groups"]}} for r in out["rows"]]
        return csv_response(flat, "pharmalens-peer-comparison", "xlsx", ["metric_value"])
    return out


@router.get("/cliff")
def patent_cliff(years: int = Query(5, ge=1, le=15), indian: bool = False, format: str | None = None):
    """US originator products whose last patent expires within `years`, with Indian ANDA holders (pharmalens/cliff.py)."""
    from ...cliff import cliff
    df = cliff(db.cursor(), years, only_with_indian=indian)
    rows = cleanrows(df.to_dict("records")) if len(df) else []
    if format in ("csv", "xlsx"):
        from ..common import csv_response
        return csv_response(rows, f"pharmalens-us-patent-cliff-{years}y", format, ["us_orange_book", "us_patents"])
    return {"data": rows, "years": years, "products": len(rows), "with_indian": sum(1 for r in rows if r["indian_groups"])}
