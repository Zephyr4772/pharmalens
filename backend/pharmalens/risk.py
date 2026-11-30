"""Plant risk score: the chance that an Indian manufacturing site receives a US FDA "Official Action Indicated" (OAI)
inspection or a compliance action (warning letter, injunction) in the next 12 months, from its public record so far.

One feature builder serves training (many past cut-off dates, with the outcome that followed each) and daily scoring
(today's cut-off, no outcome). Only high-confidence site links (>= 0.85) are used. Every feature looks strictly before
the cut-off; the outcome looks strictly after it.

The universe is Indian sites with at least one US FDA inspection before the cut-off: a site FDA has never inspected
has no record to score.
"""
from datetime import date

import pandas as pd

from .linking.store import HIGH

# the model sees these columns, in this order
FEATURES = ["insp_5y", "oai_5y", "vai_5y", "nai_5y", "last_oai", "last_vai", "yrs_since_insp", "yrs_since_oai",
            "cites_3y", "actions_5y", "yrs_since_action", "refusals_1y", "refusals_3y", "nsq_3y", "group_flags_2y"]

EVENTS_SQL = f"""
WITH l AS (SELECT src_table, src_key, dst_id AS site_key FROM entity_links WHERE linker = 'site:records' AND confidence >= {HIGH}),
cites AS (SELECT inspection_id, count(*) n FROM fda_citations GROUP BY 1)
SELECT l.site_key,
       CASE WHEN i.classification ILIKE '%official action%' THEN 'OAI' WHEN i.classification ILIKE '%voluntary action%' THEN 'VAI'
            WHEN i.classification ILIKE '%no action%' THEN 'NAI' ELSE 'INSP' END AS kind,
       i.end_date AS d, coalesce(c.n, 0) AS n
FROM l JOIN fda_inspections i ON l.src_table = 'fda_inspections' AND i.inspection_id = l.src_key
LEFT JOIN cites c ON c.inspection_id = i.inspection_id
UNION ALL
SELECT l.site_key, 'ACTION', a.action_date, 1 FROM l JOIN fda_compliance_actions a ON l.src_table = 'fda_compliance_actions' AND a.case_id = l.src_key
UNION ALL
SELECT l.site_key, 'REFUSAL', r.refusal_date, 1 FROM l JOIN fda_import_refusals r
       ON l.src_table = 'fda_import_refusals' AND r.shipment_id || '|' || r.product_code = l.src_key
UNION ALL
SELECT l.site_key, 'NSQ', try_strptime(n.alert_month || '-01', '%Y-%m-%d')::DATE, 1 FROM l JOIN reg_nsq n
       ON l.src_table = 'reg_nsq' AND CAST(n.id AS VARCHAR) = l.src_key
"""

FRAME_SQL = """
WITH e AS (SELECT * FROM _events WHERE d IS NOT NULL),
s AS (SELECT site_key, parent_id FROM sites WHERE country = 'India' OR country IS NULL),
c AS (SELECT CAST(t AS DATE) AS t FROM _cutoffs),
u AS (SELECT DISTINCT s.site_key, s.parent_id, c.t FROM s CROSS JOIN c
      JOIN e ON e.site_key = s.site_key AND e.kind IN ('OAI', 'VAI', 'NAI', 'INSP') AND e.d < c.t),
f AS (
  SELECT u.site_key, u.parent_id, u.t,
    count(*) FILTER (WHERE e.kind IN ('OAI','VAI','NAI','INSP') AND e.d >= u.t - INTERVAL 5 YEAR AND e.d < u.t) AS insp_5y,
    count(*) FILTER (WHERE e.kind = 'OAI' AND e.d >= u.t - INTERVAL 5 YEAR AND e.d < u.t) AS oai_5y,
    count(*) FILTER (WHERE e.kind = 'VAI' AND e.d >= u.t - INTERVAL 5 YEAR AND e.d < u.t) AS vai_5y,
    count(*) FILTER (WHERE e.kind = 'NAI' AND e.d >= u.t - INTERVAL 5 YEAR AND e.d < u.t) AS nai_5y,
    arg_max(e.kind, e.d) FILTER (WHERE e.kind IN ('OAI','VAI','NAI','INSP') AND e.d < u.t) AS last_class,
    max(e.d) FILTER (WHERE e.kind IN ('OAI','VAI','NAI','INSP') AND e.d < u.t) AS last_insp,
    max(e.d) FILTER (WHERE e.kind = 'OAI' AND e.d < u.t) AS last_oai_d,
    coalesce(sum(e.n) FILTER (WHERE e.kind IN ('OAI','VAI','NAI','INSP') AND e.d >= u.t - INTERVAL 3 YEAR AND e.d < u.t), 0) AS cites_3y,
    count(*) FILTER (WHERE e.kind = 'ACTION' AND e.d >= u.t - INTERVAL 5 YEAR AND e.d < u.t) AS actions_5y,
    max(e.d) FILTER (WHERE e.kind = 'ACTION' AND e.d < u.t) AS last_action_d,
    count(*) FILTER (WHERE e.kind = 'REFUSAL' AND e.d >= u.t - INTERVAL 1 YEAR AND e.d < u.t) AS refusals_1y,
    count(*) FILTER (WHERE e.kind = 'REFUSAL' AND e.d >= u.t - INTERVAL 3 YEAR AND e.d < u.t) AS refusals_3y,
    count(*) FILTER (WHERE e.kind = 'NSQ' AND e.d >= u.t - INTERVAL 3 YEAR AND e.d < u.t) AS nsq_3y,
    count(*) FILTER (WHERE e.kind IN ('OAI', 'ACTION') AND e.d >= u.t - INTERVAL 2 YEAR AND e.d < u.t) AS own_flags_2y,
    (count(*) FILTER (WHERE e.kind IN ('OAI', 'ACTION') AND e.d >= u.t AND e.d < u.t + INTERVAL 1 YEAR) > 0)::INTEGER AS label,
    min(e.d) FILTER (WHERE e.kind IN ('OAI', 'ACTION') AND e.d >= u.t AND e.d < u.t + INTERVAL 1 YEAR) AS label_d
  FROM u JOIN e ON e.site_key = u.site_key GROUP BY ALL)
SELECT f.*,
  -- the rest of the corporate group's OAI inspections and compliance actions in the last 2 years (this site excluded)
  CASE WHEN f.parent_id IS NULL THEN 0 ELSE sum(f.own_flags_2y) OVER (PARTITION BY f.parent_id, f.t) - f.own_flags_2y END AS group_flags_2y
FROM f
"""


# tiers by rank among scored plants, with the hit rate each tier showed on 2022-2025 cut-offs (analysis/site_risk_eval.py,
# docs/site-risk-report.md): the share that got an OAI inspection or a compliance action within 12 months
TIERS = [("high", 0.10, "about 15%"), ("elevated", 0.30, "about 3-6%"), ("typical", 1.00, "about 2%")]
MODEL = "gbm-2026-11-30"


def _x(df: pd.DataFrame) -> pd.DataFrame:
    import numpy as np
    x = df[FEATURES].copy()
    counts = [f for f in FEATURES if not f.startswith(("last_", "yrs_"))]
    x[counts] = np.log1p(x[counts])
    return x


def train_and_score(cur, today: date | None = None) -> tuple[pd.DataFrame, dict]:
    """Fit gradient boosting on every quarterly cut-off from 2015 whose 12-month outcome is known, then score every
    eligible site as of today. Returns the scores (site_key, score, pct, tier, features) and a summary."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    today = today or date.today()
    last = (pd.Timestamp(today) - pd.DateOffset(months=13)).to_period("Q").start_time.date()
    cutoffs = list(pd.date_range("2015-01-01", last, freq="QS").date)
    hist = frame(cur, cutoffs + [today])
    train, now = hist[pd.to_datetime(hist["t"]).dt.date < today], hist[pd.to_datetime(hist["t"]).dt.date == today].copy()
    m = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, l2_regularization=1.0, random_state=0)
    m.fit(_x(train), train["label"])
    now["score"] = m.predict_proba(_x(now))[:, 1]
    now["pct"] = now["score"].rank(ascending=False, pct=True)        # 0.01 = the riskiest 1%
    now["tier"] = now["pct"].map(lambda p: next(t for t, cut, _ in TIERS if p <= cut))
    summary = {"model": MODEL, "train_rows": int(len(train)), "train_sites": int(train.site_key.nunique()),
               "base_rate": round(float(train.label.mean()), 4), "cutoffs": [str(cutoffs[0]), str(cutoffs[-1])], "scored": int(len(now))}
    return now, summary


def frame(cur, cutoffs: list[date]) -> pd.DataFrame:
    """One row per (site, cut-off): the FEATURES as of the cut-off, plus `label` (did an OAI inspection or compliance
    action follow within 12 months) for cut-offs old enough to know."""
    cur.execute(f"CREATE OR REPLACE TEMP TABLE _events AS {EVENTS_SQL}")
    cur.register("_cutoffs", pd.DataFrame({"t": pd.to_datetime(cutoffs)}))
    try:
        df = cur.execute(FRAME_SQL).df()
    finally:
        cur.unregister("_cutoffs")
        cur.execute("DROP TABLE IF EXISTS _events")
    t = pd.to_datetime(df["t"])
    years = lambda col: ((t - pd.to_datetime(df[col])).dt.days / 365.25).clip(upper=10).fillna(10)   # noqa: E731
    df["last_oai"] = (df["last_class"] == "OAI").astype(int)
    df["last_vai"] = (df["last_class"] == "VAI").astype(int)
    df["yrs_since_insp"] = years("last_insp")
    df["yrs_since_oai"] = years("last_oai_d")
    df["yrs_since_action"] = years("last_action_d")
    for c in FEATURES:
        df[c] = df[c].fillna(0).astype(float)
    return df
