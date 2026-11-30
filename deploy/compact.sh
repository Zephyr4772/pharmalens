#!/bin/bash
# Rewrite the database into a fresh file. DuckDB does not hand back the space left by deleted rows, and the daily
# linker replaces about a million links, so the file grows by gigabytes a month. The app is stopped for a few minutes.
# Every table's row count is compared before the swap; on any mismatch the original stays and the app restarts.
#
# Server: /srv/bin/compact.sh, monthly from cron (deploy/README: 1st of the month, 03:30 IST, before the backup).
set -euo pipefail
cd /srv/pharmalens
DATA=/srv/pharmalens/data
NEW=$DATA/pharmalens.compact.duckdb
rm -f "$NEW" "$NEW.wal"
echo "$(date -Is) compact: start, $(du -h $DATA/pharmalens.duckdb | cut -f1)"
docker compose stop >/dev/null 2>&1
trap 'docker compose start >/dev/null 2>&1' EXIT        # the app comes back whatever happens
docker run --rm -m 1300m -v $DATA:/d pharmalens:latest python -W ignore -c "
import duckdb, sys
c = duckdb.connect()
c.execute(\"SET memory_limit='1000MB'\"); c.execute(\"SET temp_directory='/d/duckdb_tmp'\"); c.execute('SET preserve_insertion_order=false')
c.execute(\"ATTACH '/d/pharmalens.duckdb' AS src\")      # read-write so a leftover WAL is replayed first
c.execute('CHECKPOINT src')
c.execute(\"ATTACH '/d/pharmalens.compact.duckdb' AS dst\")
c.execute('COPY FROM DATABASE src TO dst')
bad = []
for (t,) in c.execute(\"SELECT table_name FROM duckdb_tables() WHERE database_name = 'src'\").fetchall():
    a = c.execute(f'SELECT count(*) FROM src.\"{t}\"').fetchone()[0]
    b = c.execute(f'SELECT count(*) FROM dst.\"{t}\"').fetchone()[0]
    if a != b: bad.append((t, a, b))
ka = c.execute(\"SELECT count(*) FROM duckdb_constraints() WHERE database_name = 'src'\").fetchone()[0]
kb = c.execute(\"SELECT count(*) FROM duckdb_constraints() WHERE database_name = 'dst'\").fetchone()[0]
c.execute('CHECKPOINT dst')
print('tables checked, mismatches:', bad, 'constraints', ka, kb)
sys.exit(1 if bad or ka != kb else 0)
" || { echo "$(date -Is) compact: verification failed, original kept"; rm -f "$NEW" "$NEW.wal"; exit 1; }
mv "$DATA/pharmalens.duckdb" "$DATA/pharmalens.duckdb.pre-compact"
rm -f "$DATA/pharmalens.duckdb.wal"
mv "$NEW" "$DATA/pharmalens.duckdb"
docker compose start >/dev/null 2>&1
trap - EXIT
for i in $(seq 1 30); do
  curl -sf http://127.0.0.1:8010/api/v1/healthz >/dev/null && break
  sleep 4
done
if curl -sf http://127.0.0.1:8010/api/v1/healthz >/dev/null; then
  rm -f "$DATA/pharmalens.duckdb.pre-compact"
  echo "$(date -Is) compact: done, $(du -h $DATA/pharmalens.duckdb | cut -f1)"
else
  # the new file does not serve: put the original back
  docker compose stop >/dev/null 2>&1
  mv "$DATA/pharmalens.duckdb" "$NEW.failed"; mv "$DATA/pharmalens.duckdb.pre-compact" "$DATA/pharmalens.duckdb"
  docker compose start >/dev/null 2>&1
  echo "$(date -Is) compact: new file did not start, original restored"; exit 1
fi
