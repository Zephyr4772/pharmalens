"""Nightly history and metrics (pharmalens/metrics): snapshot what would otherwise be overwritten, then recompute every
metric. Runs after the linker (05:10) and the morning feeds, so the day's links and records are in."""
from .base import Connector


class MetricsDaily(Connector):
    name = "metrics_daily"
    title = "History and metrics (daily)"
    agency = "PharmaLens"
    schedule = {"trigger": "cron", "hour": 6, "minute": 30}
    description = "Records today's screener, risk scores, market shares and catalog changes, then recomputes every metric over time."

    def run(self):
        from .. import metrics
        from ..metrics import history
        metrics.ensure()          # the screener snapshot writes metric_value too
        h = history.run()
        r = metrics.run()
        from ..metrics import rules
        fired = rules.check()
        self.stats.rows_new = sum(r["rows"].values())
        self.stats.events_new = fired
        self.stats.notes.append(f"{len(r['rows'])} metrics, {self.stats.rows_new:,} values, {fired} metric alerts; history: "
                                + ", ".join(f"{k} {v}" for k, v in h.items()))
        bad = {k: v for k, v in h.items() if isinstance(v, str)} | r["failed"]
        if bad:
            raise RuntimeError("; ".join(f"{k}: {v}" for k, v in bad.items())[:800])
