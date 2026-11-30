"""Briefings and story cards.

A briefing is a handful of numbered stories (bot/stories.py) in plain English, each with why it matters, and a button
per story. Tapping one opens its card: a fuller explanation with the companies' share moves and recent record, the
sources, and three questions to ask next (tap one and Specs answers it). Facts come from the database only; the model
only words them. When no model answers, the same layout is filled from the facts, so a briefing never fails.
"""
import json
import logging
import re
from datetime import datetime, timedelta

from .. import db
from . import llm, stories

log = logging.getLogger("drugden.briefing")
SHOWN = 5
# importance weights the terminal's investor screen (api/routers/invest.py) ranks events by; the briefing's own
# ranking lives in stories.py
SEV_W = {"critical": 6, "high": 4, "medium": 2, "info": 1}
KIND_W = {"spurious": 3, "ban": 3, "results": 3, "recall": 2, "usfda": 2, "shortage": 2, "price_notification": 2, "trial": 2,
          "nsq": 1, "launch": 1, "approval": 1, "filing": 1, "results_due": 1, "gazette": 1, "tender": 0}

BRIEF_STYLE = """You write DrugDen's {label}, read on a phone by an investor / equity analyst following Indian pharma.
You get numbered stories as JSON (facts from our database and news wire). For each, write:
- "title": the story in plain words, max 12 words, the company first, no jargon (say "US FDA found problems at a plant",
  not "Form 483 with 7 observations"); keep the key number.
- "why": max 22 words: why it matters and for whom (revenue, market access, regulatory risk, pricing, competition),
  or what to watch next. If the facts don't say why, give the plain consequence; never invent causes or numbers.
- "button": 1-3 words naming the story for a button (e.g. "Zydus deal", "Natco FDA").
Also "headline": one line (max 14 words) that sums up the period for this reader.
Reply with JSON only: {{"headline": "...", "items": [{{"n": 1, "title": "...", "why": "...", "button": "..."}}, ...]}}"""

CARD_STYLE = """You explain one Indian-pharma story to an investor / equity analyst on a phone. Use ONLY the JSON facts.
"explain": 3-5 short sentences in plain English: what happened; why it matters and for whom (how big, if the facts say);
what to watch next. Define jargon in passing (OAI, 483, ANDA, NSQ, DPCO, biosimilar). If the cause or size isn't in the
facts, say it isn't known yet; never guess. Mention a share move only if one is given.
"questions": the 3 follow-up questions this reader would most likely ask next, each max 55 characters, answerable from
market data, company records or a news search (e.g. "What does Sintetica make?", "How big is this for Zydus?").
Reply with JSON only: {"explain": "...", "questions": ["...", "...", "..."]}"""


def _json(text: str) -> dict | None:
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except ValueError:
        return None


def _model(system: str, payload) -> dict | None:
    try:
        step = llm.complete(system, [{"role": "user", "text": json.dumps(payload, default=str, ensure_ascii=False)}], [])
        return _json(step.get("text") or "")
    except Exception as e:  # noqa: BLE001 — fall back to the facts
        log.warning("briefing model failed: %s", e)
        return None


def _first_sentence(text: str, n: int = 160) -> str:
    t = re.split(r"(?<=[.!?])\s", (text or "").strip())[0]
    return t[:n].rstrip() + ("…" if len(t) > n else "")


def _fallback_why(s: dict) -> str:
    """Without a model: the summary's first sentence, or what the records are, or another outlet's angle."""
    if s["summary"]:
        return _first_sentence(s["summary"], 150)
    if s.get("type") == "records" and s.get("count", 0) > 1:
        return "e.g. " + "; ".join(f.split(":", 1)[-1].strip()[:50] for f in s["facts"][:2])
    other = [f for f in s["facts"][1:] if f and f.lower() != s["title"].lower()]
    return other[0][:150] if other else ""


def _meta(s: dict) -> str:
    bits = []
    if s.get("outlets", 0) > 1:
        bits.append(f"{s['outlets']} outlets")
    if s.get("count", 0) > 1 and "records" not in s["title"]:
        bits.append(f"{s['count']} records")
    for g, pct in (s.get("moves") or {}).items():
        bits.append(f"{stories._short_name(s['names'].get(g, ''))} {pct:+.1f}% today")
    return (" · " + " · ".join(bits)) if bits else ""


def _market(m: dict) -> str:
    parts = []
    if m.get("index"):
        parts.append(f"Nifty Pharma {m['index']['change_pct']:+.1f}%")
    parts += [f"{stories._short_name(n)} {p:+.1f}%" for n, p in m.get("movers", [])[:3]]
    return ("**Market:** " + " · ".join(parts)) if parts else ""


def write(label: str, since: datetime):
    """(Reply or None when nothing is worth a message, the built stories)."""
    from .commands import Reply, cb, link
    built = stories.build(since)
    top = built["stories"][:SHOWN]
    if not top:
        return None, built
    payload = [{"n": i + 1, "title": s["title"], "kind": s["kind"], "facts": s["facts"][:4], "summary": s["summary"][:400],
                "companies": list(s["names"].values()), "share_moves_today_pct": s.get("moves"), "outlets": s.get("outlets"),
                "records": s.get("count")} for i, s in enumerate(top)]
    words = _model(BRIEF_STYLE.format(label=label), payload) or {}
    items = {int(x.get("n", 0)): x for x in words.get("items", []) if isinstance(x, dict)}
    hours = max(1, round((datetime.now() - since).total_seconds() / 3600))
    lines = [f"**{label}** · {datetime.now():%d %b}", words.get("headline") or f"{len(built['stories'])} stories since {since:%d %b %H:%M}.", ""]
    buttons, row = [], []
    for i, s in enumerate(top, 1):
        w = items.get(i, {})
        title = (w.get("title") or s["title"]).strip()[:140]
        why = (w.get("why") or _fallback_why(s)).strip()
        lines.append(f"**{i}.** {'⭐ ' if s['watched'] else ''}**{title}**{_meta(s)}" + (f"\n→ {why}" if why else ""))
        lines.append("")
        label_b = (w.get("button") or s["short"]).strip()[:20]
        row.append(cb(f"{i} · {label_b}", f"st:{s['id']}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    rest = len(built["stories"]) - len(top)
    mk = _market(built["market"])
    if mk:
        lines.append(mk)
    if built["failing"]:
        lines.append(f"⚠️ Feeds failing: {', '.join(built['failing'][:5])}")
    lines.append(f"\nTap a number for the full story and questions to ask." + (f" {rest} smaller items under All events." if rest > 0 else ""))
    buttons.append([cb("All events", f"events:{hours}"), cb("What changed", "ch:7d"), link("Terminal", "/")])
    return Reply("\n".join(lines).strip(), buttons), built


def card(sid: str):
    """A story's card: explanation, companies today, sources, questions to tap, and actions."""
    from .commands import Reply, cb
    s = stories.get(sid)
    if not s:
        return [Reply("That story has expired. /brief for the latest.")]
    c = s.get("card")
    if not c:
        ctx = stories.context(db.cursor(), s)
        c = _model(CARD_STYLE, ctx) or {}
        if not c.get("explain"):
            if s.get("type") == "records" and s.get("count", 0) > 1:
                fallback = f"{s['count']} records from {s['source'] or 'our feeds'} in this period."
            else:
                fallback = s["summary"] or "\n".join(f"- {f}" for f in s["facts"][:6])
            c = {"explain": fallback}
        qs = [q.strip() for q in c.get("questions", []) if isinstance(q, str) and q.strip()][:3]
        c["questions"] = qs or _default_questions(s)
        stories.update(sid, card=c)
    lines = [f"**{s['title']}**", "", c["explain"]]
    if s.get("type") == "records" and s.get("count", 0) > 1:
        lines += ["", "Examples:"] + [f"- {f[:120]}" for f in s["facts"][:5]]
    if s.get("moves"):
        lines.append("\n" + " · ".join(f"{s['names'].get(g, g)} {p:+.1f}% today" for g, p in s["moves"].items()))
    if s.get("links"):
        lines.append("\nSources: " + " · ".join(f"[{src[:30]}]({url})" for src, url in s["links"][:4]))
    buttons = [[cb(f"❓ {q[:48]}", f"ask:{sid}|{i}")] for i, q in enumerate(c["questions"])]
    acts = []
    gid = s["groups"][0] if s.get("groups") else None
    if gid:
        name = stories._short_name(s["names"].get(str(gid), "")) or "Company"
        acts += [cb(name, f"co:{gid}"), cb("Chart", f"cg:{gid}"), cb("Watch", f"w:{gid}")]
    acts.append(cb("👎 Less like this", f"less:{sid}"))
    buttons.append(acts)
    return [Reply("\n".join(lines), buttons)]


def _default_questions(s: dict) -> list[str]:
    name = stories._short_name(next(iter(s.get("names", {}).values()), ""))
    if name:
        return [f"What else is happening at {name}?", f"How has {name} stock done this year?", f"How does {name} compare with peers?"]
    return ["Why does this matter?", "Who is most affected?", "Has this happened before?"]


def question(sid: str, i: int) -> str | None:
    """The tapped question, with the story attached so the agent knows what 'this' is."""
    s = stories.get(sid)
    qs = ((s or {}).get("card") or {}).get("questions") or []
    if not s or i >= len(qs):
        return None
    names = ", ".join(f"{n} (parents.id {g})" for g, n in s.get("names", {}).items())
    return (f"{qs[i]}\n\n[About the story: {s['title']}. Facts: {'; '.join(s['facts'][:4])}."
            + (f" Companies: {names}." if names else "") + "]")


def label_for(now: datetime | None = None) -> str:
    h = (now or datetime.now()).hour
    return "Morning brief" if h < 12 else "Midday brief" if h < 17 else "Evening wrap"


def default_since(hours: int = 12) -> datetime:
    return datetime.now() - timedelta(hours=hours)
