# Who would use PharmaLens as a product, and what to build for them (2026-11-30)

Thought experiment: PharmaLens as a deployed product, a market-data corpus covering Indian pharma end to end. Who
comes, what each needs, and which features earn their place.

## Personas and weights
Weight = how central the persona is to the product (5 = primary). Investors are the primary persona (decided
2026-11-02).

| # | Persona | Weight | What they come for |
|---|---|---:|---|
| P1 | Equity investors and analysts | 5 | Which listed groups carry regulatory, quality and pricing risk; how that changes; what's next (results, approvals, FDA) |
| P2 | Pharma strategy, business development and competitive intelligence | 4 | Who makes what, market structure per molecule, competitors' pipelines and US approvals, white space |
| P3 | Regulatory affairs and quality teams at manufacturers | 4 | FDA inspection outcomes and 483 themes, warning letters, NSQ failures, benchmarks against peers |
| P4 | Procurement: hospitals, state buyers, distributors, pharmacy chains | 3 | Supplier quality record, fair prices (MRP, ceiling, Jan Aushadhi, tender rates), bans and failed batches |
| P5 | CDMOs, API exporters and their customers | 3 | Qualifying suppliers and plants, US generic opportunities, import refusals |
| P6 | Journalists, researchers, NGOs, public health | 3 | Trustworthy numbers with sources, trends over years, shareable charts |
| P7 | Policy and pricing bodies, insurers | 2 | Price control coverage, price movements, quality trends by molecule and state |
| P8 | Developers and data teams | 2 | An API and bulk data |
| P9 | Doctors and pharmacists | 1 | Bans, failed batches, cheaper equivalents (PharmaLens is not a consumer app) |

## Features, needs and scores
Each cell shows how much the persona needs the feature: 0 = no, 3 = core.

- **Demand** = the sum of weight × need across personas.
- **Score** = demand × feasibility (0.5–1: how ready our data is) ÷ effort (1 small, 3 large).

| Feature | P1 | P2 | P3 | P4 | P5 | P6 | P7 | P8 | P9 | Demand | Feas. | Effort | **Score** |
|---|---|---|---|---|---|---|---|---|---|---:|---:|---:|---:|
| F3 Report on demand (Excel book) for any molecule, plant or group | 2 | 3 | 2 | 3 | 2 | 2 | 2 | 1 | 0 | 57 | 1.0 | 1 | **57** |
| F10 Saved dashboards (pin TRENDS views) | 3 | 2 | 2 | 1 | 1 | 1 | 1 | 0 | 0 | 42 | 1.0 | 1.5 | **28** |
| F2 Alerts when a metric moves (threshold or % change) | 3 | 2 | 3 | 2 | 2 | 1 | 1 | 0 | 0 | 52 | 1.0 | 2 | **26** |
| F1 Peer comparison of corporate groups | 3 | 3 | 1 | 1 | 2 | 2 | 1 | 0 | 0 | 48 | 1.0 | 2 | **24** |
| F5 Supplier due-diligence scorecard (firm or plant) | 2 | 2 | 3 | 3 | 3 | 1 | 1 | 0 | 0 | 53 | 0.9 | 2 | **24** |
| F11 Source and "data through" date on every chart | 2 | 2 | 2 | 1 | 1 | 3 | 2 | 1 | 1 | 48 | 0.8 | 2 | **19** |
| F4 US patent-cliff and generic opportunity tracker | 2 | 3 | 1 | 0 | 3 | 1 | 1 | 1 | 0 | 42 | 0.9 | 2 | **19** |
| F14 Accounts and teams (beyond Tailscale sign-in) | 2 | 2 | 2 | 2 | 2 | 1 | 1 | 2 | 1 | 48 | 1.0 | 3 | 16 |
| F6 Price benchmark per molecule (MRP, ceiling, Jan Aushadhi, tenders) | 1 | 2 | 0 | 3 | 0 | 2 | 3 | 0 | 2 | 36 | 0.8 | 2 | 14 |
| F7 Regulatory and results calendar | 3 | 2 | 2 | 0 | 1 | 1 | 0 | 0 | 0 | 37 | 0.7 | 2 | 13 |
| F8 Ask in plain language (LLM over the corpus) | 2 | 2 | 2 | 2 | 1 | 3 | 1 | 1 | 1 | 49 | 0.7 | 3 | 11 |
| F13 Shareable and embeddable charts | 1 | 1 | 0 | 0 | 0 | 3 | 1 | 0 | 0 | 20 | 0.8 | 1.5 | 11 |
| F12 Plant map by state | 1 | 1 | 1 | 1 | 1 | 2 | 2 | 0 | 0 | 29 | 0.6 | 2 | 9 |
| F9 Public API with keys | 1 | 1 | 0 | 1 | 1 | 2 | 1 | 3 | 0 | 29 | 0.8 | 3 | 8 |

## Decision
- **Build now, in score order:** F3, F10, F2, F1, F5, F11 and F4.
- **Backlog, in score order:** F14 accounts (the gate to more users), F6, F7, F8, F13, F12, and F9 API.
  - The API waits on two things: the owner's go-ahead ("no API yet", 2026-11-14), and permission from CDSCO and NPPA
    (LICENSING.md).
- **Rules carried over:**
  - exports and reports are the owner's only;
  - public visitors see charts;
  - personal features (dashboards, alerts) belong to the signed-in Tailscale user.
