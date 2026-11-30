"""Briefing stories against the live schema: duplicates merge, noise drops, runs collapse, the watchlist leads,
"less like this" demotes, cards fall back to the facts when no model answers, and quiet periods send nothing."""
from datetime import datetime, timedelta
from pathlib import Path

import duckdb
import pytest

from pharmalens import db
from pharmalens.bot import briefing, commands, llm, stories

SCHEMA = (Path(__file__).parent / "fixtures" / "live_schema.sql").read_text(encoding="utf-8")
SINCE = datetime.now() - timedelta(hours=12)


@pytest.fixture()
def conn(monkeypatch):
    c = duckdb.connect()
    c.execute(SCHEMA)
    monkeypatch.setattr(db, "_conn", c)
    monkeypatch.setattr(llm, "complete", lambda *a, **k: (_ for _ in ()).throw(llm.LLMError("no model in tests")))
    monkeypatch.setenv("PHARMALENS_OWNERS", "owner@x")
    c.execute("INSERT INTO parents (id, slug, name, ticker) VALUES (5, 'zydus', 'Zydus Lifesciences', 'ZYDUSLIFE'), "
              "(83, 'rpg', 'RPG Life Sciences', 'RPGLIFE'), (4, 'lupin', 'Lupin', 'LUPIN')")
    yield c
    c.close()


def _news(c, i, title, source, topic="general", parents=None, summary=None):
    c.execute("""INSERT INTO news (id, published_at, source, title, url, summary, topic, parent_ids, fetched_at)
                 VALUES (?, now() - INTERVAL 1 HOUR, ?, ?, ?, ?, ?, ?, now())""", [i, source, title, f"https://x/{i}", summary, topic, parents])


def _event(c, i, kind, severity, title, source="feed", etype=None, eid=None):
    c.execute("""INSERT INTO events (id, ts, detected_at, kind, severity, title, source, entity_type, entity_id, dedupe_key)
                 VALUES (?, now(), now() - INTERVAL 1 HOUR, ?, ?, ?, ?, ?, ?, ?)""", [i, kind, severity, title, source, etype, eid, f"k{i}"])


def test_same_story_from_several_outlets_is_one_and_foreign_news_is_dropped(conn):
    _news(conn, 1, "Zydus to acquire Sintetica for CHF 190 million", "Express Pharma", "deal", "5",
          "Zydus signed a deal &#038; more. The post Zydus to acquire appeared first on Express Pharma.")
    _news(conn, 2, "Zydus Life to buy Swiss drugmaker Sintetica in a deal worth $227 million", "Economic Times", "general", "5")
    _news(conn, 3, "Zydus Lifesciences to acquire Sintetica through UK unit", "Multibagg", "deal", "5")
    _news(conn, 4, "Dong-A Socio marks first founding day after holding merger", "Seoul Daily", "deal")
    _news(conn, 5, "Asian Granito India completes disposal of 26% stake", "Wire", "deal")
    _news(conn, 6, "Bank stocks and FPT cannot carry the VN-Index", "Vietnam.vn")
    out = stories.build(SINCE)["stories"]
    assert len(out) == 1
    s = out[0]
    assert s["outlets"] == 3 and s["groups"] == [5] and s["kind"] == "deal"
    assert s["summary"] == "Zydus signed a deal & more."
    assert s["short"].startswith("Zydus")


def test_runs_of_small_records_collapse_and_big_moves_stand_alone(conn):
    for i, (a, b) in enumerate([(100, 120), (50, 60), (10, 11)], 1):
        _event(conn, i, "price_notification", "info", f"Jan Aushadhi MRP change: Item {i} ₹{a} → ₹{b}", "PMBI")
    for i, pct in enumerate([5.1, 11.4, 8.9], 10):
        _event(conn, i, "stock", "high", f"RPG Life Sciences ▲ +{pct}% at ₹2,700", "NSE", "parent", 83)
    _event(conn, 20, "usfda", "high", "Warning letter to a plant", "FDA")
    out = {s["kind"]: s for s in stories.build(SINCE)["stories"]}
    assert out["price_notification"]["count"] == 3 and "average +17%" in out["price_notification"]["title"]
    assert out["stock"]["title"].startswith("RPG Life Sciences shares up 11.4%")
    assert out["usfda"]["score"] > out["price_notification"]["score"]


def test_watchlist_leads_and_less_like_this_demotes(conn):
    _event(conn, 1, "usfda", "high", "Warning letter to a plant", "FDA")
    _news(conn, 2, "Lupin launches a generic in the US", "Express Pharma", "approval", "4")
    first = stories.build(SINCE)["stories"]
    assert first[0]["kind"] == "usfda"
    conn.execute("INSERT INTO watchlist VALUES ('owner@x', 'g:lupin', 'Lupin', NULL, now())")
    built = stories.build(SINCE)["stories"]
    assert built[0]["watched"] and built[0]["groups"] == [4]
    conn.execute("DELETE FROM watchlist")
    usfda = next(s for s in built if s["kind"] == "usfda")
    commands.callback(f"less:{usfda['id']}")
    after = {s["kind"]: s["score"] for s in stories.build(SINCE)["stories"]}
    assert after.get("usfda", 0) < usfda["score"]
    commands.callback(f"more:{usfda['id']}")
    assert {s["kind"]: s["score"] for s in stories.build(SINCE)["stories"]}["usfda"] == pytest.approx(usfda["score"])


def test_brief_and_card_without_a_model(conn):
    assert briefing.write("Evening wrap", SINCE)[0] is None          # nothing happened: no message
    _news(conn, 1, "Zydus to acquire Sintetica for CHF 190 million", "Express Pharma", "deal", "5", "Zydus signed a deal.")
    reply, _ = briefing.write("Evening wrap", SINCE)
    assert "**1.**" in reply.text and "Zydus signed a deal." in reply.text
    datas = [t[3:] for row in reply.buttons for _, t in row if t.startswith("cb:")]
    assert all(len(d.encode()) <= 64 for d in datas)
    sid = datas[0].split(":", 1)[1]
    card = commands.callback(f"st:{sid}")[0]
    asks = [t for row in card.buttons for _, t in row if t.startswith("cb:ask:")]
    assert len(asks) == 3 and any(t == "cb:co:5" for row in card.buttons for _, t in row)
    q = briefing.question(sid, 0)
    assert q.startswith("What else is happening at Zydus?") and "parents.id 5" in q
    assert stories.get(sid)["card"]["questions"]                       # cached for the next tap
