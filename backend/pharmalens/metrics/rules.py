"""Metric alerts: the owner's rules on any metric ("rises above", "falls below", "changes by at least x%").

Checked after the nightly metrics run. A rule fires at most once per period (month, quarter or year): it raises a
`metric_alert` event on the tape and, when HEALTH_TELEGRAM_CHAT is set, a Telegram message.
"""
import os
from datetime import date

from .. import db
from . import labels, series

DDL = """
CREATE SEQUENCE IF NOT EXISTS seq_metric_rules;
CREATE TABLE IF NOT EXISTS metric_rules (
    id BIGINT DEFAULT nextval('seq_metric_rules') PRIMARY KEY,
    owner VARCHAR, metric VARCHAR, scope VARCHAR, key VARCHAR, label VARCHAR,
    cond VARCHAR,          -- above | below | change
    threshold DOUBLE,      -- a value for above/below; a percentage for change
    rollup VARCHAR,        -- month | quarter | year: the period compared
    active BOOLEAN DEFAULT true, last_fired VARCHAR, created_at TIMESTAMP DEFAULT now())
"""
CONDS = {"above": "rises above", "below": "falls below", "change": "changes by at least"}


def ensure() -> None:
    with db.writer() as w:
        w.execute(DDL)


def describe(r: dict) -> str:
    unit = "%" if r["cond"] == "change" else ""
    return f"{r['label']}: {CONDS[r['cond']]} {r['threshold']:g}{unit} per {r['rollup']}"


def evaluate(cur, r: dict, today: date | None = None) -> dict | None:
    """The firing for a rule in the current period, or None."""
    today = today or date.today()
    start = date(today.year - 3, 1, 1)
    df = series(cur, r["metric"], r["scope"], [r["key"]], start, today, r["rollup"])
    if not len(df):
        return None
    df = df.sort_values("bucket")
    vals = [None if v != v else float(v) for v in df["value"]]
    now, bucket = vals[-1], str(df["bucket"].iloc[-1])[:10]
    if now is None:
        return None
    if r["cond"] == "above" and now > r["threshold"]:
        return {"bucket": bucket, "value": now, "text": f"{now:g} (above {r['threshold']:g})"}
    if r["cond"] == "below" and now < r["threshold"]:
        return {"bucket": bucket, "value": now, "text": f"{now:g} (below {r['threshold']:g})"}
    if r["cond"] == "change" and len(vals) >= 2 and vals[-2]:
        pct = (now - vals[-2]) / abs(vals[-2]) * 100
        if abs(pct) >= r["threshold"]:
            return {"bucket": bucket, "value": now, "text": f"{vals[-2]:g} → {now:g} ({pct:+.0f}%)"}
    return None


def check(today: date | None = None) -> int:
    """Evaluate every active rule; returns how many fired."""
    ensure()
    cur = db.cursor()
    rules = db.rows(cur, "SELECT * FROM metric_rules WHERE active")
    fired = 0
    for r in rules:
        hit = evaluate(cur, r, today)
        if not hit or r["last_fired"] == hit["bucket"]:
            continue
        title = f"{describe(r)} · now {hit['text']}"
        with db.writer() as w:
            dedupe = f"metricrule|{r['id']}|{hit['bucket']}"
            if not w.execute("SELECT count(*) FROM events WHERE dedupe_key = ?", [dedupe]).fetchone()[0]:
                w.execute("""INSERT INTO events (ts, detected_at, kind, severity, title, body, source, url, entity_type, entity_id, dedupe_key, payload)
                             VALUES (now(), now(), 'metric_alert', 'medium', ?, ?, 'Metric alerts', ?, ?, ?, ?, NULL)""",
                          [title[:500], f"period starting {hit['bucket']}", f"/trends?metric={r['metric']}&scope={r['scope']}&keys={r['key']}",
                           "parent" if r["scope"] == "group" else None, int(r["key"]) if r["scope"] == "group" and str(r["key"]).isdigit() else None, dedupe])
            w.execute("UPDATE metric_rules SET last_fired = ? WHERE id = ?", [hit["bucket"], r["id"]])
        fired += 1
        chat = os.getenv("HEALTH_TELEGRAM_CHAT")
        if chat:
            try:
                from ..alerts import send_telegram
                base = (os.getenv("PHARMALENS_PUBLIC_URL") or "").rstrip("/")
                send_telegram(chat, "PharmaLens metric alert", title, f"{base}/trends?metric={r['metric']}&scope={r['scope']}&keys={r['key']}" if base else None)
            except Exception:  # noqa: BLE001 — the event is on the tape either way
                pass
    return fired


def new_rule(owner: str, metric: str, scope: str, key: str, cond: str, threshold: float, rollup: str) -> int:
    if cond not in CONDS or rollup not in ("month", "quarter", "year"):
        raise ValueError("bad condition or period")
    ensure()
    cur = db.cursor()
    name = "India" if scope == "market" else labels(cur, scope, [key]).get(key, key)
    from . import catalogue
    m = next((x for x in catalogue() if x["id"] == metric), None)
    if not m or scope not in m["scopes"]:
        raise ValueError("unknown metric or breakdown")
    with db.writer() as w:
        return w.execute("""INSERT INTO metric_rules (owner, metric, scope, key, label, cond, threshold, rollup)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING id""",
                         [owner, metric, scope, key, f"{m['label']} · {name}", cond, threshold, rollup]).fetchone()[0]
