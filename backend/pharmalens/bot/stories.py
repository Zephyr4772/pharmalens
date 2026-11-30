"""Stories: what happened in a period, as a short ranked list a person can read and tap into.

Raw feeds repeat themselves: one deal arrives from six outlets, a price list changes twenty lines at once, a share
alert fires every time the price ticks. Here they become stories:
  * news about the same thing from several outlets is one story ("6 outlets"); news with no Indian company or
    medicine attached and no India angle is left out;
  * runs of similar low-severity records (same kind and source) are one story with a count and examples;
  * share alerts become one line per company (its biggest move), attached to that company's story if it has one;
  * the owner's watchlist comes first, and "less like this" (a tap on any story) lowers that kind of story for 90 days.

Stories are saved (bot_stories) so their buttons keep working after a restart; a card (the explanation and the
questions to ask) is written once by the model and cached on the story.
"""
import hashlib
import html
import json
import logging
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

from .. import db

log = logging.getLogger("drugden.stories")

DDL = """
CREATE TABLE IF NOT EXISTS bot_stories (id VARCHAR PRIMARY KEY, created_at TIMESTAMP DEFAULT now(), data JSON);
CREATE TABLE IF NOT EXISTS bot_feedback (created_at TIMESTAMP DEFAULT now(), dim VARCHAR, value VARCHAR, story VARCHAR);
"""

SEV_W = {"critical": 8, "high": 5, "medium": 2, "info": 0}
KIND_W = {"spurious": 4, "ban": 4, "results": 3, "recall": 3, "usfda": 4, "shortage": 3, "price_notification": 1, "trial": 2,
          "nsq": 2, "launch": 0, "approval": 2, "filing": 1, "results_due": 0, "gazette": 1, "tender": 0, "metric_alert": 4}
TOPIC_W = {"deal": 5, "regulatory": 5, "quality": 5, "recall": 5, "approval": 4, "pricing": 4, "litigation": 4, "earnings": 4,
           "supply": 3, "policy": 4, "general": 1}
WORD = {"deal": "deal", "approval": "approval", "regulatory": "regulator", "pricing": "pricing", "quality": "quality",
        "recall": "recall", "litigation": "court", "earnings": "results", "general": "news", "supply": "supply", "policy": "policy",
        "nsq": "failed batches", "spurious": "fakes", "price_notification": "prices", "launch": "new brands", "filing": "filing",
        "usfda": "US FDA", "trial": "trial", "stock": "share move", "results": "results", "ban": "ban", "gazette": "gazette",
        "shortage": "shortage", "metric_alert": "alert"}
INDIA = re.compile(r"\b(india|indian|cdsco|dcgi|nppa|dpco|jan aushadhi|ayushman|crore|lakh|sebi|nse|bse|rs\.?\s?\d|₹|"
                   r"mumbai|delhi|hyderabad|ahmedabad|bengaluru|gujarat|maharashtra|telangana|himachal|baddi)\b", re.I)
PHARMA = re.compile(r"(pharma|drug|medicine|medical|health|hospital|biotech|biosimilar|generic|vaccine|api|formulation|"
                    r"tablet|injectable|clinical|trial|usfda|fda|cdsco|nppa|patient|therapy|diagnostic|ayush|life ?sciences)", re.I)
NOISE = re.compile(r"\b(sensex|nifty(?! pharma)|vn-index|live tv|stock market live|rupee|crude)\b", re.I)
STOP = set("""about after against also amid among announce announces another before being between billion biggest business
company could during expand expanding first from global group growth have into its launch launched launches limited ltd
market million more news over pharma pharmaceutical pharmaceuticals plans report reports said says share shares stock
stocks than that their this through to under unit what when which while will with year years acquire acquires acquired
acquisition agree agrees buy buys deal drug drugs india indian medicine medicines worth new gets nod approval""".split())


def ensure() -> None:
    with db.writer() as w:
        w.execute(DDL)


def _sid(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:10]


def _tokens(title: str) -> set[str]:
    return {t for t in re.findall(r"[a-z][a-z0-9]+", title.lower()) if len(t) >= 4 and t not in STOP}


def clean(text: str | None) -> str:
    """Feed summaries: unescape entities, drop tags and the "The post ... appeared first on ..." footer."""
    t = html.unescape(html.unescape(text or ""))
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\s*The post .*? appeared first on .*$", "", t, flags=re.S)
    return re.sub(r"\s+", " ", t).strip()


def _ids(csv: str | None) -> list[int]:
    return [int(x) for x in (csv or "").split(",") if x.strip().isdigit()]


# ------------------------------------------------------------------ context
def watched(cur) -> tuple[set[int], set[int]]:
    """(group ids, molecule ids) on the owner's watchlist."""
    from ..watchlist import owner_login
    groups, mols = set(), set()
    try:
        rows = cur.execute("SELECT key FROM watchlist WHERE owner = ?", [owner_login()]).fetchall()
    except Exception:  # noqa: BLE001 — no watchlist table yet
        return groups, mols
    for (key,) in rows:
        kind, _, v = key.partition(":")
        if kind == "g":
            r = cur.execute("SELECT id FROM parents WHERE slug = ?", [v]).fetchone()
            groups |= {r[0]} if r else set()
        elif kind == "co" and v.isdigit():
            r = cur.execute("SELECT parent_id FROM companies WHERE id = ?", [int(v)]).fetchone()
            groups |= {r[0]} if r and r[0] else set()
        elif kind == "m" and v.isdigit():
            mols.add(int(v))
    return groups, mols


def muted(cur) -> dict[str, int]:
    """'kind:<k>' / 'source:<s>' -> number of "less like this" taps in 90 days."""
    try:
        rows = cur.execute("""SELECT dim || ':' || value, count(*) FROM bot_feedback WHERE created_at > now() - INTERVAL 90 DAY
                              GROUP BY 1""").fetchall()
    except Exception:  # noqa: BLE001
        return {}
    return dict(rows)


def group_info(cur, gids: list[int]) -> dict[int, dict]:
    if not gids:
        return {}
    ph = ",".join("?" * len(gids))
    rows = db.rows(cur, f"""SELECT p.id, p.name, p.ticker, q.price, q.change_pct, q.quoted_at FROM parents p
                            LEFT JOIN quotes q ON q.ticker = p.ticker || '.NS' WHERE p.id IN ({ph})""", gids)
    return {r["id"]: r for r in rows}


def _short_name(name: str) -> str:
    w = [x for x in re.split(r"\s+", name or "") if x.lower() not in ("the",)]
    return (w[0] if w and len(w[0]) > 3 else " ".join(w[:2]))[:14]


# ------------------------------------------------------------------ building
def _news(cur, since: datetime, wg: set[int], wm: set[int]) -> list[dict]:
    rows = db.rows(cur, """SELECT id, published_at, source, title, url, summary, topic, parent_ids, molecule_ids FROM news
                           WHERE fetched_at > ? AND published_at > ? ORDER BY published_at DESC LIMIT 400""",
                   [since, since - timedelta(days=2)])
    keep = []
    for n in rows:
        tagged = bool(_ids(n["parent_ids"]) or _ids(n["molecule_ids"]))
        if NOISE.search(n["title"] or "") and not tagged:
            continue
        text = f"{n['title']} {n['summary'] or ''}"
        if not tagged and not (INDIA.search(text) and PHARMA.search(text)):
            continue
        n["tok"] = _tokens(n["title"] or "")
        keep.append(n)
    clusters: list[list[dict]] = []
    for n in keep:   # newest first; join the first cluster sharing two distinctive words (or the same group and topic words)
        for c in clusters:
            head = c[0]
            shared = n["tok"] & set().union(*(x["tok"] for x in c))
            same_group = set(_ids(n["parent_ids"])) & set(_ids(head["parent_ids"]))
            if len(shared) >= 2 or (same_group and len(shared) >= 1 and n["topic"] == head["topic"] != "general"):
                c.append(n)
                break
        else:
            clusters.append([n])
    out = []
    for c in clusters:
        best = max(c, key=lambda x: (len(x["summary"] or ""), x["topic"] != "general"))
        topic = next((x["topic"] for x in c if x["topic"] != "general"), "general")
        gids = sorted({g for x in c for g in _ids(x["parent_ids"])})
        mids = sorted({m for x in c for m in _ids(x["molecule_ids"])})
        outlets = len({x["source"] for x in c})
        score = TOPIC_W.get(topic, 1) + (2 if gids else 0) + min(outlets - 1, 4) * 1.5 + (6 if set(gids) & wg or set(mids) & wm else 0)
        out.append({"id": _sid("news", best["id"]), "type": "news", "kind": topic, "source": best["source"],
                    "title": best["title"], "facts": [x["title"] for x in c[:6]],
                    "summary": clean(best["summary"])[:900], "groups": gids, "molecules": mids, "outlets": outlets,
                    "links": [[x["source"], x["url"]] for x in c[:4] if x["url"]], "score": score,
                    "watched": bool(set(gids) & wg or set(mids) & wm), "when": str(c[-1]["published_at"])[:16]})
    return out


PRICE = re.compile(r"₹\s?([\d,.]+)\s*→\s*₹\s?([\d,.]+)")


def _events(cur, since: datetime, wg: set[int]) -> tuple[list[dict], dict[int, float]]:
    rows = db.rows(cur, """SELECT e.id, e.kind, e.severity, e.title, e.body, e.url, coalesce(e.source, '') AS source,
                                  e.entity_type, e.entity_id, c.parent_id AS co_parent
                           FROM events e LEFT JOIN companies c ON e.entity_type = 'company' AND c.id = e.entity_id
                           WHERE e.detected_at > ? AND e.kind <> 'news' ORDER BY e.detected_at DESC LIMIT 1500""", [since])
    moves: dict[int, float] = {}
    buckets: dict[tuple, list[dict]] = defaultdict(list)
    for e in rows:
        gid = e["entity_id"] if e["entity_type"] == "parent" else e["co_parent"]
        e["gid"] = gid
        if e["kind"] == "stock":
            m = re.search(r"([+-]\d+(?:\.\d+)?)%", e["title"] or "")
            if gid and m and abs(float(m.group(1))) > abs(moves.get(gid, 0)):
                moves[gid] = float(m.group(1))
            continue
        if SEV_W.get(e["severity"], 0) >= SEV_W["high"] and e["kind"] not in ("nsq", "filing"):
            buckets[("one", e["id"])].append(e)          # serious records stand alone
        else:
            buckets[(e["kind"], e["source"], gid if e["kind"] in ("launch", "filing", "approval", "trial") else None)].append(e)
    out = []
    for key, evs in buckets.items():
        e0 = evs[0]
        kind, sev = e0["kind"], max((x["severity"] for x in evs), key=lambda s: SEV_W.get(s, 0))
        gids = sorted({x["gid"] for x in evs if x["gid"]})
        if len(evs) == 1:
            title, facts = e0["title"], [e0["body"] or ""]
        else:
            prefix = (e0["title"] or "").split(":")[0].strip()
            pcts = [(float(b.replace(",", "")) / float(a.replace(",", "")) - 1) * 100
                    for x in evs for a, b in PRICE.findall(x["title"] or "") if float(a.replace(",", "") or 0)]
            avg = f", average {sum(pcts) / len(pcts):+.0f}%" if pcts else ""
            title = f"{prefix}: {len(evs)} records{avg}" if ":" in (e0["title"] or "") else f"{len(evs)} × {WORD.get(kind, kind)}: {e0['title']}"
            facts = [x["title"] for x in evs[:8]]
        score = SEV_W.get(sev, 0) + KIND_W.get(kind, 0) + min(len(evs), 10) * 0.2 + (6 if set(gids) & wg else 0)
        out.append({"id": _sid("ev", kind, e0["id"]), "type": "records", "kind": kind, "source": e0["source"], "title": title,
                    "facts": [f for f in facts if f], "summary": "", "groups": gids, "molecules": [], "outlets": 0,
                    "count": len(evs), "links": [[e0["source"] or "source", e0["url"]]] if e0["url"] else [], "score": score,
                    "watched": bool(set(gids) & wg), "severity": sev})
    return out, moves


def build(since: datetime, cur=None) -> dict:
    """All stories since `since`, best first, plus the market line. Saves the stories for their buttons."""
    ensure()
    cur = cur or db.cursor()
    wg, wm = watched(cur)
    mute = muted(cur)
    stories = _news(cur, since, wg, wm)
    recs, moves = _events(cur, since, wg)
    stories += recs
    # one NSQ story instead of a line per batch
    nsq = [s for s in stories if s["kind"] in ("nsq", "spurious") and s["type"] == "records"]
    if len(nsq) > 1:
        keep = max(nsq, key=lambda s: s["score"])
        keep["count"] = sum(s.get("count", 1) for s in nsq)
        keep["facts"] = [f for s in nsq for f in s["facts"]][:10]
        keep["title"] = f"{keep['count']} medicine batches failed quality tests"
        stories = [s for s in stories if s not in nsq or s is keep]
    # big share moves with no story of their own become one
    storied = {g for s in stories for g in s["groups"]}
    info = group_info(cur, sorted(storied | set(moves)))
    for gid, pct in moves.items():
        if gid not in storied and abs(pct) >= 5:
            name = info.get(gid, {}).get("name", f"group {gid}")
            stories.append({"id": _sid("mv", gid, date.today()), "type": "move", "kind": "stock", "source": "NSE", "groups": [gid],
                            "title": f"{name} shares {'up' if pct > 0 else 'down'} {abs(pct):.1f}% with no news in our feeds",
                            "facts": [f"biggest intraday move {pct:+.1f}%"], "summary": "", "molecules": [], "outlets": 0,
                            "links": [], "score": 2 + abs(pct) / 3 + (6 if gid in wg else 0), "watched": gid in wg})
    for s in stories:
        s["moves"] = {}
        for g in s["groups"]:     # the alert's biggest move, else today's close if it moved at least 1%
            i = info.get(g, {})
            today = i.get("change_pct") if i.get("quoted_at") and i["quoted_at"] > since else None
            pct = moves.get(g, today)
            if pct is not None and (g in moves or abs(pct) >= 1):
                s["moves"][str(g)] = round(pct, 1)
        s["names"] = {str(g): info[g]["name"] for g in s["groups"] if g in info}
        s["score"] -= 4 * mute.get(f"kind:{s['kind']}", 0) + 3 * mute.get(f"source:{s['source']}", 0)
        first = next(iter(s["names"].values()), "")
        s["short"] = (f"{_short_name(first)} {WORD.get(s['kind'], s['kind'])}" if first else " ".join((s["title"] or "").split()[:3]))[:22]
    stories = [s for s in stories if s["score"] > 0]
    stories.sort(key=lambda s: (not s["watched"], -s["score"]))
    index = cur.execute("SELECT price, change_pct FROM quotes WHERE ticker = '^CNXPHARMA' AND quoted_at > ?", [since]).fetchone()
    top_moves = sorted(moves.items(), key=lambda kv: -abs(kv[1]))[:4]
    market = {"index": {"level": index[0], "change_pct": index[1]} if index else None,
              "movers": [[info.get(g, {}).get("name", str(g)), p] for g, p in top_moves]}
    failing = [r[0] for r in cur.execute("""SELECT connector FROM (SELECT connector, status, row_number() OVER
                                            (PARTITION BY connector ORDER BY started_at DESC) rn FROM connector_runs)
                                            WHERE rn = 1 AND status = 'error'""").fetchall()]
    save(stories[:12])
    return {"stories": stories, "market": market, "failing": failing, "since": since}


def save(stories: list[dict]) -> None:
    if not stories:
        return
    with db.writer() as w:
        for s in stories:
            old = w.execute("SELECT data FROM bot_stories WHERE id = ?", [s["id"]]).fetchone()
            if old:   # keep a card already written
                card = json.loads(old[0]).get("card")
                if card:
                    s = {**s, "card": card}
            w.execute("INSERT OR REPLACE INTO bot_stories (id, data) VALUES (?, ?)", [s["id"], json.dumps(s, default=str)])


def get(sid: str) -> dict | None:
    ensure()
    r = db.cursor().execute("SELECT data FROM bot_stories WHERE id = ?", [sid]).fetchone()
    return json.loads(r[0]) if r else None


def update(sid: str, **fields) -> None:
    s = get(sid)
    if s:
        s.update(fields)
        with db.writer() as w:
            w.execute("UPDATE bot_stories SET data = ? WHERE id = ?", [json.dumps(s, default=str), sid])


def less(sid: str) -> dict | None:
    s = get(sid)
    if s:
        with db.writer() as w:
            w.execute("INSERT INTO bot_feedback (dim, value, story) VALUES ('kind', ?, ?)", [s["kind"], sid])
            if s["type"] == "records" or s.get("outlets", 0) <= 1:
                w.execute("INSERT INTO bot_feedback (dim, value, story) VALUES ('source', ?, ?)", [s["source"], sid])
    return s


def undo_less(sid: str) -> None:
    with db.writer() as w:
        w.execute("DELETE FROM bot_feedback WHERE story = ?", [sid])


def context(cur, s: dict) -> dict:
    """What the card's explanation can draw on: the story, its companies today, and their recent record."""
    from ..metrics import timeline
    gids = [int(g) for g in s["groups"]][:3]
    info = group_info(cur, gids)
    recent = {}
    for g in gids:
        try:
            ev = timeline.events(cur, "group", str(g), date.today() - timedelta(days=120), date.today(), None, 8)
            recent[info.get(g, {}).get("name", str(g))] = [f"{str(r.d)[:10]} {r.title[:110]}" for r in ev.itertuples()]
        except Exception:  # noqa: BLE001
            pass
    return {"story": {k: s.get(k) for k in ("title", "kind", "facts", "summary", "outlets", "count", "when")},
            "companies": [{"name": i["name"], "ticker": i["ticker"], "share_price": i["price"], "change_today_pct": i["change_pct"]}
                          for i in info.values()],
            "their_last_4_months": recent}
