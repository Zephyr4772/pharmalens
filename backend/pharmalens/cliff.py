"""US patent cliff: originator (NDA) products whose last listed US patent expires within a window, with the Indian
groups that already hold US generic approvals (ANDAs) for the same ingredients and how big the molecule is in India.

Sources: Orange Book products and patents (openFDA, public domain). The "last patent" is the latest expiry listed
for that product; exclusivities and litigation can move the real generic entry date, so this is a screening list.
"""
from datetime import date

import pandas as pd

SQL = """
WITH last AS (
    SELECT application_number, product_number, max(expires_on) AS cliff, count(*) AS patents
    FROM us_patents WHERE kind = 'patent' AND expires_on IS NOT NULL GROUP BY 1, 2),
nda AS (
    SELECT upper(trim(o.ingredients)) AS ingredients, max(l.cliff) AS cliff, sum(l.patents) AS patents,
           string_agg(DISTINCT o.brand, ', ') AS brands, string_agg(DISTINCT o.applicant, ', ') AS originators,
           string_agg(DISTINCT o.dosage_form, ', ') AS forms, any_value(o.molecule_ids) AS molecule_ids
    FROM us_orange_book o JOIN last l USING (application_number, product_number)
    WHERE o.app_type = 'N' AND o.marketing_status = 'HUMAN PRESCRIPTION DRUG'
    GROUP BY 1),
anda AS (
    SELECT upper(trim(a.ingredients)) AS ingredients, count(DISTINCT a.parent_id) AS indian_groups,
           string_agg(DISTINCT p.name, ', ') AS indian_holders, count(*) AS indian_andas
    FROM us_orange_book a JOIN parents p ON p.id = a.parent_id
    WHERE a.app_type = 'A' AND a.marketing_status <> 'DISCONTINUED' GROUP BY 1)
SELECT n.ingredients, n.cliff, n.brands, n.originators, n.forms, n.patents, n.molecule_ids,
       coalesce(a.indian_groups, 0) AS indian_groups, a.indian_holders, coalesce(a.indian_andas, 0) AS indian_andas,
       (SELECT sum(m.product_count) FROM molecules m
         WHERE list_contains(string_split(coalesce(n.molecule_ids, ''), ','), CAST(m.id AS VARCHAR))) AS india_skus
FROM nda n LEFT JOIN anda a USING (ingredients)
WHERE n.cliff BETWEEN ? AND ?
ORDER BY n.cliff
"""


def cliff(cur, years: int = 5, today: date | None = None, only_with_indian: bool = False) -> pd.DataFrame:
    today = today or date.today()
    df = cur.execute(SQL, [today, date(today.year + years, today.month, min(today.day, 28))]).df()
    if only_with_indian:
        df = df[df["indian_groups"] > 0]
    return df
