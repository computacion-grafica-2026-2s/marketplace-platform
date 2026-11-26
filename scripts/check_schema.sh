#!/usr/bin/env bash
# Apply docs/phase1/schema.sql to an EMPTY PostgreSQL database with ON_ERROR_STOP and assert
# 21 tables and 9 (non-internal) triggers in schema public.
#
# Mode A (CI, psql on PATH): PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE select the server.
# Mode B (local, Docker):    PG_CONTAINER=<name of a running postgres container> uses
#                            docker cp + docker exec psql inside it (user postgres, db postgres).
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SQL="$ROOT/docs/phase1/schema.sql"
EXPECT_TABLES="${EXPECT_TABLES:-21}"
EXPECT_TRIGGERS="${EXPECT_TRIGGERS:-9}"

if [ -n "${PG_CONTAINER:-}" ]; then
  docker cp "$SQL" "$PG_CONTAINER:/tmp/schema.sql" || exit 2
  DB="p1_check_$$"
  docker exec "$PG_CONTAINER" psql -U postgres -q -c "create database $DB" < /dev/null || exit 2   # fresh empty database
  trap 'docker exec "$PG_CONTAINER" psql -U postgres -q -c "drop database if exists $DB" < /dev/null >/dev/null 2>&1' EXIT
  run_file() { docker exec "$PG_CONTAINER" psql -U postgres -d "$DB" -v ON_ERROR_STOP=1 -q -f /tmp/schema.sql; }
  run_q() { docker exec "$PG_CONTAINER" psql -U postgres -d "$DB" -At -c "$1"; }
else
  run_file() { psql -v ON_ERROR_STOP=1 -q -f "$SQL"; }
  run_q() { psql -At -c "$1"; }
fi

if ! run_file < /dev/null; then
  echo "FAIL: schema.sql did not apply cleanly"
  exit 1
fi
tables="$(run_q "select count(*) from information_schema.tables where table_schema='public' and table_type='BASE TABLE'" < /dev/null)"
triggers="$(run_q "select count(*) from pg_trigger t join pg_class c on c.oid=t.tgrelid join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and not t.tgisinternal" < /dev/null)"
echo "tables=$tables (expected $EXPECT_TABLES) triggers=$triggers (expected $EXPECT_TRIGGERS)"
rc=0
[ "$tables" = "$EXPECT_TABLES" ] || { echo "FAIL: table count"; rc=1; }
[ "$triggers" = "$EXPECT_TRIGGERS" ] || { echo "FAIL: trigger count"; rc=1; }
[ "$rc" -eq 0 ] && echo "schema check OK"
exit $rc
