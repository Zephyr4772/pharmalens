"""Regenerate tests/fixtures/live_schema.sql from a copy of the server database (table definitions only, no data).

    py -3 tests/make_schema_fixture.py <copy of pharmalens.duckdb>
"""
import sys
from pathlib import Path

import duckdb

OWN = {"metric_value", "history_screener", "history_site_risk", "history_segment_share", "catalog_state", "catalog_changes"}

c = duckdb.connect(sys.argv[1], read_only=True)
seqs = [r[0] for r in c.execute("SELECT sequence_name FROM duckdb_sequences() WHERE database_name = current_database()").fetchall()]
rows = c.execute("SELECT table_name, sql FROM duckdb_tables() WHERE database_name = current_database() AND NOT temporary ORDER BY 1").fetchall()
out = ["-- Table definitions of the live database (no data), for tests that run SQL against the real columns.",
       "-- Regenerate from a copy of the server database with tests/make_schema_fixture.py.", ""]
out += [f"CREATE SEQUENCE IF NOT EXISTS {s};" for s in seqs]
out += [sql.rstrip(";") + ";" for name, sql in rows if name not in OWN]   # tables the code creates itself are left out
(Path(__file__).parent / "fixtures" / "live_schema.sql").write_text("\n".join(out) + "\n", encoding="utf-8")
print(f"{len(seqs)} sequences, {len(rows)} tables")
