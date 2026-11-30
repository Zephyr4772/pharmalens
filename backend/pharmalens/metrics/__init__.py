"""Metrics over time (docs/plan-history-metrics.md): definitions in defs.py, values in metric_value.

    py -3 -m pharmalens.metrics            # compute everything (event metrics in full, today's snapshots)

Event metrics are recomputed in full every night from the dated tables, so a better link improves the whole history
(basis "derived"). Snapshot metrics append today's state (basis "snapshot"): their history starts the day they were
first recorded.
"""
import re
from datetime import date

import pandas as pd

from .. import db, licensing
from .defs import DERIVED, METRICS, SCREENER, Derived, Metric

DDL = """
CREATE TABLE IF NOT EXISTS metric_value (
    day     DATE,
    metric  VARCHAR,
    scope   VARCHAR,     -- market | group | company | site | molecule | category | state | segment
    key     VARCHAR,     -- the id within the scope ('IN' for the market)
    value   DOUBLE,
    basis   VARCHAR,     -- derived (recomputed from dated records) | snapshot (recorded that day)
    PRIMARY KEY (day, metric, scope, key)
)
"""

SCOPE_COL = {"group": "grp", "company": "co", "site": "site", "molecule": "mols", "category": "cat", "state": "st", "segment": "seg"}
ROLLUPS = {"day": "day", "week": "week", "month": "month", "quarter": "quarter", "year": "year"}
BY_ID = {m.id: m for m in METRICS}
DERIVED_BY_ID = {d.id: d for d in DERIVED}


def dims(m: Metric) -> list[str]:
    """The dimension columns a metric's SQL provides (from its column aliases)."""
    found = set(re.findall(r"\bAS\s+(grp|co|site|mols|cat|st|seg|uid)\b", m.sql, re.I))
    if re.search(r"SELECT \* FROM \(", m.sql):   # a filtered copy of another query: same columns
        inner = next((x for x in METRICS if x.sql in m.sql and x.id != m.id), None)
        found |= set(dims(inner)) if inner else set()
    return sorted(c.lower() for c in found)


def scopes(m: Metric) -> list[str]:
    d = dims(m)
    return (["market"] if m.market else []) + [s for s, col in SCOPE_COL.items() if col in d]


def licence_of(*tables: str) -> str:
    """Strictest licence class among the source tables."""
    return max((licensing.table_class(t) for t in tables), key=licensing.RANK.__getitem__, default=licensing.OPEN)


def licence(m: Metric) -> str:
    return licence_of(*m.sources)


def ensure() -> None:
    with db.writer() as w:
        w.execute(DDL)


def _agg(m: Metric) -> str:
    return {"sum": "sum(v)", "avg": "avg(v)", "median": "median(v)", "max": "max(v)", "count_distinct": "count(DISTINCT uid)"}[m.day]


def compute(cur, m: Metric) -> pd.DataFrame:
    """Every (day, scope, key, value) of one metric."""
    parts = []
    for scope in scopes(m):
        if scope == "market":
            key, frm, where = "'IN'", "b", "TRUE"
        elif scope == "molecule":
            key, frm, where = "trim(x.k)", "b, unnest(string_split(b.mols, ',')) AS x(k)", "b.mols IS NOT NULL AND trim(x.k) <> ''"
        else:
            col = SCOPE_COL[scope]
            key, frm, where = f"CAST(b.{col} AS VARCHAR)", "b", f"b.{col} IS NOT NULL AND CAST(b.{col} AS VARCHAR) <> ''"
        parts.append(f"SELECT b.d AS day, '{scope}' AS scope, {key} AS key, {_agg(m).replace('(v)', '(b.v)').replace('(DISTINCT uid)', '(DISTINCT b.uid)')} AS value "
                     f"FROM {frm} WHERE b.d IS NOT NULL AND {where} GROUP BY ALL")
    sql = f"WITH b AS ({m.sql}) " + " UNION ALL ".join(parts)
    return cur.execute(sql).df()


def store(m: Metric, df: pd.DataFrame, today: date) -> int:
    """Replace a metric's rows: all of them for an event metric, today's for a snapshot."""
    df = df.dropna(subset=["value"])
    df = df.assign(metric=m.id, basis="snapshot" if m.kind == "snapshot" else "derived")[["day", "metric", "scope", "key", "value", "basis"]]
    with db.writer() as w:
        if m.kind == "snapshot":
            w.execute("DELETE FROM metric_value WHERE metric = ? AND day = ?", [m.id, today])
        else:
            w.execute("DELETE FROM metric_value WHERE metric = ?", [m.id])
        if len(df):
            w.register("_mv", df)
            w.execute("INSERT INTO metric_value SELECT day::DATE, metric, scope, key, value, basis FROM _mv")
            w.unregister("_mv")
    return len(df)


def run(only: list[str] | None = None) -> dict:
    ensure()
    today, cur, out, failed = date.today(), db.cursor(), {}, {}
    for m in METRICS:
        if only and m.id not in only:
            continue
        try:
            out[m.id] = store(m, compute(cur, m), today)
        except Exception as e:  # noqa: BLE001 — one broken metric must not stop the rest
            failed[m.id] = f"{type(e).__name__}: {str(e)[:160]}"
    return {"rows": out, "failed": failed}


# ------------------------------------------------------------------ reading
def catalogue() -> list[dict]:
    out = [{"id": m.id, "label": m.label, "area": m.area, "unit": m.unit, "kind": m.kind, "roll": m.roll, "scopes": scopes(m),
            "note": m.note, "licence": licence(m)} for m in METRICS]
    out += [{"id": d.id, "label": d.label, "area": d.area, "unit": d.unit, "kind": "derived", "roll": "ratio",
             "scopes": [s for s in scopes(BY_ID[d.num]) if s in scopes(BY_ID[d.den])], "note": d.note or f"{BY_ID[d.num].label} ÷ {BY_ID[d.den].label}",
             "licence": licence_of(*BY_ID[d.num].sources, *BY_ID[d.den].sources)} for d in DERIVED]
    out += [{"id": f"screen.{k}", "label": label, "area": "Screener", "unit": unit, "kind": "snapshot", "roll": "last", "scopes": ["group"],
             "note": "the screener's value, recorded daily", "licence": licensing.INTERNAL} for k, (label, unit) in SCREENER.items()]
    return out


def _roll_sql(roll: str) -> str:
    return {"sum": "sum(value)", "avg": "avg(value)", "last": "arg_max(value, day)"}[roll]


def series(cur, metric: str, scope: str, keys: list[str], start: date | None, end: date | None, rollup: str = "month") -> pd.DataFrame:
    """(bucket, key, value) for one metric; ratios are computed per bucket from their two counts."""
    rollup = ROLLUPS.get(rollup, "month")
    if metric in DERIVED_BY_ID:
        d = DERIVED_BY_ID[metric]
        a = series(cur, d.num, scope, keys, start, end, rollup).rename(columns={"value": "num"})
        b = series(cur, d.den, scope, keys, start, end, rollup).rename(columns={"value": "den"})
        j = b.merge(a, on=["bucket", "key"], how="left").fillna({"num": 0})
        j["value"] = (j["num"] / j["den"].where(j["den"] > 0)) * d.scale
        return j[["bucket", "key", "value"]]
    roll = BY_ID[metric].roll if metric in BY_ID else "last"
    args: list = [metric, scope]
    where = "metric = ? AND scope = ?"
    if keys:
        where += f" AND key IN ({','.join('?' * len(keys))})"
        args += keys
    if start:
        where += " AND day >= ?"; args.append(start)
    if end:
        where += " AND day <= ?"; args.append(end)
    df = cur.execute(f"SELECT date_trunc('{rollup}', day)::DATE AS bucket, key, {_roll_sql(roll)} AS value FROM metric_value "
                     f"WHERE {where} GROUP BY ALL ORDER BY bucket", args).df()
    if roll == "sum" and len(df):      # a quiet period is a zero, not a gap
        lo = pd.Timestamp(start) if start else pd.Timestamp(df["bucket"].min())
        hi = pd.Timestamp(end) if end else pd.Timestamp(df["bucket"].max())
        freq = {"day": "D", "week": "W-MON", "month": "MS", "quarter": "QS", "year": "YS"}[rollup]
        span = pd.date_range(lo.to_period({"day": "D", "week": "W", "month": "M", "quarter": "Q", "year": "Y"}[rollup]).start_time, hi, freq=freq)
        grid = pd.MultiIndex.from_product([span, sorted(df["key"].unique())], names=["bucket", "key"]).to_frame(index=False)
        df["bucket"] = pd.to_datetime(df["bucket"])
        df = grid.merge(df, on=["bucket", "key"], how="left").fillna({"value": 0})
    return df


def top_keys(cur, metric: str, scope: str, limit: int = 30, q: str | None = None) -> list[dict]:
    """The keys with the most activity (event metrics) or the largest latest value (snapshots), with labels."""
    base = DERIVED_BY_ID[metric].den if metric in DERIVED_BY_ID else metric
    m = BY_ID.get(base)
    order = "sum(value)" if (m is None or m.roll == "sum") else "arg_max(value, day)"
    rows = cur.execute(f"SELECT key, {order} AS v FROM metric_value WHERE metric = ? AND scope = ? GROUP BY 1 ORDER BY 2 DESC NULLS LAST LIMIT 2000",
                       [base, scope]).fetchall()
    names = labels(cur, scope, [k for k, _ in rows])
    out = [{"key": k, "label": names.get(k, k), "total": v} for k, v in rows]
    if q:
        out = [x for x in out if q.lower() in str(x["label"]).lower()]
    return out[:limit]


def labels(cur, scope: str, keys: list[str]) -> dict[str, str]:
    if not keys:
        return {}
    ph = ",".join("?" * len(keys))
    sql = {"group": f"SELECT CAST(id AS VARCHAR), name FROM parents WHERE CAST(id AS VARCHAR) IN ({ph})",
           "company": f"SELECT CAST(id AS VARCHAR), name FROM companies WHERE CAST(id AS VARCHAR) IN ({ph})",
           "molecule": f"SELECT CAST(id AS VARCHAR), name FROM molecules WHERE CAST(id AS VARCHAR) IN ({ph})",
           "site": f"""SELECT site_key, maker_name || coalesce(' (' || nullif(concat_ws(', ', nullif(pin, ''), state), '') || ')', '')
                       FROM sites WHERE site_key IN ({ph})"""}.get(scope)
    out = {k: ("India" if scope == "market" else k) for k in keys}
    if sql:
        out.update(dict(cur.execute(sql, keys).fetchall()))
    return out


def compare(cur, scope: str, key: str, start: date, end: date) -> list[dict]:
    """Every metric for one entity: the period [start, end] against the period of the same length just before it.
    Flows are totals over each period; levels are the latest value in each; ratios are ratios of the two totals."""
    from datetime import timedelta
    span = (end - start).days + 1
    a0, a1 = start - timedelta(days=span), start - timedelta(days=1)

    def window(metric: str) -> tuple[float | None, float | None]:
        m = BY_ID[metric]
        if m.roll == "sum":
            sel = "sum(value) FILTER (WHERE day BETWEEN ? AND ?), sum(value) FILTER (WHERE day BETWEEN ? AND ?)"
        else:
            sel = "arg_max(value, day) FILTER (WHERE day <= ?), arg_max(value, day) FILTER (WHERE day <= ?)"
        args = [a0, a1, start, end] if m.roll == "sum" else [a1, end]
        return cur.execute(f"SELECT {sel} FROM metric_value WHERE metric = ? AND scope = ? AND key = ?", args + [metric, scope, key]).fetchone()

    out = []
    for m in catalogue():
        if scope not in m["scopes"] or m["id"].startswith("screen."):
            continue
        if m["kind"] == "derived":
            d = DERIVED_BY_ID[m["id"]]
            (na, nb), (da, db_) = window(d.num), window(d.den)
            before = (na or 0) / da * d.scale if da else None
            now = (nb or 0) / db_ * d.scale if db_ else None
        else:
            before, now = window(m["id"])
        if before is None and now is None:
            continue
        before, now = (before or 0.0) if m["roll"] == "sum" else before, (now or 0.0) if m["roll"] == "sum" else now
        if m["roll"] == "sum" and not before and not now:
            continue
        pct = (now - before) / abs(before) * 100 if (before not in (None, 0) and now is not None) else None
        out.append({"metric": m["id"], "label": m["label"], "area": m["area"], "unit": m["unit"], "kind": m["kind"], "roll": m["roll"],
                    "before": before, "now": now, "delta": None if before is None or now is None else now - before, "pct": pct})
    out.sort(key=lambda r: (r["pct"] is None, -abs(r["pct"] or 0)))
    return out


def provenance(cur, metric_id: str) -> dict:
    """Where a metric comes from and how fresh it is: the sources' names and the latest day with data (not in the future)."""
    ids = [DERIVED_BY_ID[metric_id].num, DERIVED_BY_ID[metric_id].den] if metric_id in DERIVED_BY_ID else [metric_id]
    names, through = set(), None
    for i in ids:
        m = BY_ID.get(i)
        for t in (m.sources if m else ()):
            for k in licensing.TABLES.get(t, ([], ""))[0]:
                if k in licensing.SOURCES and k != "drugden":
                    names.add(licensing.SOURCES[k]["name"])
        d = cur.execute("SELECT max(day) FROM metric_value WHERE metric = ? AND day <= current_date", [i if m else metric_id]).fetchone()[0]
        through = d if through is None or (d is not None and d < through) else through
    return {"sources": sorted(names) or ["PharmaLens's own records"], "through": str(through) if through else None}
