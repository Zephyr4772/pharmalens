"""The connector registry, the About page's grouping and the licence map stay consistent with each other."""
import pytest
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from pharmalens import licensing
from pharmalens.api.routers.live import AREAS, SHOW_COUNTS
from pharmalens.connectors import REGISTRY


@pytest.mark.parametrize("name", sorted(REGISTRY))
def test_every_schedule_parses(name):
    s = dict(REGISTRY[name].schedule)
    kind = s.pop("trigger")
    trigger = CronTrigger(timezone="Asia/Kolkata", **s) if kind == "cron" else IntervalTrigger(**s)
    assert trigger is not None


def test_every_job_is_in_exactly_one_about_section():
    names = [n for jobs in AREAS.values() for n in jobs]
    assert sorted(names) == sorted(REGISTRY), "a connector is missing from AREAS, listed twice, or unknown"


def test_every_job_has_a_title_and_agency():
    for name, cls in REGISTRY.items():
        assert cls.title and cls.agency, name


def test_every_registered_table_has_a_known_licence_class():
    for table in licensing.TABLES:
        assert licensing.table_class(table) in licensing.RANK, table


def test_tables_shown_on_the_about_page_are_registered():
    # derived tables (catalog, links) are internal by default; the source tables must carry their own class
    derived = {"products", "molecules", "combos", "companies", "parents", "makers", "sites", "entity_links", "events"}
    missing = [t for t in SHOW_COUNTS if t not in licensing.TABLES and t not in derived]
    assert not missing, missing


def test_public_downloads_would_only_ever_include_sellable_classes():
    assert licensing.SELLABLE == {licensing.OPEN, licensing.ATTRIBUTION, licensing.GAZETTE}
    assert not licensing.sellable("products")          # the Kaggle-built catalog is internal
    assert not licensing.sellable("reg_nsq")           # CDSCO lists need permission
    assert licensing.sellable("fda_inspections")       # US government work
