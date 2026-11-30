"""Export the publishable part of PharmaLens as a Hugging Face dataset.

    python analysis/export_hf_dataset.py <pharmalens.duckdb> <out_dir>

Only tables that licensing.sellable() allows are read (US government records, Gazette notifications, our own
corporate-group map); the script stops if any other table is asked for. Each US FDA record carries the Indian
corporate group it was placed on by the PharmaLens linker, with the method and confidence of that placement.
"""
import sys
from datetime import date
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from pharmalens import licensing  # noqa: E402

REPO = "sinhal/indian-pharma-regulatory-records"

# config name -> (source tables it reads, SQL)
GROUP = """LEFT JOIN (SELECT l.src_key, arg_max(p.name, l.confidence) AS group_name, arg_max(p.slug, l.confidence) AS group_slug,
                             arg_max(l.method, l.confidence) AS placement_method, max(l.confidence) AS placement_confidence
                      FROM entity_links l JOIN sites s ON s.site_key = l.dst_id JOIN parents p ON p.id = s.parent_id
                      WHERE l.linker = 'site:records' AND l.src_table = '{t}' AND l.confidence >= 0.85 GROUP BY 1) g ON g.src_key = {key}"""
CONFIGS = {
    "fda_inspections_india": (["fda_inspections", "parents"], f"""
        SELECT i.inspection_id, i.fei, i.firm, i.city, i.state, i.end_date, i.classification, i.product_type, i.project_area,
               i.fiscal_year, g.group_name, g.group_slug, g.placement_method, g.placement_confidence
        FROM fda_inspections i {GROUP.format(t='fda_inspections', key='i.inspection_id')}
        WHERE i.country = 'India' ORDER BY i.end_date DESC"""),
    "fda_483_citations_india": (["fda_citations", "fda_inspections"], """
        SELECT c.inspection_id, c.fei, c.firm, c.end_date, c.project_area, c.act_cfr, c.short_desc, c.long_desc
        FROM fda_citations c JOIN fda_inspections i ON i.inspection_id = c.inspection_id
        WHERE i.country = 'India' ORDER BY c.end_date DESC"""),
    "fda_compliance_actions_india": (["fda_compliance_actions", "parents"], f"""
        SELECT a.case_id, a.fei, a.firm, a.city, a.state, a.action_type, a.action_date, a.center, a.fiscal_year,
               g.group_name, g.group_slug, g.placement_method, g.placement_confidence
        FROM fda_compliance_actions a {GROUP.format(t='fda_compliance_actions', key='a.case_id')}
        WHERE a.country = 'India' ORDER BY a.action_date DESC"""),
    "fda_import_refusals_india": (["fda_import_refusals", "parents"], f"""
        SELECT r.shipment_id, r.fei, r.firm, r.city, r.product_code, r.product, r.industry, r.refusal_date, r.charges, r.fda_sample,
               g.group_name, g.group_slug, g.placement_method, g.placement_confidence
        FROM fda_import_refusals r {GROUP.format(t='fda_import_refusals', key="r.shipment_id || '|' || r.product_code")}
        ORDER BY r.refusal_date DESC"""),
    "banned_fdc_combinations": (["reg_banned_fdc"], """
        SELECT combo_text, notification, notified_on, status, source_url FROM reg_banned_fdc ORDER BY notified_on DESC"""),
    "nppa_ceiling_prices": (["nppa_ceiling_history"], """
        SELECT year, molecule_name, form_strength, ceiling_price, unit, notification, source FROM nppa_ceiling_history ORDER BY year DESC, molecule_name"""),
    "nppa_launch_prices": (["nppa_retail_prices"], """
        SELECT notified_on, so_number, kind, formulation, strength, unit, manufacturer, marketer, price, doc_url
        FROM nppa_retail_prices ORDER BY notified_on DESC"""),
    "nlem_essential_medicines": (["nlem"], "SELECT molecule_name, section, level, dosage, edition FROM nlem ORDER BY section, molecule_name"),
    "corporate_groups": (["parents"], "SELECT slug, name, ticker, hq, ownership, group_kind FROM parents ORDER BY name"),
}

CARD = """---
license: cc-by-4.0
language: [en]
pretty_name: Indian pharma regulatory records (US FDA and Gazette of India)
tags: [pharmaceuticals, india, fda, regulatory, drug-quality, drug-prices]
size_categories: [10K<n<100K]
configs:
{configs}
---

# Indian pharma regulatory records

Public records about the Indian pharmaceutical industry, collected and linked by
[PharmaLens](https://github.com/Zephyr4772/pharmalens) (live view: https://srv1.tailf3b6bc.ts.net/about).
Exported {today}.

| config | rows | what |
|---|---:|---|
{table}

## What PharmaLens adds
Each US FDA record (inspection, compliance action, import refusal) carries the Indian **corporate group** its plant
belongs to (`group_name`, `group_slug`), placed by the PharmaLens linker: by FDA establishment ID first, then by firm
and place. `placement_method` and `placement_confidence` say how; only placements at 0.85 or above are included.
Only the {groups} corporate groups PharmaLens tracks are named, so most records of smaller firms have no group:
{coverage}. Hand-checked samples:
[fda-inspections](https://github.com/Zephyr4772/pharmalens/blob/main/docs/link-samples/fda-inspections.md),
[fda-compliance](https://github.com/Zephyr4772/pharmalens/blob/main/docs/link-samples/fda-compliance.md).

## Sources and licences
- **US FDA Data Dashboard** (inspections, Form 483 citations, compliance actions, import refusals): works of the US
  government, public domain. Source: https://datadashboard.fda.gov
- **Gazette of India** (NPPA ceiling and launch prices, prohibited fixed-dose combinations, the NLEM schedule):
  reproducing matter published in the Official Gazette is not infringement (Copyright Act 1957, s.52(1)(q)(i)).
  Sources: NPPA (nppaindia.nic.in), CDSCO (cdsco.gov.in), MoHFW.
- **Corporate groups and placements:** PharmaLens's own work, CC BY 4.0. Credit "PharmaLens (Sinhal Joshi)".

Not included: CDSCO quality and approval lists, the product catalog and market data, whose terms do not allow
redistribution (see [LICENSING.md](https://github.com/Zephyr4772/pharmalens/blob/main/docs/LICENSING.md)).
Not legal or medical advice; check the linked source documents before relying on a record.
"""


def main(db_path, out):
    out = Path(out)
    (out / "data").mkdir(parents=True, exist_ok=True)
    c = duckdb.connect(db_path, read_only=True)
    rows = {}
    for name, (tables, sql) in CONFIGS.items():
        blocked = [t for t in tables if not licensing.sellable(t)]
        if blocked:
            raise SystemExit(f"{name}: {blocked} may not be published (licensing.py)")
        c.execute(f"COPY ({sql}) TO '{(out / 'data' / f'{name}.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd)")
        rows[name] = c.execute(f"SELECT count(*) FROM ({sql})").fetchone()[0]
        print(f"{name:32s} {rows[name]:>8,}")
    what = {k: v[1].split("FROM")[1].split()[0] for k, v in CONFIGS.items()}
    configs = "\n".join(f"  - config_name: {k}\n    data_files: data/{k}.parquet" for k in CONFIGS)
    table = "\n".join(f"| `{k}` | {rows[k]:,} | from `{what[k]}` |" for k in CONFIGS)
    cov = []
    for k in ("fda_inspections_india", "fda_compliance_actions_india", "fda_import_refusals_india"):
        n, g = c.execute(f"SELECT count(*), count(group_name) FROM '{(out / 'data' / f'{k}.parquet').as_posix()}'").fetchone()
        cov.append(f"{g / n:.0%} of `{k}`")
    (out / "README.md").write_text(CARD.format(configs=configs, table=table, today=date.today(), groups=rows["corporate_groups"],
                                               coverage=", ".join(cov) + " carry one"), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
