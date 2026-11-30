"""The Telegram bot's metrics commands: wiring, metric words, button limits, agent tools."""
from pharmalens.bot import commands, insight, tools
from pharmalens.metrics import catalogue


def test_commands_are_wired_and_listed():
    for name in ("trend", "metrics", "vs", "cliff", "supplier", "changes", "report", "books", "alerts", "dash"):
        assert name in commands.HANDLERS
        assert name in dict(commands.COMMANDS)
    assert commands.HANDLERS["compare"] is insight.vs          # the old /compare now opens the peer table
    for action in ("tr", "al", "pin", "tx", "mx", "vx", "cl", "clx", "sup", "sx", "ch", "bk", "ra", "dash", "help"):
        assert action in commands.CALLBACKS
    listed = {c for _, cmds in commands.MENU for c in cmds}
    assert listed == {c for c, _ in commands.COMMANDS}, "every command sits in exactly one help section"


def test_metric_words():
    ids = {m["id"] for m in catalogue()}
    assert set(insight.SYNONYMS.values()) <= ids, set(insight.SYNONYMS.values()) - ids
    assert insight.resolve_metric("oai rate")["id"] == "fda.oai_rate"
    assert insight.resolve_metric("warning letters")["id"] == "fda.actions"
    assert insight.resolve_metric("nsq.failures")["id"] == "nsq.failures"
    assert insight.resolve_metric("market cap")["id"] == "mkt.cap"
    assert insight.resolve_metric("zzzz qqq") is None


def test_split_period_and_entity():
    assert insight._split("oai rate for sun 10y") == ("oai rate", "sun", "10y")
    assert insight._split("nsq of paracetamol")[:2] == ("nsq", "paracetamol")
    assert insight._split("market cap for india")[2] == "5y"     # default period (no name lookup needed in CI)


def test_button_tokens_fit_telegram():
    worst = {"metric": "screen.plant_refusals_1y", "scope": "molecule", "key": "123456", "label": "x" * 200}
    t = insight.tok(worst)
    for data in (f"tr:{t}|all", f"al:{t}|change|50", f"al:{t}|above|123456789.5", f"pin:{t}|10y", f"tx:{t}|10y"):
        assert len(data.encode()) <= 64
    assert insight.untok(t) == worst
    assert insight.untok("nope") is None
    for _ in range(2100):                                       # the registry is bounded
        insight.tok({})
    assert len(insight._TOK) <= 2000 and insight.untok(t) is None


def test_agent_tools_registered():
    names = {t["name"] for t in tools.TOOL_SPECS}
    assert {"list_metrics", "metric_series", "compare_groups", "patent_cliff", "supplier_check", "what_changed"} <= names
    assert all("fn" not in t for t in tools.TOOL_SPECS)
    assert len(tools.list_metrics()["metrics"]) == len(catalogue())
