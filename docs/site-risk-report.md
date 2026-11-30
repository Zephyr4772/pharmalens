# Plant risk score (2026-11-30)

## What it predicts
The chance that an Indian manufacturing site receives a US FDA "Official Action Indicated" (OAI) inspection or a
compliance action (warning letter, injunction) in the next 12 months, from its public record so far. Every Indian
plant with at least one FDA inspection on record is scored: 647 plants on the first run.

- **Code:** features in `backend/pharmalens/risk.py` (one builder for training and scoring); weekly job
  `site_risk` (Wednesday 05:40, after the linker places Tuesday's FDA records); evaluation in
  `analysis/site_risk_eval.py`.
- **Features**, all taken strictly before the cut-off date:
  - inspections in 5 years, by classification (OAI, VAI, NAI);
  - the last classification, and the time since the last inspection, OAI and compliance action;
  - Form 483 citations in 3 years;
  - compliance actions in 5 years;
  - refused shipments in 1 and 3 years;
  - Indian NSQ failures linked to the site in 3 years;
  - OAI inspections and actions at the rest of the corporate group in 2 years.
- **Data:** only links at confidence 0.85 or above.

## How it was tested
- **Data:** one row per site per quarter, 2015-01 to 2025-10: 20,977 site-quarters, 625 sites, a 4.3% base rate.
- **Time split:**
  - train on cut-offs up to 2021-01, so every outcome is known by 2022-01;
  - test on cut-offs from 2022-01, with no overlap.
- **Confidence intervals:** whole sites resampled 1,000 times, since a site appears at many cut-offs.

| model | AUROC (95% CI) | average precision (95% CI) | hit rate in top 10% | lift |
|---|---|---|---|---|
| Constant (training base rate) | 0.500 | 0.038 | 3.9% | 1.0x |
| Rule: OAI or action in last 5 years | 0.693 (0.633–0.749) | 0.092 (0.065–0.126) | 12.3% | 3.2x |
| Rule: last inspection was OAI | 0.699 (0.644–0.750) | 0.116 (0.081–0.155) | 15.1% | 4.0x |
| Logistic regression | 0.674 (0.611–0.734) | 0.160 (0.110–0.231) | 13.9% | 3.6x |
| **Gradient boosting (shipped)** | **0.716 (0.657–0.771)** | **0.189 (0.133–0.266)** | 14.6% | 3.8x |

Test base rate 3.8%. AUROC of gradient boosting by test year: 0.717, 0.680, 0.716 and 0.743 for 2022 to 2025.

## What the numbers say
- **Recent history dominates.** The simple rule "the last inspection was OAI" ranks plants almost as well as the
  model: the AUROC intervals overlap. Warning letters usually follow an OAI within months.
- **Where the model helps:** precision across the whole list. Its average precision is 0.19 against 0.12 for the best
  rule, and it scores plants the rule cannot separate. Logistic regression is worse than the rule and was dropped.
- **Calibration is rough:**
  - the riskiest tenth is predicted at about 18% and ran at 15%;
  - the bottom deciles are under-predicted (about 1% against 2%).

  The site page therefore shows a tier and the hit rate measured for that tier, not a precise percentage:

  | Tier | Plants | Hit rate in testing |
  |---|---|---|
  | High | top 10% | about 15% |
  | Elevated | next 20% | about 3–6% |
  | Typical | the rest | about 2% |

- **The outcome depends on FDA choosing to inspect.** A plant FDA stops visiting cannot get an OAI. The 2020–21
  inspection pause (COVID) is visible in the training data: 34 and 31 positives, against about 90 in other years.

## Where it shows
- **Site pages:** a risk panel with the tier, the rank among scored plants and the record behind it.
- **Plant lists:** a RISK HIGH or ELEV badge.
- **Company page:** the US FDA scorecard line names the group's high-risk plants.

This is a ranking from public records, not a forecast about any specific inspection.
