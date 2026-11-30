"""Metrics and history run against the live schema (tests/fixtures/live_schema.sql, no data), so every query is checked
against the real columns and this DuckDB version; a few synthetic records check the arithmetic."""
from datetime import date
from pathlib import Path

import duckdb
import pytest

from pharmalens import db, licensing, metrics
from pharmalens.metrics import history
from pharmalens.metrics.defs import DERIVED, METRICS

SCHEMA = (Path(__file__).parent / "fixtures" / "live_schema.sql").read_text(encoding="utf-8")


@pytest.fixture()
def conn(monkeypatch):
    c = duckdb.connect()
    c.execute(SCHEMA)
    monkeypatch.setattr(db, "_conn", c)
    metrics.ensure()
    history.ensure()
    yield c
    c.close()


def test_metric_ids_are_unique():
    ids = [m["id"] for m in metrics.catalogue()]
    assert len(ids) == len(set(ids))


def test_every_metric_has_a_scope_and_known_sources():
    for m in METRICS:
        assert metrics.scopes(m), m.id
        for t in m.sources:
            assert t in licensing.TABLES, f"{m.id}: {t} has no licence entry"


def test_derived_metrics_point_at_counts():
    for d in DERIVED:
        assert d.num in metrics.BY_ID and d.den in metrics.BY_ID, d.id


@pytest.mark.parametrize("m", METRICS, ids=[m.id for m in METRICS])
def test_every_metric_query_runs_on_the_live_schema(conn, m):
    df = metrics.compute(conn.cursor(), m)
    assert list(df.columns) == ["day", "scope", "key", "value"]


def test_run_stores_nothing_on_an_empty_database_without_failing(conn):
    r = metrics.run()
    assert not r["failed"], r["failed"]


def test_counts_and_rates_from_records(conn):
    rows = [("i1", "2024-03-05", "Official Action Indicated (OAI)"), ("i2", "2024-03-20", "No Action Indicated (NAI)"),
            ("i3", "2024-06-01", "Voluntary Action Indicated (VAI)"), ("i4", "2023-01-10", "No Action Indicated (NAI)")]
    for iid, d, cls in rows:
        conn.execute("INSERT INTO fda_inspections (inspection_id, country, end_date, classification) VALUES (?, 'India', ?, ?)", [iid, d, cls])
    conn.execute("INSERT INTO fda_inspections (inspection_id, country, end_date, classification) VALUES ('us1', 'United States', '2024-03-01', 'x')")
    metrics.run(["fda.inspections", "fda.oai"])
    cur = conn.cursor()
    by_month = metrics.series(cur, "fda.inspections", "market", ["IN"], date(2024, 1, 1), date(2024, 6, 30), "month")
    assert by_month["value"].tolist() == [0, 0, 2, 0, 0, 1]          # quiet months are zeros, US inspections are excluded
    rate = metrics.series(cur, "fda.oai_rate", "market", ["IN"], date(2024, 1, 1), date(2024, 12, 31), "year")
    assert rate["value"].tolist() == pytest.approx([100 / 3])
    cats = metrics.series(cur, "fda.inspections", "category", [], None, None, "year")
    assert set(cats["key"]) == {"OAI", "NAI", "VAI"}


def test_snapshot_metrics_keep_each_day(conn):
    conn.execute("INSERT INTO products (id, name, is_discontinued, therapeutic_class) VALUES (1, 'a', false, 'X'), (2, 'b', false, 'X'), (3, 'c', true, 'X')")
    m = metrics.BY_ID["catalog.active_skus"]
    metrics.store(m, metrics.compute(conn.cursor(), m), date.today())
    conn.execute("UPDATE metric_value SET day = '2026-01-01' WHERE metric = 'catalog.active_skus'")   # pretend that was an earlier day
    metrics.store(m, metrics.compute(conn.cursor(), m), date.today())
    days = conn.execute("SELECT count(DISTINCT day) FROM metric_value WHERE metric = 'catalog.active_skus' AND scope = 'market'").fetchone()[0]
    assert days == 2
    assert conn.execute("SELECT value FROM metric_value WHERE metric = 'catalog.active_skus' AND scope = 'market' AND day = current_date").fetchone()[0] == 2


def test_catalog_changes_record_old_and_new_values(conn):
    conn.execute("INSERT INTO products (id, name, mrp, is_discontinued) VALUES (1, 'a', 10, false), (2, 'b', 20, false)")
    assert history.catalog(date(2026, 1, 1)) == 0                      # first run: the baseline
    conn.execute("UPDATE products SET mrp = 12 WHERE id = 1")
    conn.execute("UPDATE products SET is_discontinued = true WHERE id = 2")
    conn.execute("INSERT INTO products (id, name, mrp) VALUES (3, 'c', 5)")
    assert history.catalog(date(2026, 1, 2)) == 3
    got = set(conn.execute("SELECT product_id, field, old_value, new_value FROM catalog_changes").fetchall())
    assert got == {(1, "mrp", "10.0", "12.0"), (2, "is_discontinued", "false", "true"), (3, "listed", None, "new product")}


def test_compare_periods(conn):
    for iid, d, cls in [("a", "2024-01-10", "Official Action Indicated (OAI)"), ("b", "2024-02-10", "No Action Indicated (NAI)"),
                        ("c", "2024-02-20", "No Action Indicated (NAI)"), ("d", "2024-02-25", "Official Action Indicated (OAI)")]:
        conn.execute("INSERT INTO fda_inspections (inspection_id, country, end_date, classification) VALUES (?, 'India', ?, ?)", [iid, d, cls])
    metrics.run(["fda.inspections", "fda.oai"])
    rows = {r["metric"]: r for r in metrics.compare(conn.cursor(), "market", "IN", date(2024, 2, 1), date(2024, 2, 29))}
    assert (rows["fda.inspections"]["before"], rows["fda.inspections"]["now"], rows["fda.inspections"]["pct"]) == (1, 3, 200)
    assert rows["fda.oai_rate"]["before"] == pytest.approx(100) and rows["fda.oai_rate"]["now"] == pytest.approx(100 / 3)


def test_metric_rule_fires_once_per_period(conn):
    from pharmalens.metrics import rules
    rules.ensure()
    for iid, d in [("a", "2024-03-05"), ("b", "2024-03-20"), ("c", "2024-03-25")]:
        conn.execute("INSERT INTO fda_inspections (inspection_id, country, end_date, classification) VALUES (?, 'India', ?, 'NAI')", [iid, d])
    metrics.run(["fda.inspections"])
    rid = rules.new_rule("me", "fda.inspections", "market", "IN", "above", 2, "month")
    assert rules.check(date(2024, 3, 31)) == 1
    assert rules.check(date(2024, 3, 31)) == 0                                  # same period: not again
    assert conn.execute("SELECT count(*) FROM events WHERE kind = 'metric_alert'").fetchone()[0] == 1
    conn.execute("UPDATE metric_rules SET cond = 'change', threshold = 50 WHERE id = ?", [rid])
    conn.execute("UPDATE metric_rules SET last_fired = NULL WHERE id = ?", [rid])
    assert rules.check(date(2024, 4, 30)) == 1                                  # April 0 against March 3: -100%


def test_peer_comparison_highlights_best_and_worst(conn):
    from pharmalens.metrics import peers
    conn.execute("INSERT INTO parents (id, slug, name) VALUES (1, 'a', 'Alpha'), (2, 'b', 'Beta')")
    conn.execute("""INSERT INTO metric_value VALUES (current_date, 'fda.oai', 'group', '1', 3, 'derived'),
                    (current_date, 'fda.oai', 'group', '2', 1, 'derived'), (current_date, 'fda.inspections', 'group', '1', 6, 'derived'),
                    (current_date, 'fda.inspections', 'group', '2', 4, 'derived')""")
    out = peers.compare(conn.cursor(), ["1", "2"])
    rows = {r["metric"]: r for r in out["rows"]}
    assert rows["fda.oai"]["values"] == {"1": 3, "2": 1} and (rows["fda.oai"]["best"], rows["fda.oai"]["worst"]) == (1, 3)
    assert rows["fda.oai_rate"]["values"]["1"] == pytest.approx(50) and rows["fda.oai_rate"]["values"]["2"] == pytest.approx(25)
    assert [g["name"] for g in out["groups"]] == ["Alpha", "Beta"]


def test_due_diligence_verdict_is_the_worst_check(conn):
    from pharmalens.diligence import check
    conn.execute("INSERT INTO makers (maker_key, name) VALUES ('acme', 'Acme Labs')")
    conn.execute("INSERT INTO sites (site_key, maker_key, maker_name) VALUES ('st:acme|1', 'acme', 'Acme Labs')")
    conn.execute("INSERT INTO fda_inspections (inspection_id, country, end_date, classification) VALUES ('i1', 'India', current_date - 30, 'Official Action Indicated (OAI)')")
    conn.execute("""INSERT INTO entity_links (linker, src_table, src_key, dst_type, dst_id, method, confidence)
                    VALUES ('site:records', 'fda_inspections', 'i1', 'site', 'st:acme|1', 'same_fei', 0.95)""")
    out = check(conn.cursor(), "acme")
    levels = {c["area"]: c["level"] for c in out["checks"]}
    assert levels["US FDA inspections"] == "red" and levels["Quality (India)"] == "green" and out["verdict"] == "red"
    assert check(conn.cursor(), "nobody") == {}


def test_patent_cliff_and_provenance_run_on_the_live_schema(conn):
    from pharmalens.cliff import cliff
    conn.execute("INSERT INTO parents (id, slug, name) VALUES (7, 'sun', 'Sun')")
    conn.execute("""INSERT INTO us_orange_book (application_number, product_number, brand, ingredients, app_type, marketing_status, applicant)
                    VALUES ('N1', '001', 'BRANDX', 'DRUGX', 'N', 'HUMAN PRESCRIPTION DRUG', 'ORIGINATOR')""")
    conn.execute("""INSERT INTO us_orange_book (application_number, product_number, ingredients, app_type, marketing_status, parent_id)
                    VALUES ('A1', '001', 'DRUGX', 'A', 'HUMAN PRESCRIPTION DRUG', 7)""")
    conn.execute("INSERT INTO us_patents (application_number, product_number, kind, expires_on) VALUES ('N1', '001', 'patent', current_date + 400)")
    df = cliff(conn.cursor(), 5)
    assert list(df["ingredients"]) == ["DRUGX"] and df["indian_groups"].iloc[0] == 1 and df["indian_holders"].iloc[0] == "Sun"
    p = metrics.provenance(conn.cursor(), "fda.oai_rate")
    assert p["through"] is None and any("FDA" in s or "US" in s for s in p["sources"])
