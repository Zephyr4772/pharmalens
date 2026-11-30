"""Bot commands for the metrics layer: trends as chart images, peer comparison, the US patent cliff, supplier due
diligence, what changed, Excel reports and books, metric alerts and the owner's dashboard.

Button data is limited to 64 bytes, so a command's full selection is kept here under a short token and the button
carries "<action>:<token>|<option>". Tokens live in memory (the last 2,000); an expired one says so.
"""
import itertools
import re
from collections import OrderedDict
from datetime import date, timedelta

from rapidfuzz import fuzz, process

from .. import db, metrics
from . import charts
from .commands import Reply, _find_group, cb, link

XLSX = ".xlsx"
_TOK: "OrderedDict[str, dict]" = OrderedDict()
_seq = itertools.count(1)
PERIODS = {"1y": 1, "3y": 3, "5y": 5, "10y": 10, "all": None}
ROLLUP = {"1y": "month", "3y": "quarter", "5y": "quarter", "10y": "year", "all": "year"}

# words people use for metrics -> metric ids (matched before the fuzzy search over labels)
SYNONYMS = {
    "oai rate": "fda.oai_rate", "oai": "fda.oai", "inspections": "fda.inspections", "fda inspections": "fda.inspections",
    "483": "fda.citations", "citations": "fda.citations", "warning letters": "fda.actions", "warning letter": "fda.actions",
    "refusals": "fda.refusals", "import refusals": "fda.refusals", "import alerts": "fda.import_alerts", "recalls": "fda.recalls",
    "nsq": "nsq.failures", "quality": "nsq.failures", "failed batches": "nsq.failures", "spurious": "nsq.spurious",
    "approvals": "cdsco.approvals", "sec": "cdsco.sec_decisions", "bans": "cdsco.bans", "us approvals": "us.approvals",
    "anda": "us.approvals", "patents": "us.patents_expiring", "trials": "trials.started", "launch prices": "nppa.launch_prices",
    "ceiling": "nppa.ceiling_price", "tenders": "procurement.rates", "price": "mkt.close", "share price": "mkt.close",
    "market cap": "mkt.cap", "mcap": "mkt.cap", "revenue": "results.revenue", "profit": "results.net_profit",
    "margin": "results.margin", "news": "news.articles", "announcements": "corp.announcements", "skus": "catalog.active_skus",
    "share": "share.value", "market share": "share.value", "risk": "risk.high_plants", "high risk plants": "risk.high_plants",
    "risk score": "risk.score", "pe": "screen.pe", "p/e": "screen.pe", "who": "who.prequalified", "ema": "ema.authorisations",
    "debarments": "quality.debarments", "pvpi": "safety.pvpi_alerts", "events": "signals.events",
}


def tok(d: dict) -> str:
    t = format(next(_seq), "x")
    _TOK[t] = d
    while len(_TOK) > 2000:
        _TOK.popitem(last=False)
    return t


def untok(t: str) -> dict | None:
    return _TOK.get(t)


def _catalogue() -> dict[str, dict]:
    return {m["id"]: m for m in metrics.catalogue()}


def resolve_metric(text: str) -> dict | None:
    cat = _catalogue()
    t = re.sub(r"\s+", " ", text.lower()).strip()
    if t in cat:
        return cat[t]
    for words, mid in sorted(SYNONYMS.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(words)}\b", t):
            return cat.get(mid)
    choices = {mid: f"{m['label']} {mid.replace('.', ' ')}" for mid, m in cat.items()}
    hit = process.extractOne(t, choices, scorer=fuzz.WRatio, score_cutoff=60) if t else None
    return cat[hit[2]] if hit else None


def resolve_entity(text: str) -> tuple[str, str, str] | None:
    """(scope, key, label) for a group, company or molecule named in the text."""
    from . import names
    t = text.strip()
    if not t:
        return None
    if t.lower() in ("india", "market", "all", "sector"):
        return ("market", "IN", "India")
    for e in names.resolve(t, types=("group", "company", "molecule"), limit=3):
        if e["type"] == "group":
            return ("group", str(e["id"]), e["name"])
        if e["type"] == "company":
            return ("group", str(e["group_id"]), e.get("group_name") or e["name"]) if e.get("group_id") else ("company", str(e["id"]), e["name"])
        if e["type"] == "molecule":
            return ("molecule", str(e["id"]), e["name"])
    return None


def _split(arg: str) -> tuple[str, str, str]:
    """metric words, entity words, period from "/trend oai rate for sun 10y" or "/trend sun nsq"."""
    from . import names
    period = "5y"
    m = re.search(r"\b(1y|3y|5y|10y|all)\b", arg, re.I)
    if m:
        period, arg = m.group(1).lower(), (arg[:m.start()] + arg[m.end():])
    parts = re.split(r"\s+(?:for|of|at|in)\s+", arg.strip(), maxsplit=1, flags=re.I)
    if len(parts) == 2:
        return parts[0], parts[1], period
    found = names.find(arg, types=("group", "company", "molecule")) if arg.strip() else []
    if found and found[0].get("matched"):
        ent = found[0]["matched"]
        return re.sub(re.escape(ent), " ", arg, flags=re.I).strip(), ent, period
    return arg, "", period


# ------------------------------------------------------------------ /trend
def _series(d: dict, period: str):
    years = PERIODS.get(period)
    start = date(date.today().year - years, date.today().month, 1) if years else None
    return metrics.series(db.cursor(), d["metric"], d["scope"], [d["key"]], start, date.today(), ROLLUP.get(period, "quarter"))


def trend_reply(d: dict, period: str) -> list[Reply]:
    cat = _catalogue()
    m = cat[d["metric"]]
    df = _series(d, period)
    pts = [(b.date() if hasattr(b, "date") else b, None if v != v else float(v)) for b, v in zip(df["bucket"], df["value"])] if len(df) else []
    rollup = ROLLUP.get(period, "quarter")
    prov = metrics.provenance(db.cursor(), d["metric"])
    png = charts.series(m["label"].upper()[:60], f"{d['label']} · {m['unit']} per {rollup}" + (f" · data through {prov['through']}" if prov["through"] else ""),
                        [(d["label"], pts)], m["unit"], bars=m["roll"] == "sum")
    vals = [v for _, v in pts if v is not None]
    if not vals:
        return [Reply(f"No values yet for **{m['label']}** · {d['label']}.")]
    last = vals[-1]
    prev = vals[-2] if len(vals) > 1 else None
    unit = m["unit"]
    shown = _fmt(last, unit) + ("" if unit.startswith(("₹", "%")) else f" {unit}")
    total = f" · {sum(vals):,.0f} in all" if m["roll"] == "sum" else ""
    before = f" · previous {rollup}: {_fmt(prev, unit)}" if prev is not None else ""
    text = (f"**{m['label']}** · {d['label']}\nLatest {rollup}: **{shown}**{before}{total}\n"
            f"Source: {'; '.join(prov['sources'])[:180]}")
    t = tok(d)
    thr = round(last * 1.5, 2) if last else 1
    buttons = [[cb(p.upper() + (" ✓" if p == period else ""), f"tr:{t}|{p}") for p in ("1y", "5y", "10y", "all")],
               [cb("Alert if +50%", f"al:{t}|change|50"), cb(f"Alert if > {thr:g}", f"al:{t}|above|{thr:g}"), cb("Pin", f"pin:{t}|{period}")],
               [cb("Excel", f"tx:{t}|{period}"), link("Open in TRENDS", f"/trends?metric={d['metric']}&scope={d['scope']}&keys={d['key']}")]]
    return [Reply(text, buttons, photo=png)]


def trend(arg: str) -> list[Reply]:
    if not arg.strip():
        return [Reply("Chart any metric over time: `/trend oai rate for sun 10y` · `/trend nsq for paracetamol` · "
                      "`/trend market cap` · `/trend warning letters for lupin`. See /metrics for the list.")]
    mtext, etext, period = _split(arg)
    m = resolve_metric(mtext)
    if not m:
        return [Reply(f"Couldn't tell which metric `{mtext}` means. /metrics lists them.")]
    ent = resolve_entity(etext) if etext else ("market", "IN", "India")
    if not ent:
        return [Reply(f"Couldn't place `{etext}`. Try a group, company or molecule name.")]
    scope, key, label = ent
    if scope not in m["scopes"]:
        alt = "market" if "market" in m["scopes"] else m["scopes"][0]
        return [Reply(f"**{m['label']}** has no {scope} breakdown (it has {', '.join(m['scopes'])}).",
                      [[cb(f"Show {alt}", f"tr:{tok({'metric': m['id'], 'scope': alt, 'key': 'IN', 'label': 'India'})}|{period}")]] if alt == "market" else [])]
    return trend_reply({"metric": m["id"], "scope": scope, "key": key, "label": label}, period)


def trend_cb(arg: str) -> list[Reply]:
    t, _, period = arg.partition("|")
    d = untok(t)
    return trend_reply(d, period or "5y") if d else [Reply("That chart has expired; run the command again.")]


def alert_cb(arg: str) -> list[Reply]:
    t, cond, thr = (arg.split("|") + ["", ""])[:3]
    d = untok(t)
    if not d:
        return [Reply("That button has expired; run the command again.")]
    from ..metrics import rules
    from ..watchlist import owner_login
    try:
        rid = rules.new_rule(owner_login(), d["metric"], d["scope"], d["key"], cond, float(thr), "month")
    except ValueError as e:
        return [Reply(f"Couldn't set that alert: {e}")]
    return [Reply(f"Alert set (#{rid}): {_catalogue()[d['metric']]['label']} · {d['label']} "
                  f"{'changes by at least ' + thr + '%' if cond == 'change' else 'rises above ' + thr} per month. Checked every night at 06:30.",
                  [[cb("My alerts", "alerts")]])]


def pin_cb(arg: str) -> list[Reply]:
    t, _, period = arg.partition("|")
    d = untok(t)
    if not d:
        return [Reply("That button has expired.")]
    from ..api.routers.dashboard import ensure
    from ..watchlist import owner_login
    ensure()
    m = _catalogue()[d["metric"]]
    params = f"metric={d['metric']}&scope={d['scope']}&period={(period or '5y').upper()}" + (f"&keys={d['key']}" if d["scope"] != "market" else "")
    with db.writer() as w:
        w.execute("INSERT INTO dashboard_items (owner, title, params) VALUES (?, ?, ?)", [owner_login(), f"{m['label']} · {d['label']}", params])
    return [Reply("Pinned to your dashboard.", [[cb("Show my dashboard", "dash"), link("DASH", "/dash")]])]


def xlsx_cb(arg: str) -> list[Reply]:
    t, _, period = arg.partition("|")
    d = untok(t)
    if not d:
        return [Reply("That button has expired.")]
    from ..api.routers.metrics import series_payload
    from ..metrics.excel import series_workbook
    years = PERIODS.get(period or "5y")
    start = date(date.today().year - years, 1, 1) if years else None
    p = series_payload(d["metric"], d["scope"], [d["key"]] if d["scope"] != "market" else [], start, None, ROLLUP.get(period, "quarter"))
    body = series_workbook([p], p["metric"]["label"], f"{start or 'start'} to {date.today()}")
    return [Reply(f"{p['metric']['label']} · {d['label']}", document=(f"pharmalens-{d['metric']}{XLSX}", body))]


# ------------------------------------------------------------------ /metrics
def metrics_cmd(arg: str = "") -> list[Reply]:
    cat = metrics.catalogue()
    areas = sorted({m["area"] for m in cat})
    area = next((a for a in areas if arg and a.lower().startswith(arg.lower().strip())), None)
    if not area:
        return [Reply(f"**{len(cat)} metrics** in {len(areas)} areas. Pick one, or ask `/trend <metric> for <name>`.",
                      [[cb(a, f"mx:{a[:40]}") for a in areas[i:i + 3]] for i in range(0, len(areas), 3)])]
    ms = [m for m in cat if m["area"] == area]
    lines = [f"**{area}**"] + [f"- {m['label']} (`{m['id']}`; by {', '.join(m['scopes'])})" for m in ms]
    buttons = [[cb(m["label"][:30], f"tr:{tok({'metric': m['id'], 'scope': 'market', 'key': 'IN', 'label': 'India'})}|5y")]
               for m in ms if "market" in m["scopes"]][:8]
    return [Reply("\n".join(lines), buttons)]


# ------------------------------------------------------------------ /vs
def vs(arg: str) -> list[Reply]:
    from ..metrics import peers
    parts = [p for p in re.split(r"\s+(?:vs\.?|versus|and|v)\s+|\s*,\s*", arg.strip(), flags=re.I) if p.strip()]
    groups = [(p, _find_group(p)) for p in parts[:4]]
    missing = [p for p, g in groups if not g]
    if missing:
        return [Reply(f"Couldn't place: {', '.join(missing)}")]
    keys = [str(g["id"]) for _, g in groups] or peers.default_groups(db.cursor(), 4)
    out = peers.compare(db.cursor(), keys)
    names = {g["key"]: g["name"].split()[0] for g in out["groups"]}
    lines, section = [f"**{' vs '.join(g['name'] for g in out['groups'])}**"], None
    for r in out["rows"]:
        vals = r["values"]
        if all(v in (None, 0) for v in vals.values()) and r["months"]:
            continue
        if r["section"] != section:
            section = r["section"]
            lines.append(f"\n__{section}__")
        cells = []
        for k in keys:
            v = vals.get(k)
            mark = " ▲" if v is not None and v == r["best"] else " ▼" if v is not None and v == r["worst"] else ""
            cells.append(f"{names[k]} {_fmt(v, r['unit'])}{mark}")
        lines.append(f"- {r['label']}: " + " · ".join(cells))
    lines.append("\n▲ best ▼ worst where one direction is better")
    t = tok({"groups": keys})
    return [Reply("\n".join(lines), [[cb("Excel", f"vx:{t}"), link("Open in VS", f"/compare?groups={','.join(keys)}")],
                                     [cb(f"Sanity: {g['name'][:16]}", f"sanity:{g['id']}") for _, g in groups[:2]]])]


def vs_xlsx(arg: str) -> list[Reply]:
    d = untok(arg)
    if not d:
        return [Reply("That button has expired.")]
    from ..metrics import peers
    from ..metrics.excel import table_workbook
    out = peers.compare(db.cursor(), d["groups"])
    rows = [{"Section": r["section"], "Indicator": r["label"], "Unit": r["unit"], **{g["name"]: r["values"].get(g["key"]) for g in out["groups"]}}
            for r in out["rows"]]
    return [Reply("Peer comparison", document=(f"pharmalens-peers{XLSX}", table_workbook(rows, "peer comparison", ["metric_value"])))]


def _fmt(v, unit: str = "") -> str:
    if v is None:
        return "—"
    if unit == "₹" and abs(v) >= 1e7:
        return f"₹{v / 1e7:,.0f} cr"
    if unit.startswith("₹ crore"):
        return f"₹{v / 1e5:,.2f} lakh cr" if abs(v) >= 1e5 else f"₹{v:,.0f} cr"
    if unit == "%":
        return f"{v:.1f}%"
    return f"{v:,.0f}" if abs(v) >= 100 or float(v).is_integer() else f"{v:,.1f}"


# ------------------------------------------------------------------ /cliff
def cliff(arg: str = "") -> list[Reply]:
    from ..cliff import cliff as run
    years = int(re.search(r"\d+", arg).group()) if re.search(r"\d+", arg) else 5
    years = max(1, min(15, years))
    indian = "all" not in arg.lower()
    df = run(db.cursor(), years, only_with_indian=indian)
    head = (f"**US patent cliff · {years} years** · {len(df)} originator products"
            + (" where Indian groups already hold US generic approvals" if indian else ""))
    lines = [head] + [f"- {str(r.cliff)[:10]} · **{r.ingredients.title()[:40]}** ({(r.brands or '')[:24]})"
                      + (f" · {r.indian_groups} Indian: {(r.indian_holders or '')[:60]}" if r.indian_groups else "")
                      for r in df.head(14).itertuples()]
    lines.append("\nThe last listed patent; exclusivities and litigation can move real generic entry.")
    return [Reply("\n".join(lines), [[cb(f"{y}y", f"cl:{y}{'' if indian else ' all'}") for y in (2, 3, 5, 10)],
                                     [cb("All products" if indian else "Only Indian holders", f"cl:{years}{' all' if indian else ''}"),
                                      cb("Excel", f"clx:{years}{'' if indian else ' all'}"), link("Open CLIFF", f"/cliff?years={years}")]])]


def cliff_xlsx(arg: str) -> list[Reply]:
    from ..cliff import cliff as run
    from ..metrics.excel import table_workbook
    years = int(re.search(r"\d+", arg).group()) if re.search(r"\d+", arg) else 5
    df = run(db.cursor(), years, only_with_indian="all" not in arg)
    return [Reply(f"US patent cliff, {years} years", document=(f"pharmalens-us-patent-cliff-{years}y{XLSX}",
                                                               table_workbook(df.to_dict("records"), "US patent cliff", ["us_orange_book", "us_patents"])))]


# ------------------------------------------------------------------ /supplier
def _find_makers(arg: str) -> list[dict]:
    cur = db.cursor()
    words = [w for w in re.findall(r"[a-z0-9]+", arg.lower()) if len(w) > 2]
    if not words:
        return []
    where = " AND ".join("lower(name) LIKE ?" for _ in words)
    # firms with known plants first (that is where the US FDA record attaches), then the most records
    order = "ORDER BY (SELECT count(*) FROM sites s WHERE s.maker_key = makers.maker_key) > 0 DESC, records DESC NULLS LAST LIMIT 6"
    rows = db.rows(cur, f"SELECT maker_key, name, records FROM makers WHERE {where} {order}", [f"%{w}%" for w in words])
    if not rows:
        g = _find_group(arg)
        if g:
            rows = db.rows(cur, f"SELECT maker_key, name, records FROM makers WHERE parent_id = ? {order}", [g["id"]])
    return rows


ICON = {"red": "🔴", "amber": "🟠", "green": "🟢", "info": "⚪"}


def supplier_card(key: str, others: list[dict] | None = None) -> list[Reply]:
    from ..diligence import check
    d = check(db.cursor(), key)
    if not d:
        return [Reply("No such manufacturer.")]
    verdict = {"red": "Adverse findings", "amber": "Points to review", "green": "Nothing adverse found"}[d["verdict"]]
    lines = [f"**{d['maker']['name']}** · supplier check · {d['sites']} plant(s)", f"{ICON[d['verdict']]} **{verdict}**", ""]
    lines += [f"{ICON[c['level']]} {c['area']}: {c['finding']}" + (f" ({c['evidence']})" if c["evidence"] else "") for c in d["checks"]]
    lines.append(f"\n{d['note']}")
    t = tok({"maker": key})
    buttons = [[cb("Excel", f"sx:{t}"), link("Firm page", f"/mk/{key}")]]
    if others:
        buttons += [[cb(o["name"][:28], f"sup:{tok({'maker': o['maker_key']})}")] for o in others[:3]]
    return [Reply("\n".join(lines), buttons)]


def supplier(arg: str) -> list[Reply]:
    if not arg.strip():
        return [Reply("Check a manufacturer before buying from it: `/supplier cipla` · `/supplier macleods`")]
    found = _find_makers(arg)
    if not found:
        return [Reply(f"No manufacturer matches `{arg}`.")]
    return supplier_card(found[0]["maker_key"], found[1:])


def supplier_cb(arg: str) -> list[Reply]:
    d = untok(arg)
    return supplier_card(d["maker"]) if d else [Reply("That button has expired.")]


def supplier_xlsx(arg: str) -> list[Reply]:
    d = untok(arg)
    if not d:
        return [Reply("That button has expired.")]
    from ..diligence import check
    from ..metrics.excel import table_workbook
    out = check(db.cursor(), d["maker"])
    rows = [{"Area": c["area"], "Result": c["level"], "Finding": c["finding"], "Evidence": c["evidence"]} for c in out["checks"]]
    return [Reply(f"Supplier check: {out['maker']['name']}", document=(f"pharmalens-supplier-check{XLSX}",
                                                                      table_workbook(rows, f"supplier check {out['maker']['name']}", ["reg_nsq", "fda_inspections"])))]


# ------------------------------------------------------------------ /changes
SPANS = {"7d": 7, "30d": 30, "90d": 90, "1y": 365}


def changes(arg: str = "") -> list[Reply]:
    from ..metrics import timeline
    m = re.search(r"\b(7d|30d|90d|1y)\b", arg, re.I)
    span = m.group(1).lower() if m else "30d"
    rest = (arg[:m.start()] + arg[m.end():]).strip() if m else arg.strip()
    g = _find_group(rest) if rest else None
    scope, key, label = ("group", str(g["id"]), g["name"]) if g else ("market", "IN", "India")
    end = date.today()
    start = end - timedelta(days=SPANS[span] - 1)
    cur = db.cursor()
    rows = metrics.compare(cur, scope, key, start, end)
    movers = [r for r in rows if r["pct"] is not None and r["area"] != "System"
              and (r["roll"] != "sum" or max(r["before"] or 0, r["now"] or 0) >= 5)][:12]
    ev = timeline.events(cur, scope if scope == "group" else "market", key if scope == "group" else None, start, end, None, 300)
    lines = [f"**What changed · {label} · last {span}** (against the {span} before)"]
    lines += [f"- {r['label']}: {_fmt(r['before'], r['unit'])} → **{_fmt(r['now'], r['unit'])}** ({r['pct']:+.0f}%)" for r in movers]
    if len(ev):
        top = ev[ev["severity"] == "high"].head(5)
        lines.append(f"\n{len(ev)} dated records in the period" + (", including:" if len(top) else "."))
        lines += [f"- {str(r.d)[:10]} {r.title[:70]}" for r in top.itertuples()]
    t = f" {rest}" if rest else ""
    return [Reply("\n".join(lines), [[cb(s, f"ch:{s}{t}"[:64]) for s in SPANS],
                                     [link("Open CHANGES", f"/changes?scope={scope}&key={key}&days={SPANS[span]}")]])]


# ------------------------------------------------------------------ /report and /books
def report(arg: str) -> list[Reply]:
    from ..metrics.books import build
    ent = resolve_entity(arg) if arg.strip() else ("market", "IN", "India")
    if not ent:
        return [Reply(f"Couldn't place `{arg}`. Try a group, company or molecule.")]
    scope, key, label = ent
    body = build(db.cursor(), date.today().replace(day=1), scope, key, f"{label}: report")
    safe = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:40]
    return [Reply(f"**{label}** report: summary for this month so far, five years by area with charts, timeline, definitions.",
                  document=(f"pharmalens-{safe}-{date.today()}{XLSX}", body))]


def books(arg: str = "") -> list[Reply]:
    from ..metrics.books import BOOKS_DIR, listing
    months = listing()
    if not months:
        return [Reply("No monthly books yet. They're built on the 1st; /report makes one now for anything.")]
    latest = months[0]
    if arg.strip():
        g = _find_group(arg)
        if not g:
            return [Reply(f"Couldn't place `{arg}`.")]
        path = BOOKS_DIR / latest["month"] / f"group-{g['slug']}.xlsx"
        if not path.is_file():
            return [Reply(f"No {latest['month']} book for {g['name']}.")]
        return [Reply(f"**{g['name']}** · {latest['month']} book", document=(f"pharmalens-{latest['month']}-{g['slug']}{XLSX}", path.read_bytes()))]
    return [Reply(f"**Monthly books · {latest['month']}** · {len(latest['files'])} files. Sector book here, or `/books <group>` for one company.",
                  [[cb("Sector book", f"bk:{latest['month']}"), link("All books", "/books")]])]


def book_sector(month: str) -> list[Reply]:
    from ..metrics.books import BOOKS_DIR, MONTH
    if not MONTH.match(month):
        return [Reply("That button has expired.")]
    path = BOOKS_DIR / month / "sector.xlsx"
    return [Reply(f"Sector book · {month}", document=(f"pharmalens-{month}-sector{XLSX}", path.read_bytes()))] if path.is_file() else [Reply("Not found.")]


# ------------------------------------------------------------------ /alerts and /dash
def alerts_cmd(_: str = "") -> list[Reply]:
    from ..metrics import rules
    rules.ensure()
    rows = db.rows(db.cursor(), "SELECT * FROM metric_rules ORDER BY id DESC LIMIT 20")
    if not rows:
        return [Reply("No metric alerts yet. Open any chart with /trend and tap an alert button.")]
    lines = ["**Your metric alerts** (checked nightly at 06:30)"] + [
        f"- #{r['id']} {rules.describe(r)}" + (f" · last fired {r['last_fired']}" if r["last_fired"] else "") for r in rows]
    return [Reply("\n".join(lines), [[cb(f"✕ #{r['id']}", f"ra:{r['id']}")] for r in rows[:8]])]


def alert_remove(arg: str) -> list[Reply]:
    with db.writer() as w:
        w.execute("DELETE FROM metric_rules WHERE id = ?", [int(arg)])
    return alerts_cmd()


def dash_cmd(_: str = "") -> list[Reply]:
    from ..api.routers.dashboard import ensure
    from ..watchlist import owner_login
    ensure()
    items = db.rows(db.cursor(), "SELECT title, params FROM dashboard_items WHERE owner = ? ORDER BY id LIMIT 6", [owner_login()])
    if not items:
        return [Reply("Nothing pinned. Tap Pin under any /trend chart, or PIN in TRENDS.")]
    out = []
    for it in items:
        p = dict(x.split("=", 1) for x in it["params"].split("&") if "=" in x)
        if p.get("metric") not in _catalogue():
            continue
        scope = p.get("scope", "market")
        key = (p.get("keys") or "IN").split(",")[0] if scope != "market" else "IN"
        label = "India" if scope == "market" else metrics.labels(db.cursor(), scope, [key]).get(key, key)
        out += trend_reply({"metric": p["metric"], "scope": scope, "key": key, "label": label}, (p.get("period") or "5Y").lower())
    return out or [Reply("Your pins point at metrics that no longer exist.")]


HANDLERS = {"trend": trend, "metrics": metrics_cmd, "vs": vs, "compare": vs, "cliff": cliff, "supplier": supplier, "changes": changes,
            "report": report, "books": books, "alerts": alerts_cmd, "dash": dash_cmd}
CALLBACKS = {"tr": trend_cb, "al": alert_cb, "pin": pin_cb, "tx": xlsx_cb, "mx": metrics_cmd, "vx": vs_xlsx, "cl": cliff,
             "clx": cliff_xlsx, "sup": supplier_cb, "sx": supplier_xlsx, "ch": changes, "bk": book_sector, "alerts": alerts_cmd,
             "ra": alert_remove, "dash": dash_cmd}
