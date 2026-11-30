# Plan: history, metrics over time, charts and Excel books

Status: built and live (2026-11-30). Steps 0-6 are done; see HANDOFF.md for where each piece lives.

## Goal
Every number PharmaLens shows has a past, can be charted over any period, at market, company, molecule, state or
plant level, and can be exported to Excel. The owner can export; public visitors see charts only (source licences
do not allow redistribution).

## What we have today
- **Already dated, so it can be charted from day one:**
  - share prices (1996 on);
  - US FDA inspections, citations and warning letters (2008 on) and import refusals (2016 on);
  - CDSCO approvals (2002 on) and NSQ failures (2019 on);
  - news (2017 on) and NSE announcements (2010 on);
  - price observations (2024 on);
  - NPPA ceiling history and launch prices;
  - expert-committee decisions, trials and brand registrations;
  - job runs and linker runs.
- **Overwritten today, so history is lost:**
  - catalog prices and stock status (latest only);
  - the plant risk score (replaced weekly);
  - entity links (replaced daily);
  - market-share estimates;
  - screener values and flags;
  - company scorecards.

## Design

### 1. Stop losing history
- `history_screener`: one row per listed group per day (price, P/E, returns, NSQ counts, FDA record, risk, flags).
- `history_site_risk`: append each weekly score instead of replacing it.
- `history_segment_share`: monthly, group level (share and rank per therapeutic segment, HHI per segment).
- `catalog_changes`: every change to a product's MRP, pack, availability or discontinued flag, with old value, new
  value, date and source (from the nightly diff and the manufacturer-price job).
- `history_scorecard`: each company scorecard area's level and text per day.

### 2. Metrics store
- **Storage:** one narrow table, `metric_value(day, metric, scope, key, value, basis)`.
  - `scope` is market, group, company, molecule, combo, segment, state, site or source.
  - `key` is the id within that scope.
  - `basis` is `snapshot` (recorded that day) or `backfill` (computed later from dated records).
- **Definitions:** a registry in code. Each metric has an id, a label, a unit, its scopes, a SQL query, its source
  tables (and so its licence class), a description, and how far back it can be backfilled.
- **Nightly job** `metrics_daily` (06:30 IST, after the linker). Charts roll days up to weeks, months, quarters or
  years when drawn.
- **Backfill** command per metric, from the dated tables. These periods are labelled "as linked today": history from
  the start date on is exact.
- **Space:** about 100–300 MB a year after compression, kept in check by the monthly compaction.

### 3. Timeline
A single dated feed built from the dated tables (not only the events table, which starts in October 2026):
- inspections with classification, warning letters, refusals, recalls and import alerts;
- NSQ failures, bans and approvals;
- expert-committee decisions, launches and results dates;
- disclosures and price notifications.

It can be filtered by company, plant, molecule or kind, and drawn as lanes under any chart.

### 4. Screens
- **TRENDS** (new):
  - choose a metric (grouped by area), a scope and up to five entities to compare;
  - pick a period (presets or a custom range) and a roll-up (day, week, month, quarter, year);
  - line, bar or stacked chart, with timeline lanes underneath and a "what changed" table for the period.
- **History everywhere:** any KPI or number backed by a metric opens its own chart.
- **CHANGES** (new): what changed between two dates, for the market or one company: new failures, FDA actions,
  price revisions, approvals, rank moves.
- **About page:** a "growth of the data" chart (rows collected, links, coverage over time).

### 5. Excel (owner only)
- **Export anything:** every table and chart gets an XLSX download next to CSV, served by an owner-only endpoint.
  - The public view still has no exports, and the visitor guard keeps blocking them.
- **Workbook layout:**
  - **Cover:** title, period, generated time, filters.
  - **Data:** tidy rows.
  - **Pivot:** dates × entities.
  - **Chart:** a native Excel chart, so it stays editable in Excel.
  - **Definitions and sources:** how each metric is computed, its source and licence class, marked "not for
    redistribution" where that applies.
- **Books:** generated on the 1st of each month into `data/books/YYYY-MM/`.
  - **Sector book:** every market-level metric.
  - **One company book per tracked group:** its metrics, timeline, plants and risk.
  - A **BOOKS** screen (owner only) lists them for download, and Telegram announces each new month's set.

## Metric catalogue (first version)
Every metric is available at each scope where it makes sense: market, group, company, molecule, combo, segment,
state, site or source.

| Area | Metrics |
|---|---|
| Market structure | Active SKUs; new and discontinued SKUs; molecules and combinations on the market; marketers; SKUs per group; segment share and rank; HHI per segment; banned-combination SKUs still listed; DPCO-controlled share; Jan Aushadhi product count |
| Prices | Median MRP change; per-unit price index per molecule and class; price spread per combination; ceiling prices issued and revised; launch prices issued; manufacturer list revisions; branded against Jan Aushadhi gap |
| Quality (India) | NSQ failures; spurious failures; repeat offenders; failures per 1,000 SKUs; firms debarred; PvPI alerts |
| US FDA | Inspections by classification; OAI rate (rolling 12 months); Form 483 citations by regulation theme; warning letters and other actions; import refusals by charge and product; import alerts; recalls; high-risk plants; average risk score |
| Pipeline and regulators | CDSCO approvals by type; expert-committee decisions by outcome; new brand registrations; launches; trials by phase and sponsor; ban notifications; regulator documents |
| Procurement | Tender rate per molecule and state; suppliers per item; lowest rate trend; debarments |
| Global | US approvals for Indian firms (ANDA counts); Orange Book entries; patents expiring; EMA and WHO prequalification counts |
| Markets and results | Price; market cap; returns; P/E; revenue; profit; margin; YoY growth; a cap-weighted pharma index; valuation spread |
| News and disclosures | Articles by topic; announcements by topic; management exits; litigation and regulatory disclosures |
| Signals | Events by kind and severity; watchlist hits |
| The system itself | Rows per table; job runs and success rate; links and high-confidence share; placement coverage; database, backup and disk size |

## Build order
0. **Groundwork:**
   - install DuckDB 2.0 on the laptop to match the server (1.5 missed the `asof` bug);
   - add a test that runs every metric's SQL against the real schema.
1. **Stop losing history** (section 1). Small, and it starts the exact record immediately.
2. **Metrics store and nightly job:** about 60 metrics across all areas, backfilled, with tests.
3. **TRENDS screen and timeline lanes.**
4. **Excel exports** (owner only) on every table and chart.
5. **Monthly books,** the BOOKS screen and the Telegram notice.
6. **History everywhere:** KPI charts, the CHANGES screen, the About page growth chart.

## Decided (2026-11-30)
- **Books:** Excel workbooks.
- **Exports:** owner only for now.
- **Granularity:** daily.
- **Scope:** every metric with any value.
