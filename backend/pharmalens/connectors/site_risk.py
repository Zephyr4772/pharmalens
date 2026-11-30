"""Plant risk score (pharmalens/risk.py): retrained every week on every outcome known so far, then every Indian plant
with a US FDA inspection history is scored. Runs on Wednesday after the linker has placed Tuesday's FDA records."""
import json
from datetime import date, datetime

from .. import db
from .base import Connector

DDL = """
CREATE TABLE IF NOT EXISTS site_risk (
    site_key    VARCHAR PRIMARY KEY,
    scored_on   DATE,        -- 'asof' is reserved in DuckDB 2
    score       DOUBLE,      -- modelled chance of an OAI inspection or compliance action within 12 months
    pct         DOUBLE,      -- rank among scored plants, 0.01 = the riskiest 1%
    tier        VARCHAR,     -- high | elevated | typical
    facts       VARCHAR,     -- the features as of scored_on (JSON), for the site page
    model       VARCHAR,
    created_at  TIMESTAMP
)
"""


class SiteRisk(Connector):
    name = "site_risk"
    title = "Plant risk score (US FDA)"
    agency = "PharmaLens"
    schedule = {"trigger": "cron", "day_of_week": "wed", "hour": 5, "minute": 40}
    description = "Retrains on every known outcome and ranks Indian plants by the chance of an OAI inspection or FDA compliance action in 12 months."

    def run(self):
        from .. import risk
        with db.writer() as w:
            w.execute(DDL)
        scores, summary = risk.train_and_score(db.cursor(), date.today())
        rows = [(r.site_key, date.today(), float(r.score), float(r.pct), r.tier,
                 json.dumps({f: float(getattr(r, f)) for f in risk.FEATURES}), risk.MODEL, datetime.now()) for r in scores.itertuples()]
        with db.writer() as w:
            w.execute("DELETE FROM site_risk")
            if rows:
                w.executemany("INSERT INTO site_risk VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
        self.stats.rows_seen = self.stats.rows_new = len(rows)
        high = sum(1 for r in rows if r[4] == "high")
        self.stats.notes.append(f"{len(rows)} plants scored, {high} high; trained on {summary['train_rows']:,} site-quarters "
                                f"({summary['cutoffs'][0]} to {summary['cutoffs'][1]}), base rate {summary['base_rate']:.1%}")
