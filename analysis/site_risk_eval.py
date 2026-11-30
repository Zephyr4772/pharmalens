"""Evaluate the plant risk score (pharmalens/risk.py) on a strict time split, then fit the production model.

    py -3 analysis/site_risk_eval.py <risk_frame.parquet> [out_dir]

Train on cut-offs up to 2021-01 (every outcome known by 2022-01); test on cut-offs from 2022-01. Compares a constant
prior, two rules an analyst might use, logistic regression and gradient boosting. Confidence intervals resample whole
sites (a site appears at many cut-offs), 1,000 times. Writes the report and the production model's coefficients.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from pharmalens.risk import FEATURES  # noqa: E402

COUNTS = [f for f in FEATURES if not f.startswith(("last_", "yrs_"))]


def prep(df):
    x = df[FEATURES].copy()
    x[COUNTS] = np.log1p(x[COUNTS])
    return x


def lr_fit(x, y):
    mu, sd = x.mean(), x.std().replace(0, 1)
    m = LogisticRegression(C=0.5, max_iter=2000).fit((x - mu) / sd, y)
    return m, mu, sd


def boot(sites, y, p, fn, n=1000, seed=7):
    rng = np.random.default_rng(seed)
    uniq = np.unique(sites)
    idx = {s: np.flatnonzero(sites == s) for s in uniq}
    vals = []
    for _ in range(n):
        pick = np.concatenate([idx[s] for s in rng.choice(uniq, len(uniq))])
        if y[pick].min() == y[pick].max():
            continue
        vals.append(fn(y[pick], p[pick]))
    return np.percentile(vals, [2.5, 97.5])


def top_decile(y, p):
    k = max(1, int(round(len(p) * 0.1)))
    return y[np.argsort(-p)[:k]].mean()


def main(path, out):
    out.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(path)
    df["t"] = pd.to_datetime(df["t"])
    tr, te = df[df.t <= "2021-01-01"], df[df.t >= "2022-01-01"]
    xtr, xte, ytr, yte = prep(tr), prep(te), tr.label.values, te.label.values
    sites = te.site_key.values

    lr, mu, sd = lr_fit(xtr, ytr)
    gb = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, l2_regularization=1.0, random_state=0).fit(xtr, ytr)
    scores = {
        "Constant (training base rate)": np.full(len(te), ytr.mean()),
        "Rule: OAI or action in last 5 years": (te.oai_5y + te.actions_5y).values + 0.001 * te.insp_5y.values,
        "Rule: last inspection was OAI": te.last_oai.values + 0.001 * te.insp_5y.values,
        "Logistic regression": lr.predict_proba((xte - mu) / sd)[:, 1],
        "Gradient boosting": gb.predict_proba(xte)[:, 1],
    }
    rows = []
    for name, p in scores.items():
        auc = roc_auc_score(yte, p) if name != "Constant (training base rate)" else 0.5
        ap = average_precision_score(yte, p)
        top = top_decile(yte, p)
        r = {"model": name, "AUROC": auc, "AP": ap, "top10": top, "lift": top / yte.mean()}
        if name != "Constant (training base rate)":
            r["AUROC_ci"] = boot(sites, yte, p, roc_auc_score)
            r["AP_ci"] = boot(sites, yte, p, average_precision_score)
        if name in ("Logistic regression", "Gradient boosting"):
            r["Brier"] = brier_score_loss(yte, p)
        rows.append(r)
    by_year = {name: {int(yr): round(roc_auc_score(yte[m], scores[name][m]), 3)
                      for yr in sorted(te.t.dt.year.unique()) if (m := (te.t.dt.year == yr).values).any() and yte[m].min() != yte[m].max()}
               for name in ("Rule: OAI or action in last 5 years", "Logistic regression", "Gradient boosting")}
    # calibration of logistic regression by decile of predicted risk
    p = scores["Logistic regression"]
    dec = pd.qcut(p, 10, labels=False, duplicates="drop")
    calib = pd.DataFrame({"pred": p, "y": yte, "dec": dec}).groupby("dec").agg(pred=("pred", "mean"), actual=("y", "mean"), n=("y", "size"))

    # production model: logistic regression on every labelled cut-off (outcomes known)
    lab = df[df.t <= "2025-10-01"]
    lrf, muf, sdf = lr_fit(prep(lab), lab.label.values)
    model = {"kind": "logistic", "version": "2026-11-30", "features": FEATURES, "log1p": COUNTS,
             "mean": muf.round(6).to_dict(), "std": sdf.round(6).to_dict(),
             "coef": dict(zip(FEATURES, np.round(lrf.coef_[0], 6))), "intercept": round(float(lrf.intercept_[0]), 6),
             "trained_on": {"rows": int(len(lab)), "sites": int(lab.site_key.nunique()), "base_rate": round(float(lab.label.mean()), 4),
                            "cutoffs": [str(lab.t.min().date()), str(lab.t.max().date())]},
             "test": {r["model"]: {k: (round(float(v), 4) if not isinstance(v, np.ndarray) else [round(float(x), 4) for x in v])
                                   for k, v in r.items() if k != "model"} for r in rows}}
    (out / "site_risk_model.json").write_text(json.dumps(model, indent=1))

    def ci(r, k):
        return f" ({r[k + '_ci'][0]:.3f}–{r[k + '_ci'][1]:.3f})" if k + "_ci" in r else ""
    lines = [f"Train: {len(tr):,} site-quarters, {tr.site_key.nunique()} sites, cut-offs 2015-01 to 2021-01, base rate {ytr.mean():.1%}",
             f"Test:  {len(te):,} site-quarters, {te.site_key.nunique()} sites, cut-offs 2022-01 to {te.t.max():%Y-%m}, base rate {yte.mean():.1%}", "",
             "| model | AUROC (95% CI) | avg precision (95% CI) | hit rate in top 10% | lift |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['model']} | {r['AUROC']:.3f}{ci(r, 'AUROC')} | {r['AP']:.3f}{ci(r, 'AP')} | {r['top10']:.1%} | {r['lift']:.1f}x |")
    lines += ["", "AUROC by test year: " + json.dumps(by_year), "", "Logistic regression calibration (test, by decile):", calib.round(4).to_string(), "",
              "Production coefficients (standardised features): " + json.dumps(model["coef"])]
    (out / "site_risk_eval.txt").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2] if len(sys.argv) > 2 else "analysis/runs"))
